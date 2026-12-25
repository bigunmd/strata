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
    unsigned char targets = 1;
};
struct Package {
    string raw, publisher, id, title, version, html, schema, channel, signer, trust;
    std::map<string, Module> modes;
    unsigned generation = 0;
    bool actions = true, sdk = false;
    unsigned capabilities = 0;
    std::array<unsigned, 3> numbers{};
    string caption() const { return title + " " + version; }
};
struct Download { string raw, transport; };
Download download(const string &url, bool strict);
bool valid_url(const string &url);
string transition_key(const string &key, const string &raw);
string digest(const string &value);
string read_file(const string &path, size_t limit = 32 << 20);
Package check_source(std::map<string,string> files);
std::map<string,string> inventory(const Package &app);
Package verify(const string &raw, const string &key);
void validate_save(const Package &app, const string &data);
void newer(const Package &before, const Package &after);

class Library {
    sqlite3 *db = nullptr;
    string key, profile, exact;
    void exec(const char *sql);
public:
    Library(const string &root, string public_key);
    ~Library();
    Library(const Library &) = delete;
    Library &operator=(const Library &) = delete;
    std::optional<Package> load(int slot = 1);
    Package proposal(const string &raw);
    void seed(const Package &app, bool local, const std::optional<string> &save, const std::optional<string> &cache,
              const std::optional<Package> &previous, const std::optional<string> &backup);
    void rotate(const Package &candidate);
    bool reset_needed(const Package &candidate);
    Package inspect(const string &path);
    string retained_id();
    void check_reinstall(const Package &app);
    void remove(const Package &app, bool erase);
    void replace(const Package &candidate, bool restore = false, bool reset = false, bool local = false);
    bool local_only() const { return !exact.empty(); }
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
