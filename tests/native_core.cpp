// Native integration tests use a fresh profile and signers supplied by run.sh.
#include "../desktop/runner.hpp"
#include <cassert>
#include <fstream>
#include <iostream>
#include <filesystem>
using namespace desktop;
namespace fs = std::filesystem;
static unsigned checks;
static void refuses(auto fn) {
    try {
        fn();
    } catch (const std::exception &) {
        ++checks;
        return;
    }
    throw std::runtime_error("Expected rejection.");
}
static string row(string mode, int platform, int grant, int available = 1) {
    return char(mode.size()) + mode + string{char(platform), char(grant), char(available)};
}
static string frame(string mode, string rows, int count, int grants = 1, int size = 1, int target = 1,
                    int adapters = 1, int proto = 2) {
    return string{3, char(proto), char(target), char(adapters), char(grants), char(count), char(mode.size())} +
           mode + rows + string{char(size), char(size >> 8)} + string(size, 'x');
}
static void expect(const string &data, int status, int index = 0) {
    char *args[] = {const_cast<char *>(runtime), nullptr};
    auto result = invoke(args, data, false);
    assert(result.code == status && result.data == (index ? string{3, char(index)} : ""));
    ++checks;
}
static void selection() {
    auto cpu = row("cpu", 1, 1);
    string rows = row("cpu", 2, 1) + row("cpu-2", 1, 1) + cpu + row("cpu", 8, 1) + row("cpu", 4, 1);
    for (auto [target, index] : std::map<int, int>{{1, 3}, {2, 1}, {4, 5}, {8, 4}})
        expect(frame("cpu", rows, 5, 1, 1, target, 15), 0, index);
    expect(frame("cpu-2", rows, 5), 0, 2);
    expect(frame("cp", rows, 5), 68);
    expect(frame("cpu", row("cpu", 2, 1), 1), 69);
    expect(frame("cpu", rows, 5, 1, 1, 4), 70);
    expect(frame("cpu", row("cpu", 1, 1, 0), 1), 71);
    expect(frame("cpu", rows, 5, 1, 1, 3), 72);
    expect(frame("cpu", rows + cpu, 6), 73);
    for (int protocol : {1, 2})
        for (int device : {1, 2}) {
            if (protocol == 1 && device == 2) continue;
            string mode = protocol == 1 ? "" : "run";
            auto item = row(mode, 1, device);
            for (int grant = 0; grant < 4; ++grant) {
                bool yes = grant & device;
                expect(frame(mode, item, 1, grant, 1, 1, 1, protocol),
                       yes           ? 0
                       : device == 1 ? 65
                                     : 67,
                       yes ? 1 : 0);
            }
            for (int size : {0, 1, 1024, 1025}) {
                bool ok = size > 0 && size <= 1024;
                expect(frame(mode, item, 1, device, size, 1, 1, protocol), ok ? 0 : size ? 66 : 64, ok ? 1 : 0);
            }
        }
    string valid = frame("cpu", cpu, 1);
    for (size_t n = 0; n < valid.size(); ++n)
        expect(valid.substr(0, n), 64);
    for (auto data :
         {valid + "x", frame("cpu", cpu, 1, 4), frame("cpu", "", 0), frame("cpu", cpu, 1, 1, 1, 1, 16),
          frame("cpu", cpu, 1, 1, 1, 1, 1, 3), frame("cpu", cpu, 1, 1, 1, 1, 1, 1), frame("../echo", cpu, 1),
          frame(string(64, 'x'), cpu, 1), frame("cpu", row("", 1, 1), 1), frame("cpu", row("cpu", 3, 1), 1),
          frame("cpu", row("cpu", 1, 1, 2), 1), frame("cpu", row("cpu", 1, 3), 1),
          frame("cpu", cpu + row("bad!", 1, 1), 2)})
        expect(data, 64);
    rows.clear();
    for (int i = 0; i < 64; i++)
        rows += row("m" + std::to_string(i), 1, 1);
    expect(frame("m63", rows, 64), 0, 64);
    expect(frame("m63", rows + cpu, 65), 64);
}
static void isolation(fs::path work) {
    auto path = work / "marker";
    std::ofstream(path) << "temporary fixture";
    Package probe;
    probe.modes["probe"] = {read_file("build/linux-x86_64/probe"), 1};
    auto run = [&](string data) { return calculate(data, false, &probe, "probe", 1, [](string) {}); };
    assert(run(path.string()).data.find("isolated") != string::npos);
    assert(read_file(path) == "temporary fixture");
    for (string input : {"stdout", "stderr", "events"})
        assert(run(input).code < 0);
    probe.modes["probe"].capability = 2;
    assert(calculate("x", false, &probe, "probe", 2, [](string) {}).code != 0);
    assert(calculate("x", false, &probe, "probe", 1, [](string) {}).code < 0);
    std::atomic_bool cancel = false;
    probe.modes["probe"].capability = 1;
    assert(calculate("sleep", cancel, &probe, "probe", 1, [&](string) { cancel = true; }).code < 0 && cancel);
}
int main(int argc, char **argv) {
    assert(argc == 2);
    fs::path tmp = argv[1];
    selection();
    isolation(tmp);
    for (auto url : {"https://a.b/../x.strata", "file:///x.strata", "https://localhost/x.strata",
                     "https://127.0.0.1/a.strata", "https://test.org:443/x.strata", "https://a.b/x?u=.strata",
                     "https://user@a.b/x.strata", "https://a.b/x%20y.strata", "https://a.b//x.strata"})
        assert(!valid_url(url));
    auto key = read_file(tmp / "one/publisher/trust/local.pub");
    auto old = verify(read_file(tmp / "app/dist/square-lab-0.1.0.strata"), key);
    auto next = read_file(tmp / "next.strata");
    auto newer_key = read_file(tmp / "two/publisher/trust/local.pub");
    auto store = (tmp / "db").string();
    {
        Library db(store, key);
        db.replace(old);
        string save = "23";
        db.record(old, 1, &save);
        db.remember(old, 1);
        auto transition = db.proposal(next);
        assert(db.access(old) == 1 && transition.generation == 2 && transition.publisher == old.publisher);
        refuses([&] { db.proposal(read_file(tmp / "app/dist/square-lab-0.2.0.strata")); });
        refuses([&] { db.replace(transition); });
        db.rotate(transition);
        assert(db.record(transition, 1) == save && !db.access(transition) && !db.load(2));
        refuses([&] { db.proposal(old.raw); });
        refuses([&] { db.rotate(transition); });
        auto update = db.proposal(read_file(tmp / "app/dist/square-lab-0.2.0.strata"));
        assert(db.reset_needed(update));
        refuses([&] { db.replace(update); });
        assert(db.record(transition, 1) == save);
        db.replace(update, false, true);
        assert(!db.record(update, 1));
        db.import_save(update, R"({"value":42})");
        db.replace(*db.load(2), true);
        assert(db.record(transition, 1) == save);
        db.replace(*db.load(2), true);
        assert(db.record(update, 1) == R"({"value":42})");
        db.remove(update, true);
    }
    {
        Library db(store, key);
        refuses([&] { db.replace(old); });
        refuses([&] { db.proposal(old.raw); });
        db.replace(verify(next, newer_key));
        assert(!db.access(*db.load()));
    }
    {
        Library db(tmp / "approved", "");
        db.replace(old, false, false, true);
    }
    {
        Library db(tmp / "approved", "");
        assert(db.local_only() && db.load()->raw == old.raw);
        refuses([&] { db.proposal(next); });
    }
    {
        Library db(tmp / "converted/app-1-square-lab", key);
        auto live = *db.load();
        assert(!db.access(live) && live.generation == 2 && db.record(live, 1) == "42" &&
               db.record(live, 2) == "cache");
        refuses([&] { db.proposal(old.raw); });
    }
    std::cout << "OK: " << checks
              << " frame and denial checks, sandbox, migration, rotation and save recovery\n";
}
