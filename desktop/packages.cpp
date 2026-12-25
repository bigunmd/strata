// Native file and library adapters for one trusted SDK v1 installation per profile.
#include "packages.hpp"
#include "runner.hpp"
#include <openssl/evp.h>
#include <toml++/toml.hpp>
#include <zip.h>
#include <sys/stat.h>
#include <memory>
#include <regex>
#include <set>
#include <map>

namespace desktop {
static void require(bool ok, const char *reason) {
    if (!ok) throw std::runtime_error(reason);
}

string read_file(const string &path, size_t limit) {
    int fd = open(path.c_str(), O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    require(fd >= 0, "Cannot open the selected file.");
    struct File { int fd; ~File() { close(fd); } } file{fd};
    struct stat st{};
    require(!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size > 0 && size_t(st.st_size) <= limit,
            "Expected a regular file within the size limit.");
    string data(st.st_size, 0);
    size_t pos = 0;
    while (pos < data.size()) {
        auto n = read(fd, data.data() + pos, data.size() - pos);
        require(n > 0, "Incomplete file.");
        pos += n;
    }
    char extra;
    require(read(fd, &extra, 1) == 0, "File changed during review.");
    return data;
}

static std::map<string, string> unpack(const string &body) {
    auto *source = zip_source_buffer_create(body.data(), body.size(), 0, nullptr);
    require(source, "Cannot read archive.");
    std::unique_ptr<zip_t, decltype(&zip_discard)> zip(
        zip_open_from_source(source, ZIP_RDONLY | ZIP_CHECKCONS, nullptr), zip_discard);
    if (!zip) zip_source_free(source);
    require(bool(zip), "Invalid archive.");
    auto count = zip_get_num_entries(zip.get(), 0);
    require(count > 0 && count <= 64, "Invalid package inventory.");
    std::map<string, string> files;
    size_t remaining = 32 << 20;
    for (int i = 0; i < count; ++i) {
        zip_stat_t st{};
        zip_uint8_t system;
        zip_uint32_t attrs;
        require(!zip_stat_index(zip.get(), i, 0, &st) && st.name && st.size <= remaining &&
                !zip_file_get_external_attributes(zip.get(), i, 0, &system, &attrs) &&
                (system != ZIP_OPSYS_UNIX || !(attrs >> 16 & S_IFMT) || S_ISREG(attrs >> 16)) &&
                st.comp_method == ZIP_CM_STORE && st.encryption_method == ZIP_EM_NONE &&
                !files.contains(st.name), "Unsupported package entry.");
        remaining -= st.size;
        auto *entry = zip_fopen_index(zip.get(), i, 0);
        require(entry, "Missing resource.");
        auto &data = files[st.name];
        data.resize(st.size);
        auto n = zip_fread(entry, data.data(), data.size());
        int status = zip_fclose(entry);
        require(!status && n == zip_int64_t(st.size), "Incomplete package entry.");
    }
    return files;
}

static bool utf8(const string &s) { return g_utf8_validate(s.data(), s.size(), nullptr); }

Package verify(const string &raw, const string &key) {
    const string magic("STRATA\0\1", 8);
    require(raw.size() > 72 && raw.size() <= (32 << 20) && raw.starts_with(magic) && key.size() == 32,
            "This preview requires a v1 Ed25519 package and a pinned public key.");
    auto bytes = [](const string &s) { return reinterpret_cast<const unsigned char *>(s.data()); };
    std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)> pub(
        EVP_PKEY_new_raw_public_key(EVP_PKEY_ED25519, nullptr, bytes(key), key.size()), EVP_PKEY_free);
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    string body = raw.substr(72), message = magic + body;
    require(pub && ctx && EVP_DigestVerifyInit(ctx.get(), nullptr, nullptr, nullptr, pub.get()) == 1 &&
            EVP_DigestVerify(ctx.get(), bytes(raw) + 8, 64, bytes(message), message.size()) == 1,
            "Signature mismatch. Check the file and trusted publisher.");
    Package p;
    auto *digest = g_compute_checksum_for_data(G_CHECKSUM_SHA256, bytes(key), key.size());
    p.publisher = digest;
    g_free(digest);
    auto files = unpack(body);
    require(files.contains("app.toml") && files.contains("index.html") && files.at("app.toml").size() <= 65536,
            "Missing app manifest or page.");
    auto m = toml::parse(files.at("app.toml"));
    auto modes = m["modes"].as_table();
    auto resources = m["resources"].as_array();
    require(m["protocol"].value_exact<int64_t>() == 2 && m["sdk"].value_exact<int64_t>() == 1 &&
            m["actions"].value_exact<int64_t>() == 1 && resources && modes && modes->size() == 1 &&
            m.size() == 8 + size_t(m.contains("updates")) &&
            (!m.contains("updates") || m["updates"].is_string()),
            "Expected SDK v1 with one CPU mode and no save schema.");
    p.id = m["id"].value_or("");
    p.title = m["title"].value_or("");
    p.version = m["version"].value_or("");
    p.mode = modes->begin()->first.str();
    const std::regex name("[a-z][a-z0-9-]{0,62}");
    std::smatch parts;
    require(std::regex_match(p.id, name) && p.id != "library" && std::regex_match(p.mode, name) &&
            std::regex_match(p.title, std::regex("[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}")) &&
            std::regex_match(p.version, parts, std::regex(R"((\d{1,6})\.(\d{1,6})\.(\d{1,6}))")),
            "Invalid app identity or version.");
    for (int i = 0; i < 3; ++i) p.numbers[i] = std::stoul(parts[i + 1]);
    auto mode = (*modes)[p.mode];
    auto variants = mode["variants"].as_table();
    string binary = mode["variants"]["linux-x86_64"].value_or("");
    require(mode.is_table() && mode.as_table()->size() == 2 + size_t(bool(mode["label"])) &&
            (!mode["label"] || mode["label"].is_string()) && mode["requires"].value<string>() == "cpu" &&
            variants && variants->size() == 1 &&
            std::regex_match(binary, std::regex("[a-z0-9][a-z0-9_-]{0,80}")), "Expected one Linux x86-64 CPU module.");
    string module_name = "bin/linux-x86_64/" + binary;
    require(files.contains(module_name), "Missing native module.");
    p.executable = files.at(module_name);
    const auto &elf = p.executable;
    require(elf.size() >= 64 && elf.starts_with("\177ELF\2\1") && (elf[16] == 2 || elf[16] == 3) &&
            !elf[17] && elf[18] == 62 && !elf[19], "Expected an x86-64 executable.");
    std::set<string> declared;
    for (auto &item : *resources) {
        string file = item.value_or("");
        require(std::regex_match(file, std::regex(R"([a-z0-9_-]{1,80}\.(css|js))")) &&
                declared.insert(file).second && files.contains(file) && utf8(files.at(file)), "Invalid resource.");
    }
    const auto &html = files.at("index.html");
    require(files.size() == 3 + declared.size() && !html.empty() && utf8(html), "Unexpected files or encoding.");
    std::regex include(R"(<!-- include ([a-z0-9_-]+\.(css|js)) -->)");
    std::set<string> used;
    size_t cursor = 0;
    for (std::sregex_iterator it(html.begin(), html.end(), include), end; it != end; ++it) {
        string file = (*it)[1];
        require(declared.contains(file) && used.insert(file).second, "Unexpected resource reference.");
        p.html.append(html, cursor, it->position() - cursor);
        p.html += files.at(file);
        cursor = it->position() + it->length();
    }
    p.html += html.substr(cursor);
    require(used == declared, "Unused resource.");
    p.raw = raw;
    return p;
}

void newer(const Package &before, const Package &after) {
    string data{5, char(before.id == after.id), char(before.publisher == after.publisher)};
    for (int i = 0; i < 3; ++i)
        for (auto n : {before.numbers[i], after.numbers[i]})
            for (unsigned shift : {0, 8, 16}) data += char(n >> shift);
    char *args[] = {const_cast<char *>(runtime), nullptr};
    auto decision = invoke(args, data, false);
    require(decision.code == 0 && decision.data == "\5", "Rattle requires a newer version of the same app and publisher.");
}

struct Query {
    sqlite3_stmt *q = nullptr;
    Query(sqlite3 *db, const char *sql) {
        require(sqlite3_prepare_v2(db, sql, -1, &q, nullptr) == SQLITE_OK, "Cannot prepare library operation.");
    }
    ~Query() { sqlite3_finalize(q); }
    void bind(int index, const string &s) {
        require(sqlite3_bind_blob(q, index, s.data(), s.size(), SQLITE_TRANSIENT) == SQLITE_OK, "Cannot bind record.");
    }
    bool row() {
        int rc = sqlite3_step(q);
        require(rc == SQLITE_DONE || rc == SQLITE_ROW, "Cannot access the private library.");
        return rc == SQLITE_ROW;
    }
    string blob(int col) {
        int n = sqlite3_column_bytes(q, col);
        auto *s = static_cast<const char *>(sqlite3_column_blob(q, col));
        require(s || !n, "Cannot read record.");
        return n ? string(s, n) : string();
    }
};

void Library::exec(const char *sql) {
    require(sqlite3_exec(db, sql, nullptr, nullptr, nullptr) == SQLITE_OK,
            "Cannot write this profile. Check free space and close other copies.");
}

Library::Library(const string &root, string public_key) : key(std::move(public_key)) {
    struct stat st{};
    require(key.size() == 32 && !g_mkdir_with_parents(root.c_str(), 0700) &&
            !lstat(root.c_str(), &st) && S_ISDIR(st.st_mode) && st.st_uid == getuid() && !(st.st_mode & 077),
            "Choose a private profile and a 32-byte publisher key.");
    try {
        int flags = SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOFOLLOW;
        require(sqlite3_open_v2((root + "/native.sqlite").c_str(), &db, flags, nullptr) == SQLITE_OK,
                "Cannot open the private library.");
        sqlite3_limit(db, SQLITE_LIMIT_LENGTH, 34 << 20);
        exec("PRAGMA trusted_schema=OFF; PRAGMA synchronous=FULL; PRAGMA locking_mode=EXCLUSIVE;"
             "BEGIN EXCLUSIVE; CREATE TABLE IF NOT EXISTS app(slot INTEGER PRIMARY KEY, archive BLOB NOT NULL,"
             "save BLOB, cache BLOB); COMMIT;");
    } catch (...) { sqlite3_close(db); throw; }
}

Library::~Library() { sqlite3_close(db); }

std::optional<Package> Library::load(int slot) {
    Query query(db, "SELECT archive FROM app WHERE slot=?");
    sqlite3_bind_int(query.q, 1, slot);
    if (!query.row()) return {};
    return verify(query.blob(0), key);
}

Package Library::inspect(const string &path) {
    auto candidate = verify(read_file(path), key);
    if (auto active = load()) newer(*active, candidate);
    return candidate;
}

void Library::replace(const Package &candidate, bool restore) {
    auto checked = verify(candidate.raw, key);
    auto active = load();
    exec("BEGIN IMMEDIATE");
    try {
        if (restore) {
            auto previous = load(2);
            require(active && previous && previous->raw == checked.raw && previous->id == active->id &&
                    previous->publisher == active->publisher, "Recovery copy unavailable.");
            exec("UPDATE app SET slot=-slot; UPDATE app SET slot=3+slot;");
        } else {
            if (active) {
                newer(*active, checked);
                exec("DELETE FROM app WHERE slot=2; UPDATE app SET slot=2 WHERE slot=1;");
            }
            Query write(db, "INSERT INTO app(slot,archive,save) VALUES(1,?,(SELECT save FROM app WHERE slot=2))");
            write.bind(1, checked.raw);
            write.row();
        }
        exec("COMMIT");
    } catch (...) {
        sqlite3_exec(db, "ROLLBACK", nullptr, nullptr, nullptr);
        throw;
    }
}

std::optional<string> Library::record(const Package &app, int slot, const string *value) {
    require(slot == 1 || slot == 2, "Unknown record.");
    auto installed = load();
    require(installed && installed->raw == app.raw, "This tab no longer matches the installed app.");
    if (value) {
        size_t n = value->size();
        require(n < (1 << 24) && utf8(*value), "Invalid record.");
        char *args[] = {const_cast<char *>(runtime), nullptr};
        auto limit = invoke(args, {4, char(slot), char(n), char(n >> 8), char(n >> 16)}, false);
        require(!limit.code && limit.data.size() == 3, "Storage quota exceeded or runtime unavailable.");
        Query write(db, slot == 1 ? "UPDATE app SET save=? WHERE slot=1" : "UPDATE app SET cache=? WHERE slot=1");
        write.bind(1, *value);
        write.row();
        return {};
    }
    Query read(db, "SELECT save,cache FROM app WHERE slot=1");
    if (!read.row() || sqlite3_column_type(read.q, slot - 1) == SQLITE_NULL) return {};
    return read.blob(slot - 1);
}
}
