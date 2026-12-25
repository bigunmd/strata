// One-way snapshot. No migration code runs at browser startup.
#include "packages.hpp"
#include <glib.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <filesystem>
#include <iostream>
#include <regex>
#include <vector>

namespace {
using namespace desktop;
namespace fs = std::filesystem;
using Path = fs::path;
void need(bool ok, const char *reason) {
    if (!ok) throw std::runtime_error(reason);
}
struct ReadLock {
    int fd;
    explicit ReadLock(const Path &path)
        : fd(open(path.c_str(), O_RDONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC)) {
        need(fd >= 0 && !flock(fd, LOCK_EX | LOCK_NB), "Close all windows using the source profile.");
    }
    ~ReadLock() { close(fd); }
};
bool present(Path file) {
    auto type = fs::symlink_status(file);
    if (!fs::exists(type)) return false;
    need(fs::is_regular_file(type) && fs::hard_link_count(file) == 1 && fs::canonical(file) == file,
         "Expected a regular file in the original profile.");
    return true;
}
std::optional<string> text(Path path, size_t limit) {
    if (!present(path)) return {};
    auto data = fs::file_size(path) ? read_file(path, limit) : "";
    need(g_utf8_validate(data.data(), data.size(), nullptr), "Invalid record encoding.");
    return data;
}
string binary(const string &hex) {
    string bytes;
    for (size_t i = 0; i < hex.size(); i += 2)
        bytes += char(std::stoi(hex.substr(i, 2), nullptr, 16));
    return bytes;
}
string hash(const string &s) {
    return binary(digest(s));
}

void migrate(Path root, Path dest, Path file, const string &publisher) {
    ReadLock lock(file);
    auto id = file.stem().string();
    auto raw = read_file(file);
    Path approved = root / "trust/approved" / (id + ".pub");
    bool local = present(approved);
    auto trust = publisher;
    if (local) {
        auto receipt = read_file(approved, 70032);
        need(receipt.substr(0, 32) == hash(raw), "Changed approved file.");
        trust = receipt.substr(32);
    }
    need(!trust.empty(), "No trusted public key for this app.");
    auto authority = trust.size() == 32 ? trust : trust.substr(0, 1984);
    auto owner = digest(authority);
    Path pins = root / "trust/pins" / owner;
    need(!present(pins / (id + ".next")), "Pending signing change. Finish recovery in the source profile.");
    if (present(pins / (id + ".cert"))) {
        auto pin = read_file(pins / (id + ".cert"), 69000);
        need(trust.size() > 1984, "Unexpected signing record.");
        if (local)
            transition_key(authority + pin, string(8, 0) + trust.substr(1984));
        else
            trust = transition_key(trust, string(8, 0) + pin);
    }
    auto app = verify(raw, trust);
    need(app.id == id, "App ID mismatch.");
    Path store = root / "storage" / owner / id;
    auto scope = digest(store.string());
    auto route = store.parent_path() / ("." + id + ".location");
    if (present(route)) {
        string data = read_file(route, 4200);
        auto token = data.substr(0, 32);
        need(data.size() > 33 && data[32] == '\n' && std::regex_match(token, std::regex("[0-9a-f]{32}")),
             "Invalid storage reference.");
        store = data.substr(33);
        need(store.is_absolute() && fs::canonical(store) == store &&
                 store.filename() == "Strata-" + id + "-" + scope.substr(0, 12) &&
                 present(store / ".strata-owner") &&
                 read_file(store / ".strata-owner", 97) == scope + "\n" + token,
             "Reconnect the original data location first.");
    }
    auto save = text(store / "data", 65536), cache = text(store / "cache", 262144);
    Path recovery = root / "recovery" / owner;
    need(!present(recovery / (id + ".pending")), "Pending recovery in the source profile.");
    std::optional<Package> old;
    std::optional<string> backup;
    auto previous = recovery / (id + ".previous");
    if (present(previous)) {
        auto point = read_file(previous, (32 << 20) + 65644);
        need(point.size() > 108 && point.substr(0, 32) == hash(point.substr(32)) &&
                 point.substr(32, 8) == "STRREC01" && point.substr(40, 32) == binary(scope) &&
                 point.substr(72, 32) == hash(raw),
             "Damaged or stale snapshot.");
        uint32_t length = 0;
        for (size_t i = 104; i < 108; ++i)
            length = (length << 8) + (unsigned char)point[i];
        if (length != UINT32_MAX) {
            need(length <= 65536 && point.size() > 108 + length, "Invalid saved record.");
            backup = point.substr(108, length);
            need(g_utf8_validate(backup->data(), length, nullptr), "Invalid backup encoding.");
        }
        old = verify(point.substr(108 + backup.value_or("").size()), trust);
    }
    auto folder = dest / ((local ? "approved-" : "app-1-") + id);
    Library db(folder, local ? "" : publisher);
    db.seed(app, local, save, cache, old, backup);
    need(db.load()->raw == raw && !db.access(app), "Failed to validate migrated app.");
    std::cout << "Verified " << app.caption() << " (" << save.value_or("").size() << " B saved)\n";
}
} // namespace

int main(int argc, char **argv) try {
    umask(0077);
    need(argc == 3, "Usage: strata-migrate OLD_PROFILE NEW_DIRECTORY");
    auto root = fs::canonical(argv[1]), dest = fs::weakly_canonical(fs::absolute(argv[2]));
    need(!fs::exists(dest) && *dest.lexically_relative(root).begin() == ".." &&
             fs::is_directory(dest.parent_path()),
         "Choose a new directory outside the source profile.");
    need(fs::canonical(root / "apps") == root / "apps", "Invalid profile.");
    ReadLock apps(root / "apps");
    auto pin = root / "trust/local.pub";
    string publisher = present(pin) ? read_file(pin, 70000) : "";
    auto tmp = dest.string() + ".tmp-XXXXXX";
    need(mkdtemp(tmp.data()), "Cannot stage migration.");
    try {
        if (!publisher.empty()) {
            fs::create_directory(Path(tmp) / "trust");
            fs::copy_file(pin, Path(tmp) / "trust/local.pub");
            need(read_file(Path(tmp) / "trust/local.pub") == publisher, "Trust record changed.");
        }
        unsigned count = 0;
        for (const auto &item : fs::directory_iterator(root / "apps")) {
            auto path = item.path();
            if (path.extension() != ".strata") continue;
            need(present(path), "Missing archive.");
            migrate(root, tmp, path, publisher);
            ++count;
        }
        need(count && !renameat2(AT_FDCWD, tmp.c_str(), AT_FDCWD, dest.c_str(), RENAME_NOREPLACE),
             "No installed apps or destination unavailable.");
        std::cout << "Imported " << count << " apps into " << dest
                  << ". Permissions reset. Source unchanged.\n";
    } catch (...) {
        fs::remove_all(tmp);
        throw;
    }
    return 0;
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
