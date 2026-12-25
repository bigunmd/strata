// Native file and library adapters for a pinned publisher and its installed application.
#include "packages.hpp"
#include "runner.hpp"
#include <openssl/evp.h>
#include <openssl/ssl.h>
#include <netdb.h>
#include <toml++/toml.hpp>
#include <zip.h>
#include <filesystem>
#include <json/json.h>
#include <sys/stat.h>
#include <memory>
#include <regex>
#include <sstream>
#include <set>
#include <map>

namespace desktop {
static void require(bool ok, const char *reason) {
    if (!ok) throw std::runtime_error(reason);
}

#include "https.hpp"

string digest(const string &data) {
    auto *hash = g_compute_checksum_for_data(G_CHECKSUM_SHA256,
        reinterpret_cast<const unsigned char *>(data.data()),data.size());
    string hex(hash);
    g_free(hash);
    return hex;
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

// OpenSSL performs both one-shot signature checks. Never retry a dual key as v1.
static void check_signature(const char *algorithm, const string &key, const string &signature,
                            const string &message) {
    auto bytes = [](const string &s) { return reinterpret_cast<const unsigned char *>(s.data()); };
    std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)> pub(
        EVP_PKEY_new_raw_public_key_ex(nullptr, algorithm, nullptr, bytes(key), key.size()), EVP_PKEY_free);
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    require(pub && ctx && EVP_DigestVerifyInit_ex(ctx.get(), nullptr, nullptr, nullptr, nullptr, pub.get(), nullptr) == 1 &&
            EVP_DigestVerify(ctx.get(), bytes(signature), signature.size(), bytes(message), message.size()) == 1,
            "Signature mismatch or unsupported algorithm.");
}

static void check_both(const string &key, const string &signature, const string &message) {
    check_signature("ED25519", key.substr(0, 32), signature.substr(0, 64), message);
    check_signature("ML-DSA-65", key.substr(32), signature.substr(64), message);
}

static void follows(const string &next, const string &base) {
    constexpr size_t pair=1984;
    for (auto *trust : {&base,&next}) {
        require(trust->size()>=pair+9 && trust->substr(pair,8)=="STRKEYS2","Invalid publisher certificate.");
        size_t generation=(unsigned char)(*trust)[pair+8];
        auto length=9+generation*pair;
        require(generation && generation<=32 && trust->size()==pair+length+3373,"Invalid key history.");
        check_both(trust->substr(0,pair),trust->substr(pair+length),trust->substr(pair,length));
    }
    require(next.substr(0,pair)==base.substr(0,pair) && next.size()>=base.size() &&
            next.compare(pair+9,base.size()-pair-9-3373,base,pair+9,base.size()-pair-9-3373)==0,
            "Retired release or conflicting key history.");
}

string transition_key(const string &key, const string &raw) {
    require(raw.size()>16 && key.size()>1984, "Missing release key.");
    string next=key.substr(0,1984)+raw.substr(8,9+1984*(unsigned char)raw[16]+3373);
    follows(next,key);
    return next;
}

static string envelope(const string &raw, const string &key, Package &p) {
    constexpr size_t pair_size = 32 + 1952, signatures = 64 + 3309;
    require(raw.size() > 72 && raw.size() <= (32 << 20), "Invalid signed package length.");
    string authority, body;
    if (key.size() == 32) {
        require(raw.starts_with(string("STRATA\0\1", 8)), "Expected a v1 package.");
        authority = key;
        body = raw.substr(72);
        check_signature("ED25519", key, raw.substr(8, 64), raw.substr(0, 8) + body);
    } else {
        require(key.size() >= pair_size + 9 && raw.starts_with(string("STRATA\0\2", 8)),
                "Expected a dual-signed package and pinned release certificate.");
        authority = key.substr(0, pair_size);
        string cert = key.substr(pair_size);
        p.generation = static_cast<unsigned char>(cert[8]);
        size_t length = 9 + p.generation * pair_size, end = 8 + cert.size();
        require(cert.starts_with("STRKEYS2") && p.generation >= 1 && p.generation <= 32 &&
                cert.size() == length + signatures && raw.size() > end + signatures &&
                raw.compare(8, cert.size(), cert) == 0, "Release certificate must match the approved generation.");
        check_both(authority, cert.substr(length), cert.substr(0, length));
        std::set<string> classical{authority.substr(0, 32)}, post_quantum{authority.substr(32)};
        string release;
        for (size_t i = 9; i < length; i += pair_size) {
            release = cert.substr(i, pair_size);
            require(classical.insert(release.substr(0, 32)).second &&
                    post_quantum.insert(release.substr(32)).second, "Duplicate release key.");
        }
        body = raw.substr(end + signatures);
        check_both(release, raw.substr(end, signatures), raw.substr(0, end) + body);
    }
    p.publisher = digest(authority);
    p.signer = p.generation ? desktop::digest(key.substr(key.size()-3373-pair_size,pair_size)) : p.publisher;
    p.trust = key;
    return body;
}

static void parse_package(Package &p, std::map<string,string> files, bool source) {
    require(files.contains("app.toml") && files.contains("index.html") && files.at("app.toml").size() <= 65536,
            "Missing app manifest or page.");
    auto m = toml::parse(files.at("app.toml"));
    auto modes = m["modes"].as_table();
    auto resources = m["resources"].as_array();
    p.actions=m.contains("actions");
    p.sdk=m.contains("sdk");
    if (p.sdk) require(m["sdk"].value_exact<int64_t>()==1,"Unsupported Strata SDK version.");
    require(m["protocol"].value_exact<int64_t>() == 2 &&
            ((!p.actions && !p.sdk) || m["actions"].value_exact<int64_t>() == 1) && resources && modes && !modes->empty() &&
            modes->size() <= 8 && m.size() == 6 + size_t(p.actions) + size_t(m.contains("sdk")) +
                size_t(m.contains("updates")) + size_t(m.contains("save")) &&
            (!m.contains("updates") || m["updates"].is_string()), "Expected protocol 2 with native actions.");
    if (m.contains("updates")) {
        p.channel = m["updates"].value_or("");
        require(valid_url(p.channel), "Invalid HTTPS update channel.");
    }
    if (m.contains("save")) {
        auto *table=m["save"].as_table();
        require(table && !table->empty() && table->size()<=64,"Invalid save schema.");
        for (const auto &[field,rule]:*table) {
            if (auto items=rule.as_array()) {
                require(!items->empty() && std::all_of(items->begin(),items->end(),
                    [](auto &item){return item.is_integer();}), "Expected integer choices.");
            } else {
                auto range=rule.as_table();
                require(range && range->size()==3,"Expected a range.");
                auto lo=(*range)["min"].value_exact<int64_t>(), hi=(*range)["max"].value_exact<int64_t>();
                auto step=(*range)["step"].value_exact<int64_t>();
                require(lo && hi && step && *lo<=*hi && *step>0,"Invalid range.");
            }
        }
        std::ostringstream schema;
        schema << *m["save"].as_table();
        p.schema = schema.str();
    }
    p.id = m["id"].value_or("");
    p.title = m["title"].value_or("");
    p.version = m["version"].value_or("");
    const std::regex name("[a-z][a-z0-9-]{0,62}");
    std::smatch parts;
    require(std::regex_match(p.id, name) && p.id != "library" && p.id != "pore-volume" && p.id != "echo" &&
            std::regex_match(p.title, std::regex("[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}")) &&
            std::regex_match(p.version, parts, std::regex(R"((\d{1,6})\.(\d{1,6})\.(\d{1,6}))")),
            "Invalid app identity or version.");
    for (int i = 0; i < 3; ++i) p.numbers[i] = std::stoul(parts[i + 1]);
    std::set<string> programs;
    for (auto &[key_name, spec] : *modes) {
        string mode_name(key_name.str());
        auto mode = toml::node_view(spec);
        auto variants = mode["variants"].as_table();
        string binary = mode["variants"]["linux-x86_64"].value_or("");
        string access = mode["requires"].value_or("");
        require(std::regex_match(mode_name, name) && mode.is_table() &&
                mode.as_table()->size() == 2 + size_t(bool(mode["label"])) &&
                (!mode["label"] || mode["label"].is_string()) && (access == "cpu" || access == "gpu") &&
                variants && variants->size() <= 4 &&
                std::regex_match(binary, std::regex("[a-z0-9][a-z0-9_-]{0,80}")), "Invalid CPU or GPU mode.");
        unsigned char targets=1;
        for (auto &[target,item]:*variants) {
            auto name=target.str();
            if (name=="linux-x86_64") continue;
            int bit=name=="windows-x86_64" ? 2 : name=="macos-aarch64" ? 4 : name=="macos-x86_64" ? 8 : 0;
            string filename=item.value_or("");
            require(bit && std::regex_match(filename,std::regex(R"([a-z0-9][a-z0-9_-]{0,80}(\.exe)?)")),"Invalid target or filename.");
            auto full="bin/"+string(name)+"/"+filename;
            require(programs.insert(full).second && (source || files.contains(full)),"Missing or duplicate variant.");
            targets|=bit;
        }
        string path = "bin/linux-x86_64/" + binary;
        require((source || files.contains(path)) && programs.insert(path).second, "Missing or repeated native module.");
        if (source) continue;
        const auto &elf = files.at(path);
        require(elf.size() >= 64 && elf.starts_with("\177ELF\2\1") && (elf[16] == 2 || elf[16] == 3) &&
                !elf[17] && elf[18] == 62 && !elf[19], "Expected an x86-64 executable.");
        unsigned char mask = access == "cpu" ? 1 : 2;
        p.modes.emplace(mode_name, Module{elf, mask, targets});
        p.capabilities |= mask;
    }
    std::set<string> declared;
    for (auto &item : *resources) {
        string file = item.value_or("");
        require(std::regex_match(file, std::regex(R"([a-z0-9_-]{1,80}\.(css|js))")) &&
                declared.insert(file).second && files.contains(file) && utf8(files.at(file)), "Invalid resource.");
    }
    const auto &html = files.at("index.html");
    require(files.size() == 2 + (source ? 0 : programs.size()) + declared.size() && !html.empty() && utf8(html), "Unexpected files or encoding.");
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
}

Package check_source(std::map<string,string> files) {
    Package p;
    parse_package(p,std::move(files),true);
    return p;
}

std::map<string,string> inventory(const Package &app) {
    Package p;
    return unpack(envelope(app.raw,app.trust,p));
}

Package verify(const string &raw, const string &key) {
    Package p;
    parse_package(p,unpack(envelope(raw,key,p)),false);
    p.raw = raw;
    return p;
}

void newer(const Package &before, const Package &after) {
    require(before.trust == after.trust, "Approve new keys separately.");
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

Library::Library(const string &root, string public_key) : key(std::move(public_key)), profile(std::filesystem::absolute(root)) {
    struct stat st{};
    require(!g_mkdir_with_parents(root.c_str(), 0700) &&
            !lstat(root.c_str(), &st) && S_ISDIR(st.st_mode) && st.st_uid == getuid() && !(st.st_mode & 077),
            "Choose a private profile and a pinned publisher key.");
    try {
        int flags = SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOFOLLOW | SQLITE_OPEN_URI;
        require(sqlite3_open_v2((root + "/native.sqlite").c_str(), &db, flags, nullptr) == SQLITE_OK,
                "Cannot open the private library.");
        sqlite3_limit(db, SQLITE_LIMIT_LENGTH, 34 << 20);
        exec("PRAGMA trusted_schema=OFF; PRAGMA synchronous=FULL; PRAGMA locking_mode=EXCLUSIVE;"
             "BEGIN EXCLUSIVE; CREATE TABLE IF NOT EXISTS app(slot INTEGER PRIMARY KEY, archive BLOB NOT NULL,"
             "save BLOB, cache BLOB);"
             "CREATE TABLE IF NOT EXISTS retained(slot INTEGER PRIMARY KEY, id BLOB, publisher BLOB, schema BLOB);"
             "CREATE TABLE IF NOT EXISTS location(slot INTEGER PRIMARY KEY, folder BLOB, token BLOB);"
             "CREATE TABLE IF NOT EXISTS approval(slot INTEGER PRIMARY KEY,hash BLOB,trust BLOB);"
             "CREATE TABLE IF NOT EXISTS signing(slot INTEGER PRIMARY KEY,id BLOB,trust BLOB);"
             "CREATE TABLE IF NOT EXISTS consent(singleton INTEGER PRIMARY KEY CHECK(singleton=1),"
             "publisher BLOB, app_id BLOB, digest BLOB, mask INTEGER); COMMIT;");
        Query approved(db,"SELECT hash,trust FROM approval WHERE slot=1");
        if (approved.row()) {
            exact=approved.blob(0);
            require(key.empty() && exact.size()==64,"Expected an exact-file approval.");
            key=approved.blob(1);
        }
        Query pin(db,"SELECT trust FROM signing WHERE slot=1");
        if (pin.row()) {
            auto approved=pin.blob(0);
            if (!key.empty()) follows(approved,key);
            key=approved;
        }
    } catch (...) { sqlite3_close(db); throw; }
}

Library::~Library() { sqlite3_close(db); }

std::optional<Package> Library::load(int slot) {
    Query query(db, "SELECT archive FROM app WHERE slot=?");
    sqlite3_bind_int(query.q, 1, slot);
    if (!query.row()) return {};
    auto bytes=query.blob(0);
    require(exact.empty() || digest(bytes)==exact,"The approved file changed.");
    return verify(bytes, key);
}

Package Library::inspect(const string &path) {
    auto candidate=proposal(read_file(path));
    auto active=load();
    require(!active || active->raw!=candidate.raw,"Already up to date.");
    return candidate;
}

Package Library::proposal(const string &raw) {
    auto active=load();
    require(exact.empty(),"Approval covers only this file. Remove and review the replacement.");
    auto candidate=verify(raw, key.size()==32 ? key : transition_key(key,raw));
    if (active && active->raw!=raw) {
        if (candidate.generation>active->generation) {
            require(unpack(envelope(raw,candidate.trust,candidate))==unpack(envelope(active->raw,key,*active)),
                    "Rotate keys on unchanged application files first.");
        } else newer(*active,candidate);
    }
    return candidate;
}

// Seed a new database before the profile is published. The first open moves
// the live records into a vault under the final directory name.
void Library::seed(const Package &app, bool local, const std::optional<string> &save,
                   const std::optional<string> &cache,const std::optional<Package> &previous,
                   const std::optional<string> &backup) {
    require(!load() && retained_id().empty() && !load(2),"Migration needs an empty library.");
    if (local) require(key.empty() && !previous,"Invalid file-specific approval.");
    else if (app.generation) follows(app.trust,key);
    else require(key==app.trust,"Publisher changed.");
    auto checked=verify(app.raw,app.trust);
    if (previous) {
        auto old=verify(previous->raw,app.trust);
        require(old.id==checked.id && old.publisher==checked.publisher,"Recovery identity changed.");
    }
    exec("BEGIN IMMEDIATE");
    try {
        auto add=[&](int slot,const Package &item,const std::optional<string> &data) {
            Query write(db,"INSERT INTO app VALUES(?,?,?,?)");
            sqlite3_bind_int(write.q,1,slot);
            write.bind(2,item.raw);
            if (data) write.bind(3,*data);
            if (slot==1 && cache) write.bind(4,*cache);
            write.row();
        };
        add(1,checked,save);
        if (previous) add(2,*previous,backup);
        if (local) {
            Query pin(db,"INSERT INTO approval VALUES(1,?,?)");
            pin.bind(1,digest(checked.raw)); pin.bind(2,app.trust); pin.row();
        }
        if (checked.generation) {
            Query pin(db,"INSERT INTO signing VALUES(1,?,?)");
            pin.bind(1,checked.id); pin.bind(2,checked.trust); pin.row();
        }
        exec("COMMIT");
        key=app.trust;
        if (local) exact=digest(checked.raw);
    } catch (...) {
        sqlite3_exec(db,"ROLLBACK",nullptr,nullptr,nullptr); throw;
    }
}

void Library::rotate(const Package &candidate) {
    auto next=proposal(candidate.raw);
    require(load() && next.trust.size()>key.size(),"Expected a newer release key.");
    exec("BEGIN IMMEDIATE");
    try {
        Query q(db,"INSERT OR REPLACE INTO signing VALUES(1,?,?)");
        q.bind(1,next.id); q.bind(2,next.trust); q.row();
        Query write(db,"UPDATE app SET archive=? WHERE slot=1");
        write.bind(1,next.raw); write.row();
        exec("DELETE FROM app WHERE slot=2; DELETE FROM consent; COMMIT;");
        key.swap(next.trust);
    } catch (...) {
        sqlite3_exec(db,"ROLLBACK",nullptr,nullptr,nullptr);
        throw;
    }
}

bool Library::reset_needed(const Package &candidate) {
    auto active=load();
    if (!active || candidate.schema.empty()) return false;
    auto value=record(*active,1);
    if (!value) return false;
    try { validate_save(candidate,*value); return false; }
    catch (const std::exception &) { return true; }
}

#include "records.hpp"

string Library::retained_id() {
    Query read(db, "SELECT id FROM retained WHERE slot=1 UNION ALL SELECT id FROM signing WHERE slot=1");
    return read.row() ? read.blob(0) : "";
}

void Library::check_reinstall(const Package &app) {
    Query read(db, "SELECT id,publisher,schema FROM retained WHERE slot=1");
    if (!read.row()) return;
    require(read.blob(0) == app.id && read.blob(1) == app.publisher,
            "Saved data belongs to another app or publisher.");
    require(read.blob(2) == app.schema, "Reinstall a version with the original save format first.");
}

void Library::remove(const Package &app, bool erase) {
    auto active = load();
    require(active && active->raw == app.raw, "Installation changed.");
    string path = folder(app);
    struct stat st{};
    {
        Attachment store(db);
        store.connect(app, path);
        require(!lstat((path + "/records.sqlite").c_str(), &st), "Cannot inspect active data.");
        exec("BEGIN IMMEDIATE");
        try {
            exec("DELETE FROM main.approval; DELETE FROM main.app; DELETE FROM main.consent; DELETE FROM main.retained;");
            if (erase) {
                exec("DELETE FROM vault.records; DELETE FROM main.location;");
            } else {
                exec("UPDATE vault.records SET cache=NULL");
                Query keep(db, "INSERT INTO main.retained VALUES(1,?,?,?)");
                keep.bind(1, app.id);
                keep.bind(2, app.publisher);
                keep.bind(3, app.schema);
                keep.row();
            }
            exec("COMMIT");
            if (!exact.empty()) { exact.clear(); if (!app.generation) key.clear(); }
        } catch (...) {
            sqlite3_exec(db, "ROLLBACK", nullptr, nullptr, nullptr);
            throw;
        }
    }
    if (erase) remove_store(path, st);
}

void Library::replace(const Package &candidate, bool restore, bool reset, bool local) {
    require(exact.empty() && (!local || (!load() && !restore)),"Local approval is limited to a fresh installation.");
    auto trust = local ? candidate.trust : key;
    if (!local && trust.size()>1984 && !load()) trust=transition_key(trust,candidate.raw);
    auto checked = verify(candidate.raw,trust);
    if (local && !key.empty()) follows(checked.trust,key);
    auto active = load();
    Attachment store(db);
    if (active) store.connect(*active, folder(*active));
    else if (!retained_id().empty() && !current_folder(db).empty()) {
        check_reinstall(checked);
        store.connect(checked, current_folder(db));
    }
    exec("BEGIN IMMEDIATE");
    try {
        if (active) exec("UPDATE app SET (save,cache)=(SELECT save,cache FROM vault.records) WHERE slot=1");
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
        if (!restore && active && !checked.schema.empty()) {
            Query read(db,"SELECT save FROM app WHERE slot=1");
            if (read.row() && sqlite3_column_type(read.q,0)!=SQLITE_NULL) {
                if (reset) exec("UPDATE app SET save=NULL WHERE slot=1");
                else validate_save(checked,read.blob(0));
            }
        }
        if (active) exec("UPDATE vault.records SET (save,cache)=(SELECT save,cache FROM app WHERE slot=1);"
                         "UPDATE app SET save=NULL,cache=NULL WHERE slot=1;");
        // Neither the new slot nor a restored snapshot inherits native authority.
        if (checked.generation && !active) {
            Query floor(db,"INSERT OR REPLACE INTO signing VALUES(1,?,?)");
            floor.bind(1,checked.id); floor.bind(2,checked.trust); floor.row();
        }
        if (local) {
            Query approve(db,"INSERT INTO approval VALUES(1,?,?)");
            approve.bind(1,digest(checked.raw)); approve.bind(2,checked.trust); approve.row();
        }
        exec("DELETE FROM retained; DELETE FROM consent; COMMIT;");
        key.swap(checked.trust);
        if (local) exact=digest(checked.raw);
    } catch (...) {
        sqlite3_exec(db, "ROLLBACK", nullptr, nullptr, nullptr);
        throw;
    }
}

// A new sandbox policy version requires fresh consent.
static string grant_binding(const Package &app) {
    auto *hex = g_compute_checksum_for_data(G_CHECKSUM_SHA256,
        reinterpret_cast<const unsigned char *>(app.raw.data()), app.raw.size());
    string digest(hex);
    g_free(hex);
    return "linux-sandbox-v1:" + digest;
}

unsigned char Library::access(const Package &app) {
    Query read(db, "SELECT mask FROM consent WHERE singleton=1 AND publisher=? AND app_id=? AND digest=?");
    read.bind(1, app.publisher);
    read.bind(2, app.id);
    read.bind(3, grant_binding(app));
    if (!read.row() || sqlite3_column_type(read.q, 0) != SQLITE_INTEGER) return 0;
    auto value = sqlite3_column_int64(read.q, 0);
    return value > 0 && value <= 3 && (value & app.capabilities) == value ? value : 0;
}

void Library::remember(const Package &app, unsigned char mask) {
    auto live = load();
    require(live && live->raw == app.raw && (mask & app.capabilities) == mask,
            "Cannot change access for this installation.");
    if (!mask) { exec("DELETE FROM consent"); return; }
    Query write(db, "INSERT OR REPLACE INTO consent VALUES(1,?,?,?,?)");
    write.bind(1, app.publisher);
    write.bind(2, app.id);
    write.bind(3, grant_binding(app));
    sqlite3_bind_int(write.q, 4, mask);
    write.row();
}

std::optional<string> Library::record(const Package &app, int slot, const string *value) {
    require(slot == 1 || slot == 2, "Unknown record.");
    auto installed = load();
    require(installed && installed->raw == app.raw, "This tab no longer matches the installed app.");
    Attachment store(db);
    store.connect(app, folder(app));
    if (value) {
        size_t n = value->size();
        require(n < (1 << 24) && utf8(*value), "Invalid record.");
        char *args[] = {const_cast<char *>(runtime), nullptr};
        auto limit = invoke(args, {4, char(slot), char(n), char(n >> 8), char(n >> 16)}, false);
        require(!limit.code && limit.data.size() == 3, "Storage quota exceeded or runtime unavailable.");
        Query write(db, slot == 1 ? "UPDATE vault.records SET save=?" : "UPDATE vault.records SET cache=?");
        write.bind(1, *value);
        write.row();
        return {};
    }
    Query read(db, "SELECT save,cache FROM vault.records");
    if (!read.row() || sqlite3_column_type(read.q, slot - 1) == SQLITE_NULL) return {};
    return read.blob(slot - 1);
}
}
