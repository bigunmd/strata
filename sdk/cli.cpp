// Native SDK adapter. Only the checked starter build graph can invoke a compiler.
#include "../desktop/runner.hpp"
#include <toml++/toml.hpp>
#include <zip.h>
#include <json/json.h>
#include <filesystem>
#include <iostream>
#include <regex>
#include <set>

namespace sdk {
using namespace desktop;
namespace fs = std::filesystem;
using Path = fs::path;
using Files = std::map<string, string>;
using Json::Value;
static Path root, caller;
static string code = "INVALID";
static void check(bool ok, const string &reason, const string &kind = "INVALID") {
    if (!ok) {
        code = kind;
        throw std::runtime_error(reason);
    }
}
static bool inside(const Path &file, const Path &base) {
    auto s = fs::weakly_canonical(file).lexically_relative(fs::weakly_canonical(base));
    return !s.empty() && *s.begin() != "..";
}
static void exclusive(Path path, const string &data) {
    fs::create_directories(path.parent_path());
    int fd = open(path.c_str(), O_WRONLY | O_CLOEXEC | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    check(fd >= 0, "Cannot create a new file. Check the destination.", "EXISTS");
    bool ok = write(fd, data.data(), data.size()) == ssize_t(data.size()) && !fsync(fd);
    ok = !close(fd) && ok;
    if (!ok) unlink(path.c_str());
    check(ok, "Failed to write file.", "IO");
}
struct TemporaryDirectory {
    Path dir;
    explicit TemporaryDirectory(string pattern) {
        check(mkdtemp(pattern.data()), "Could not create a temporary directory.", "IO");
        dir = pattern;
    }
    ~TemporaryDirectory() {
        std::error_code ec;
        fs::remove_all(dir, ec);
    }
};
static Value json(const string &s) {
    Json::CharReaderBuilder b;
    Json::CharReaderBuilder::strictMode(&b.settings_);
    b["stackLimit"] = 24;
    b["rejectDupKeys"] = b["failIfExtra"] = true;
    std::unique_ptr<Json::CharReader> parser(b.newCharReader());
    Value out;
    string errors;
    check(parser->parse(s.data(), s.data() + s.size(), &out, &errors), "Invalid JSON.");
    return out;
}
static void run(std::vector<string> args, const string &kind) {
    std::vector<char *> argv;
    for (auto &arg : args)
        argv.push_back(arg.data());
    argv.push_back(nullptr);
    int status;
    char *data = nullptr;
    bool ok = g_spawn_sync(nullptr, argv.data(), nullptr, G_SPAWN_DEFAULT, nullptr, nullptr, &data, nullptr,
                           &status, nullptr);
    if (!ok || status) {
        if (data) std::cerr << data;
        g_free(data);
        check(false, "Native tool failed. See stderr.", kind);
    }
    g_free(data);
}
} // namespace sdk
#include "sign.hpp"
namespace sdk {
static string archive(const Path &path, const Files &files) {
    std::unique_ptr<zip_t, decltype(&zip_discard)> writer(
        zip_open(path.c_str(), ZIP_CREATE | ZIP_EXCL, nullptr), zip_discard);
    auto *z = writer.get();
    check(z, "Archive unavailable.");
    size_t total = 0;
    for (const auto &[name, bytes] : files) {
        total += bytes.size();
        check(total <= 32 << 20, "Package too large.");
        auto *source = zip_source_buffer(z, bytes.data(), bytes.size(), 0);
        check(source, "Invalid resource.");
        auto i = zip_file_add(z, name.c_str(), source, 0);
        if (i < 0) zip_source_free(source);
        check(i >= 0 && !zip_set_file_compression(z, i, ZIP_CM_STORE, 0) &&
                  !zip_file_set_mtime(z, i, 315619200, 0),
              "Cannot add resource.");
    }
    check(!zip_close(z), "Cannot finish archive.");
    writer.release();
    return read_file(path);
}
struct Project {
    Files files;
    Package app;
    std::vector<string> binaries;
    explicit Project(Path source, bool starter) {
        auto &config = files["app.toml"] = read_file(source / "app.toml", 65536);
        auto m = toml::parse(config);
        if (starter)
            check(m["sdk"].value_exact<int64_t>() == 1 && m["protocol"].value_exact<int64_t>() == 2 &&
                      m["actions"].value_exact<int64_t>() == 1,
                  "Expected SDK 1, protocol 2 and actions 1.", "VERSION");
        files["index.html"] = read_file(source / "index.html");
        auto *assets = m["resources"].as_array();
        check(assets && assets->size() <= 60, "Invalid resources.");
        size_t total = 0;
        for (auto &asset : *assets) {
            string name = asset.value_or("");
            check(std::regex_match(name, std::regex(R"([a-z0-9_-]{1,80}\.(css|js))")), "Invalid file name.");
            auto &data = files[name] = read_file(source / name);
            total += data.size();
            check(total <= 32 << 20, "Too many resources.");
        }
        app = check_source(files);
        for (auto &[k, v] : *m["modes"].as_table()) {
            auto mode = toml::node_view(v);
            binaries.emplace_back(mode["variants"]["linux-x86_64"].value_or(""));
            if (starter)
                check(mode["variants"].as_table()->size() == 1 &&
                          mode["requires"].value_or("") == string("cpu"),
                      "The starter requires CPU.");
        }
        if (starter) {
            check(binaries.size() == 1 && !fs::is_symlink(source / "src"), "Expected one local Rattle module.");
            read_file(source / "src/main.rt");
            check(files.contains("strata.js") &&
                      (files.at("strata.js") == read_file("sdk/starter/strata.js") ||
                       (app.channel.empty() &&
                        digest(files.at("strata.js")) ==
                            "b05cd45969a4b87f99ac135ce60a4919eab7884ae169eab6b48a198293d652b8")),
                  "Copy the SDK bridge from sdk/starter.");
        }
    }
    void compile(Path source, Path tmp) {
        for (const auto &file : fs::recursive_directory_iterator(source / "src")) {
            check(!file.is_symlink(), "Choose regular source files.");
            if (!file.is_regular_file() || file.path().extension() != ".rt") continue;
            exclusive(tmp / file.path().lexically_relative(source), read_file(file.path()));
        }
        run({"/bin/bash", "scripts/build.sh", tmp.lexically_relative(root), binaries.at(0), tmp}, "BUILD");
    }
    string bundle(Path binaries_dir, Path tmp) {
        for (auto &binary : binaries) {
            auto path = Path("linux-x86_64") / binary;
            files["bin/" + path.string()] = read_file(binaries_dir / path);
        }
        return archive(tmp / "app.zip", files);
    }
};
static Package publish(const Path &out, const Package &package, bool companion) {
    check(!fs::is_symlink(out.parent_path()), "Choose a local output folder.");
    auto app = package;
    if (fs::exists(out)) {
        app = verify(read_file(out), package.trust);
        check(inventory(app) == inventory(package), "A different build exists. Increment the version.",
              "EXISTS");
    } else
        exclusive(out, package.raw);
    if (companion) {
        auto key = out.string() + ".pub";
        if (!fs::exists(key)) exclusive(key, package.trust);
        check(read_file(key) == package.trust, "Unexpected companion key.");
    }
    return app;
}
static int test(const Package &app, const Path &file) {
    auto cases = json(read_file(file, 8 << 20));
    check(cases.isArray() && cases.size() >= 1 && cases.size() <= 64, "Choose 1 to 64 cases.");
    for (const auto &row : cases) {
        check(row.isObject() && row.size() == 4 && row["mode"].isString() && row["input"].isString() &&
                  row["stdout"].isString() && row["exit"].type() == Json::intValue &&
                  row["input"].asString().size() >= 1 && row["input"].asString().size() <= 1024 &&
                  app.modes.contains(row["mode"].asString()) &&
                  app.modes.at(row["mode"].asString()).capability == 1,
              "Invalid CPU test case.");
    }
    for (const auto &row : cases) {
        auto result = calculate(row["input"].asString(), false, &app, row["mode"].asString(), 1, [](string) {});
        check(result.code >= 0 && result.code == row["exit"].asInt() && result.data == row["stdout"].asString(),
              "Unexpected output, status or sandbox error.", "TEST");
    }
    return cases.size();
}

static Path env_path(const char *name, Path fallback) {
    auto *env = g_getenv(name);
    return env && *env ? caller / env : fallback;
}
static Value execute(std::vector<string> args) {
    check(!args.empty(), "Choose an SDK command.", "USAGE");
    string command = args.front();
    args.erase(args.begin());
    auto option = [&](string name, string fallback = "") {
        auto it = std::find(args.begin(), args.end(), name);
        if (it == args.end()) return fallback;
        check(it + 1 != args.end(), "Missing argument.", "USAGE");
        string result = it[1];
        args.erase(it, it + 2);
        return result;
    };
    auto count = [&](unsigned n) { check(args.size() == n, "Check SDK command usage.", "USAGE"); };
    Value info;
    if (command == "demo") {
        count(0);
        auto output = calculate("4 3\n", false, nullptr, "", 1, {});
        check(output.code == 0, "The bundled calculation failed.", "TEST");
        info["result"] = output.data;
        return info;
    }
    if (command == "contract") {
        count(0);
        return json(read_file("sdk/v1/contract.json"));
    }
    if (command == "new") {
        auto id = option("--id", "square-lab");
        count(1);
        check(std::regex_match(id, std::regex("[a-z][a-z0-9-]{0,62}")) && id != "library" && id != "echo" &&
                  id != "pore-volume",
              "Invalid ID.");
        Path dest = caller / args.at(0);
        check(!inside(dest, root / "sdk/starter") && !fs::exists(dest) && fs::create_directories(dest),
              "Choose a new app directory.", "EXISTS");
        for (const auto &item : fs::recursive_directory_iterator("sdk/starter")) {
            auto path = item.path().lexically_relative("sdk/starter");
            if (*path.begin() == "dist" || !item.is_regular_file()) continue;
            auto data = read_file(item.path());
            if (path == "app.toml") data.replace(data.find("square-lab"), 10, id);
            exclusive(dest / path, data);
        }
        info["source"] = fs::canonical(dest).string();
        info["id"] = id;
        return info;
    }
    Path base = Path(g_get_home_dir()) / ".local/share";
    Path home = env_path("STRATA_SDK_HOME", base / "strata-sdk/v1");
    bool developer = command == "local-publisher" || command == "package";
    Path key = developer ? env_path("STRATA_SIGNING_KEY", base / "strata-developer/publisher.key")
                         : home / "private.key";
    Path pin = developer ? env_path("STRATA_PROFILE", base / "strata") / "trust/local.pub"
                         : home / "publisher/trust/local.pub";
    if (command == "publisher" || command == "rotate" || command == "local-publisher") {
        string auth = option("--authority");
        bool rotate = command == "rotate";
        auto out = rotate ? option("--out") : "";
        count(0);
        check(!rotate || (!out.empty() && !auth.empty()), "Specify --authority and --out.", "USAGE");
        check(!inside(key, root) && !inside(pin, root), "Keep signing keys outside the checkout.");
        if (!auth.empty()) {
            Path target = rotate ? caller / out : home, authority = caller / auth;
            check(!developer && !inside(target, root) && !inside(authority, root) && !inside(authority, home) &&
                      !inside(authority, target) && (!rotate || !inside(target, home)),
                  "Use a separate authority and a new external signing home.");
            auto trust = issue(target, authority, rotate ? read_file(pin, 70000) : "");
            info["format"] = 2;
            info["home"] = target.string();
            info["trust"] = (target / "publisher/trust/local.pub").string();
            info["generation"] = int(trust.at(1984 + 8));
            info["signer"] = digest(trust.substr(trust.size() - 3373 - 1984, 1984));
            return info;
        }
        if (!fs::exists(key)) {
            check(!fs::exists(pin), "A publisher already exists.");
            exclusive(key, Signer::create(32));
        }
        auto signer = Signer::load(key);
        check(!signer.ml, "This is a dual publisher.");
        if (!fs::exists(pin)) exclusive(pin, signer.public_bytes());
        check(read_file(pin) == signer.public_bytes(), "Different publisher.");
        info["publisher"] = "ready";
        info["scope"] = developer ? "local" : "SDK only";
        return info;
    }
    string cases, old, output;
    if (command == "test") {
        auto flag = std::find(args.begin(), args.end(), "--allow-cpu");
        check(flag != args.end(), "Testing requires --allow-cpu.", "USAGE");
        args.erase(flag);
        cases = option("--cases");
        check(!cases.empty(), "Specify --cases.", "USAGE");
    }
    if (command == "resign") {
        old = option("--from-home");
        output = option("--output");
        check(!old.empty() && output.ends_with(".strata"), "Choose --from-home and --output.", "USAGE");
    }
    count(1);
    Path path = caller / args[0];
    Package app;
    if (command == "build" || command == "check" || developer || command == "package-dual") {
        bool local = developer || command == "package-dual";
        Project project(path, !local);
        if (command == "check") {
            info["id"] = project.app.id;
            info["version"] = project.app.version;
            info["target"] = "linux-x86_64";
            return info;
        }
        check(!inside(key, path) && fs::exists(key) && fs::exists(pin),
              "Initialize a separate publisher first.", "TRUST");
        auto signer = Signer::load(key);
        check(command != "package-dual" || signer.ml, "Expected a dual signing home.");
        fs::create_directories("build");
        TemporaryDirectory tmp((root / "build/sdk-XXXXXX").string());
        if (!local) project.compile(path, tmp.dir);
        auto body = project.bundle(local ? root / "build" : tmp.dir, tmp.dir);
        app = signer.seal(body, read_file(pin, 70000));
        path = (local ? env_path("STRATA_PACKAGE_DIR", root / "dist") : path / "dist") /
               (app.id + "-" + app.version + (command == "package-dual" ? "-dual" : "") + ".strata");
        app = publish(path, app, local);
    } else {
        check(command == "test" || command == "preview" || command == "verify" || command == "resign",
              "Unknown SDK command.", "USAGE");
        check(fs::exists(pin), "Initialize a publisher first.", "TRUST");
        string trust = read_file(pin, 70000);
        code = "VERIFY";
        auto original =
            command == "resign" ? read_file(caller / old / "publisher/trust/local.pub", 70000) : trust;
        app = verify(read_file(path), original);
        check(app.sdk || command == "resign", "Missing SDK version.", "VERSION");
        code = "INVALID";
        if (command == "resign") {
            check(original.size() > 1984 && trust.size() > original.size(), "Expected newer release keys.");
            transition_key(original, string(8, 0) + trust.substr(1984));
            auto body = app.raw.substr(8 + original.size() - 1984 + 3373);
            app = Signer::load(key).seal(body, trust);
            path = caller / output;
            exclusive(path, app.raw);
        }
        if (command == "test") info["passed"] = test(app, caller / cases);
        if (command == "preview") {
            TemporaryDirectory tmp("/tmp/strata-sdk-XXXXXX");
            {
                Library db(tmp.dir, trust);
                db.replace(app);
            }
            g_setenv("STRATA_NATIVE_PROFILE", tmp.dir.c_str(), TRUE);
            g_setenv("STRATA_NATIVE_KEY", pin.c_str(), TRUE);
            g_setenv("STRATA_OPEN_APP", app.id.c_str(), TRUE);
            run({"build/linux-x86_64/strata-gtk"}, "IO");
        }
    }
    info["id"] = app.id;
    info["version"] = app.version;
    info["package"] = fs::canonical(path).string();
    info["publisher"] = app.publisher;
    info["signer"] = app.signer;
    info["sha256"] = digest(app.raw);
    info["generation"] = app.generation;
    info["format"] = app.generation ? 2 : 1;
    return info;
}
} // namespace sdk
int main(int argc, char **argv) {
    using namespace sdk;
    umask(0077);
    Value response;
    response["sdk"] = 1;
    std::vector<string> args(argv + 1, argv + argc);
    bool machine = !args.empty() && args.front() == "--json";
    if (machine) args.erase(args.begin());
    try {
        caller = fs::current_path();
        root = fs::canonical("/proc/self/exe").parent_path().parent_path().parent_path();
        fs::current_path(root);
        response["result"] = execute(args);
        response["ok"] = true;
    } catch (const std::exception &e) {
        if (string(e.what()).starts_with("Unsupported Strata SDK")) code = "VERSION";
        response["ok"] = false;
        response["error"]["code"] = code;
        response["error"]["message"] = e.what();
    }
    bool success = response["ok"].asBool();
    Json::StreamWriterBuilder settings;
    if (machine) settings["indentation"] = "";
    (machine || success ? std::cout : std::cerr)
        << Json::writeString(settings, machine ? response : response[success ? "result" : "error"]) << '\n';
    return success ? 0 : 1;
}
