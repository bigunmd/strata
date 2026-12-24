// Only the checked-in, protocol 1 example is available in this experiment.
#pragma once
#include <gio/gio.h>
#include <string>

namespace desktop {
using std::string;
constexpr auto runtime = "build/linux-x86_64/strata-runtime";
constexpr auto isolate = "build/linux-x86_64/strata-isolate";
constexpr auto module = "build/linux-x86_64/pore-volume";

struct Result {
    int code;
    string data;
};

// Called by a worker, never the main context. Both trusted programs have tiny
// fixed responses. timeout owns the command group and bounds a closing window.
inline Result invoke(const char **argv, const string &input) {
    auto pipes = GSubprocessFlags(G_SUBPROCESS_FLAGS_STDIN_PIPE | G_SUBPROCESS_FLAGS_STDOUT_PIPE);
    GSubprocess *child = g_subprocess_newv(argv, pipes, nullptr);
    if (!child) return {-1, {}};
    GBytes *in = g_bytes_new(input.data(), input.size()), *out = nullptr;
    Result result{-1, {}};
    if (g_subprocess_communicate(child, in, nullptr, &out, nullptr, nullptr) &&
        g_subprocess_get_if_exited(child) && g_bytes_get_size(out) <= 64) {
        result.code = g_subprocess_get_exit_status(child);
        if (g_bytes_get_size(out))
            result.data.assign(static_cast<const char *>(g_bytes_get_data(out, nullptr)), g_bytes_get_size(out));
    }
    if (out) g_bytes_unref(out);
    g_bytes_unref(in);
    g_object_unref(child);
    return result;
}

inline Result calculate(const string &input) {
    // Frame 3, protocol 1, Linux x86-64, CPU once, one fixed bundled row.
    const char header[] = {3, 1, 1, 1, 1, 1, 0, 0, 1, 1, char(g_file_test(module, G_FILE_TEST_IS_EXECUTABLE))};
    string frame(header, sizeof header);
    frame.push_back(char(input.size() & 255));
    frame.push_back(char(input.size() >> 8));
    const char *check[] = {"/usr/bin/timeout", "-k", "1", "5", runtime, nullptr};
    auto choice = invoke(check, frame + input);
    if (choice.code || choice.data != string("\x03\x01", 2)) return {-1, {}};

    gchar *uuid = g_uuid_string_random();
    string unit = "--unit=strata-" + string(uuid) + ".scope";
    g_free(uuid);
    const char *run[] = {"/usr/bin/timeout", "-k", "1", "5", isolate, unit.c_str(), "bundled", module, nullptr};
    auto result = invoke(run, input);
    if (result.code == 2 || result.code == 3) return {result.code, {}};
    if (result.code || result.data.size() < 2 || result.data.back() != '\n') return {-1, {}};
    result.data.pop_back();
    if (result.data.find_first_not_of("0123456789") != string::npos) return {-1, {}};
    return result;
}
}
