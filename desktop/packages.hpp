#pragma once
#include <array>
#include <map>
#include <optional>
#include <string>
#include <sqlite3.h>

namespace desktop {
using std::string;
struct Module {
    string executable;
    unsigned char capability;
};
struct Package {
    string raw, publisher, id, title, version, html, schema;
    std::map<string, Module> modes;
    unsigned generation = 0;
    unsigned capabilities = 0;
    std::array<unsigned, 3> numbers{};
    string caption() const { return title + " " + version; }
};
string read_file(const string &path, size_t limit = 32 << 20);
Package verify(const string &raw, const string &key);
void validate_save(const Package &app, const string &data);
void newer(const Package &before, const Package &after);

class Library {
    sqlite3 *db = nullptr;
    string key, profile;
    void exec(const char *sql);
public:
    Library(const string &root, string public_key);
    ~Library();
    Library(const Library &) = delete;
    Library &operator=(const Library &) = delete;
    std::optional<Package> load(int slot = 1);
    Package inspect(const string &path);
    string retained_id();
    void check_reinstall(const Package &app);
    void remove(const Package &app, bool erase);
    void replace(const Package &candidate, bool restore = false);
    string folder(const Package &app);
    bool custom();
    string destination(const Package &app, const string &parent);
    bool relocate(const Package &app, const string &target);
    void clear_cache(const Package &app);
    void export_save(const Package &app, const string &path);
    void import_save(const Package &app, const string &value);
    unsigned char access(const Package &app);
    void remember(const Package &app, unsigned char mask);
    std::optional<string> record(const Package &app, int slot, const string *value = nullptr);
};
}
