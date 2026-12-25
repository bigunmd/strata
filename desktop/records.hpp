// Included in packages.cpp. The main DB holds the installed archive, recovery
// copy and grants. Only the current app's two records travel to another disk.
namespace fs = std::filesystem;

struct Attachment {
    sqlite3 *db;
    bool target;
    explicit Attachment(sqlite3 *db, bool target = false) : db(db), target(target) {}
    ~Attachment() {
        sqlite3_exec(db, target ? "DETACH dest" : "DETACH vault", nullptr, nullptr, nullptr);
    }
    void attach(const string &folder) {
        string file = folder + "/records.sqlite";
        struct stat st{};
        require(!lstat(folder.c_str(), &st) && S_ISDIR(st.st_mode) && st.st_uid == getuid() && !(st.st_mode & 077) &&
                !lstat(file.c_str(), &st) && S_ISREG(st.st_mode) && st.st_uid == getuid() && st.st_nlink == 1 &&
                !(st.st_mode & 077), "Storage unavailable. Reconnect the drive and check folder permissions.");
        auto *uri = g_filename_to_uri(file.c_str(), nullptr, nullptr);
        require(uri, "Invalid storage location.");
        string path = string(uri) + "?mode=rw";
        g_free(uri);
        Query add(db, target ? "ATTACH ? AS dest" : "ATTACH ? AS vault");
        sqlite3_bind_text(add.q, 1, path.c_str(), -1, SQLITE_TRANSIENT);
        add.row();
        Query journal(db, target ? "PRAGMA dest.journal_mode=DELETE" : "PRAGMA vault.journal_mode=DELETE");
        require(journal.row() && journal.blob(0) == "delete", "Storage needs SQLite rollback journals.");
    }
    void connect(const Package &app, const string &folder) {
        attach(folder);
        Query bound(db, "SELECT publisher,id,token,length(save),length(cache) FROM vault.records");
        Query link(db, "SELECT token FROM main.location WHERE slot=1");
        require(link.row() && bound.row() && app.publisher == bound.blob(0) && app.id == bound.blob(1) &&
                link.blob(0) == bound.blob(2) && sqlite3_column_int64(bound.q, 3) <= 65536 &&
                sqlite3_column_int64(bound.q, 4) <= 262144 && !bound.row(), "This is not the active app store.");
    }
};

static string current_folder(sqlite3 *db) {
    Query location(db, "SELECT folder FROM main.location WHERE slot=1");
    return location.row() ? location.blob(0) : "";
}

bool Library::custom() {
    string path = current_folder(db);
    return !path.empty() && fs::path(path).parent_path() != fs::canonical(profile);
}

string Library::destination(const Package &app, const string &parent) {
    auto root = fs::canonical(parent.empty() ? profile : parent);
    require(fs::is_directory(root) && utf8(root.string()), "Choose an existing folder.");
    auto source = current_folder(db);
    require(source.empty() || (root != fs::path(source).parent_path() && root != source &&
            !root.string().starts_with(source + "/")), "Choose a different parent folder.");
    auto *uuid = g_uuid_string_random();
    auto path = root / ("strata-" + app.id + "-" + uuid);
    g_free(uuid);
    return path.string();
}

string Library::folder(const Package &app) {
    auto path = current_folder(db);
    if (!path.empty()) return path;
    path = destination(app, "");
    relocate(app, path);
    return path;
}

static bool remove_store(const string &directory, const struct stat &previous) {
    string file = directory + "/records.sqlite";
    struct stat check{};
    if (lstat(file.c_str(), &check) || check.st_dev != previous.st_dev || check.st_ino != previous.st_ino)
        return false;
    return !unlink(file.c_str()) && !rmdir(directory.c_str());
}

