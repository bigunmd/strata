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
void newer(const Package &before, const Package &after);

class Library {
    sqlite3 *db = nullptr;
    string key;
    void exec(const char *sql);
public:
    Library(const string &root, string public_key);
    ~Library();
    Library(const Library &) = delete;
    Library &operator=(const Library &) = delete;
    std::optional<Package> load(int slot = 1);
    Package inspect(const string &path);
    void replace(const Package &candidate, bool restore = false);
    unsigned char access(const Package &app);
    void remember(const Package &app, unsigned char mask);
    std::optional<string> record(const Package &app, int slot, const string *value = nullptr);
};
}
