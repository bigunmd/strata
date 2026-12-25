// Linux process ownership for the trusted bundled example. No shell or user paths.
#pragma once
#include <gio/gio.h>
#include "packages.hpp"
#include <sys/stat.h>
#include <fcntl.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
#include <atomic>
#include <string>

namespace desktop {
using std::string;
constexpr auto runtime = "build/linux-x86_64/strata-runtime";
constexpr auto isolate = "build/linux-x86_64/strata-isolate";
constexpr auto module = "build/linux-x86_64/pore-volume";

struct Result {
    int code = -1;
    string data;
};

struct Pipe {
    int fd[2]{-1, -1};
    Pipe() { if (pipe2(fd, O_CLOEXEC)) fd[0] = fd[1] = -1; }
    ~Pipe() { for (int n : fd) if (n >= 0) close(n); }
    void release(int i) { close(fd[i]); fd[i] = -1; }
};

// Only this worker kills and reaps its unreaped child. Both trusted programs
// respond in <=64 bytes and their entire input fits in a fresh pipe.
inline Result invoke(char **argv, const string &input, const std::atomic_bool &cancel) {
    Pipe in, out;
    if (cancel || input.size() > 2048 || in.fd[0] < 0 || out.fd[0] < 0) return {};
    posix_spawnattr_t attr;
    posix_spawn_file_actions_t actions;
    if (posix_spawnattr_init(&attr)) return {};
    if (posix_spawn_file_actions_init(&actions)) {
        posix_spawnattr_destroy(&attr);
        return {};
    }
    pid_t pid = -1;
    int error = posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETPGROUP) ||
                posix_spawnattr_setpgroup(&attr, 0) ||
                posix_spawn_file_actions_adddup2(&actions, in.fd[0], STDIN_FILENO) ||
                posix_spawn_file_actions_adddup2(&actions, out.fd[1], STDOUT_FILENO) ||
                posix_spawn_file_actions_addclosefrom_np(&actions, 3) ||
                posix_spawn(&pid, argv[0], &actions, &attr, argv, environ);
    posix_spawn_file_actions_destroy(&actions);
    posix_spawnattr_destroy(&attr);
    if (error) return {};
    out.release(1);
    // Keep the read end through this single small write, even on early child failure.
    bool sent = write(in.fd[1], input.data(), input.size()) == ssize_t(input.size());
    in.release(0);
    in.release(1);
    auto deadline = g_get_monotonic_time() + 5 * G_TIME_SPAN_SECOND;
    siginfo_t info{};
    while (sent && !cancel && g_get_monotonic_time() < deadline) {
        if (waitid(P_PID, pid, &info, WEXITED | WNOHANG | WNOWAIT) < 0 && errno != EINTR) break;
        if (info.si_pid == pid) break;
        g_usleep(4000);
    }
    kill(-pid, SIGKILL);
    int status = 0;
    pid_t reaped;
    do { reaped = waitpid(pid, &status, 0); } while (reaped < 0 && errno == EINTR);
    if (cancel || reaped != pid || info.si_pid != pid || !WIFEXITED(status)) return {};
    if (fcntl(out.fd[0], F_SETFL, O_NONBLOCK) < 0) return {};
    char bytes[65];
    ssize_t n = read(out.fd[0], bytes, sizeof bytes);
    if (n < 0 || n > 64) return {};
    return {WEXITSTATUS(status), string(bytes, n)};
}

struct Temporary {
    gchar *path = nullptr;
    ~Temporary() { if (path) { unlink(path); g_free(path); } }
    bool write_module(const string &program) {
        int fd = g_file_open_tmp("strata-cpu-XXXXXX", &path, nullptr);
        if (fd < 0) return false;
        bool ok = write(fd, program.data(), program.size()) == ssize_t(program.size()) && !fchmod(fd, 0700);
        return !close(fd) && ok;
    }
};

inline Result calculate(const string &input, const std::atomic_bool &cancel, const Package *app) {
    // One verified Linux CPU row. The controller has granted this exact invocation.
    string mode = app ? app->mode : "";
    string name = char(mode.size()) + mode;
    string frame{3, char(app ? 2 : 1), 1, 1, 1, 1};
    frame += name + name + string{1, 1, char(app ? !app->executable.empty() : g_file_test(module, G_FILE_TEST_IS_EXECUTABLE))};
    frame.push_back(char(input.size() & 255));
    frame.push_back(char(input.size() >> 8));
    char *check[] = {const_cast<char *>(runtime), nullptr};
    auto choice = invoke(check, frame + input, cancel);
    if (choice.code || choice.data != string("\x03\x01", 2)) return {};

    gchar *uuid = g_uuid_string_random();
    string unit = "--unit=strata-" + string(uuid) + ".scope";
    g_free(uuid);
    Temporary tmp;
    if (app && !tmp.write_module(app->executable)) return {};
    string profile = app ? "cpu" : "bundled";
    char *run[] = {const_cast<char *>(isolate), unit.data(), profile.data(),
                   app ? tmp.path : const_cast<char *>(module), nullptr};
    auto result = invoke(run, input, cancel);
    if (app) return result;
    if (result.code == 2 || result.code == 3) return {result.code, {}};
    if (result.code || result.data.size() < 2 || result.data.back() != '\n') return {};
    result.data.pop_back();
    if (result.data.find_first_not_of("0123456789") != string::npos) return {};
    return result;
}
}