bool Library::relocate(const Package &app, const string &target) {
    auto active = load();
    require(active && active->raw == app.raw, "Installation changed.");
    string old = current_folder(db), file = target + "/records.sqlite";
    struct stat source{}, created{};
    require(fs::path(target).is_absolute() && !mkdir(target.c_str(), 0700),
            "Cannot create a new private folder. Choose a writable location.");
    int fd = open(file.c_str(), O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) { rmdir(target.c_str()); throw std::runtime_error("Cannot create app storage."); }
    bool ready = !fstat(fd, &created);
    close(fd);
    require(ready, "Cannot inspect storage.");
    try {
        Attachment from(db), to(db, true);
        if (!old.empty()) {
            from.connect(app, old);
            require(!lstat((old + "/records.sqlite").c_str(), &source), "Source unavailable.");
        }
        to.attach(target);
        exec("PRAGMA dest.synchronous=FULL; BEGIN IMMEDIATE;");
        try {
            exec("CREATE TABLE dest.records(publisher BLOB,id BLOB,token BLOB,save BLOB,cache BLOB)");
            {
                Query link(db, "INSERT OR REPLACE INTO main.location VALUES(1,?,randomblob(24))");
                link.bind(1, target);
                link.row();
            }
            {
                Query copy(db, old.empty()
                    ? "INSERT INTO dest.records SELECT ?,?,token,save,cache FROM main.location,main.app WHERE app.slot=1"
                    : "INSERT INTO dest.records SELECT ?,?,location.token,save,cache FROM main.location,vault.records");
                copy.bind(1, app.publisher);
                copy.bind(2, app.id);
                copy.row();
                require(sqlite3_changes(db) == 1, "Missing source data.");
                Query check(db, old.empty()
                    ? "SELECT save,cache FROM main.app WHERE slot=1 EXCEPT SELECT save,cache FROM dest.records"
                    : "SELECT save,cache FROM vault.records EXCEPT SELECT save,cache FROM dest.records");
                require(!check.row(), "Copy did not match.");
            }
            exec(old.empty() ? "UPDATE main.app SET save=NULL,cache=NULL WHERE slot=1" : "DELETE FROM vault.records");
            exec("COMMIT");
        } catch (...) {
            sqlite3_exec(db, "ROLLBACK", nullptr, nullptr, nullptr);
            throw;
        }
    } catch (...) {
        remove_store(target, created);
        throw;
    }
    return old.empty() || remove_store(old, source);
}

void Library::clear_cache(const Package &app) {
    auto current = load();
    require(current && current->raw == app.raw, "Installation changed.");
    Attachment store(db);
    store.connect(app, folder(app));
    exec("UPDATE vault.records SET cache=NULL");
}

void Library::export_save(const Package &app, const string &path) {
    auto save = record(app, 1);
    require(save && !save->empty(), "Save in the app first.");
    string temp = path + ".XXXXXX";
    int fd = g_mkstemp_full(temp.data(), O_RDWR | O_CLOEXEC, 0600);
    require(fd >= 0, "Choose a writable folder.");
    bool ok = write(fd, save->data(), save->size()) == ssize_t(save->size()) && !fsync(fd);
    ok = !close(fd) && ok;
    if (!ok || renameat2(AT_FDCWD, temp.c_str(), AT_FDCWD, path.c_str(), RENAME_NOREPLACE)) {
        unlink(temp.c_str());
        throw std::runtime_error("Could not export. Use a new file name on a writable drive.");
    }
}

// The signed [save] table controls all field names, choices and ranges.
void validate_save(const Package &app, const string &data) {
    require(!app.schema.empty() && data.size() <= 65536 && utf8(data), "Expected a supported UTF-8 save within 64 KiB.");
    Json::CharReaderBuilder settings;
    Json::CharReaderBuilder::strictMode(&settings.settings_);
    settings["stackLimit"] = 8;
    settings["rejectDupKeys"] = settings["failIfExtra"] = true;
    std::unique_ptr<Json::CharReader> reader(settings.newCharReader());
    Json::Value values;
    string error;
    auto schema = toml::parse(app.schema);
    require(reader->parse(data.data(), data.data()+data.size(), &values, &error) && values.isObject() &&
            !schema.empty() && schema.size() <= 64 && values.size() == schema.size(), "Choose a JSON save matching this app.");
    for (const auto &[key, rule] : schema) {
        const auto &value = values[string(key.str())];
        require(value.isIntegral() && value.isInt64() && value.type() != Json::realValue, "Expected an integer field.");
        auto n = value.asInt64();
        bool accepted = false;
        if (auto options = rule.as_array()) {
            for (auto &option : *options) {
                require(option.is_integer(), "Invalid save schema.");
                if (option.value_exact<int64_t>() == n) accepted = true;
            }
        } else if (auto range = rule.as_table(); range && range->size() == 3) {
            auto lo = (*range)["min"].value_exact<int64_t>(), hi = (*range)["max"].value_exact<int64_t>();
            auto step = (*range)["step"].value_exact<int64_t>();
            accepted = lo && hi && step && *step > 0 && n >= *lo && n <= *hi &&
                       (uint64_t(n) - uint64_t(*lo)) % uint64_t(*step) == 0;
        }
        require(accepted, "Save values do not match the installed app.");
    }
}

void Library::import_save(const Package &app, const string &value) {
    validate_save(app, value);
    record(app, 1, &value);
}
