// Linux process ownership for trusted local apps. No shell or user paths.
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
#include <poll.h>
#include <functional>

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

// Keep each child unreaped until its group can safely be cancelled.
using Progress = std::function<void(string)>;
inline Result invoke(char **argv, const string &input, const std::atomic_bool &cancel,
                     const Progress &progress = {}) {
    Pipe in, out, err;
    if (cancel || input.size() > 6144 || in.fd[0] < 0 || out.fd[0] < 0 || err.fd[0] < 0 ||
        fcntl(out.fd[0], F_SETFL, O_NONBLOCK) < 0 || fcntl(err.fd[0], F_SETFL, O_NONBLOCK) < 0) return {};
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
                posix_spawn_file_actions_adddup2(&actions, err.fd[1], STDERR_FILENO) ||
                posix_spawn_file_actions_addclosefrom_np(&actions, 3) ||
                posix_spawn(&pid, argv[0], &actions, &attr, argv, environ);
    posix_spawn_file_actions_destroy(&actions);
    posix_spawnattr_destroy(&attr);
    if (error) return {};
    out.release(1);
    err.release(1);
    // Keep the read end through this single small write, even on early child failure.
    bool sent = write(in.fd[1], input.data(), input.size()) == ssize_t(input.size());
    in.release(0);
    in.release(1);
    auto deadline = g_get_monotonic_time() + (progress ? 120 : 5) * G_TIME_SPAN_SECOND;
    size_t max_out = progress ? 4 * 1024 * 1024 : 64;
    string output, pending;
    size_t diagnostics = 0, events = 0;
    siginfo_t info{};
    pollfd pipes[] = {{out.fd[0], POLLIN, 0}, {err.fd[0], POLLIN, 0}};
    auto drain = [&](int index) {
        char bytes[32768];
        auto &stream = pipes[index];
        if (stream.fd < 0) return true;
        for (;;) {
            ssize_t n = read(stream.fd, bytes, sizeof bytes);
            if (n == 0) { stream.fd = -1; return true; }
            if (n < 0) return errno == EAGAIN || errno == EINTR;
            if (index == 0) {
                if (output.size() + n > max_out) return false;
                output.append(bytes, n);
            } else {
                diagnostics += n;
                if (diagnostics > 1024 * 1024) return false;
                if (!progress) continue;
                pending.append(bytes, n);
                for (auto pos = pending.find('\n'); pos != string::npos; pos = pending.find('\n')) {
                    if (!pending.empty() && pending.front() == '{') {
                        if (++events > 128) return false;
                        progress(pending.substr(0, pos));
                    }
                    pending.erase(0, pos + 1);
                }
            }
        }
    };
    bool complete = false;
    while (sent && !cancel && g_get_monotonic_time() < deadline) {
        if (waitid(P_PID, pid, &info, WEXITED | WNOHANG | WNOWAIT) < 0 && errno != EINTR) break;
        if (!drain(0) || !drain(1)) break;
        if (info.si_pid == pid) { complete = true; break; }
        if (poll(pipes, 2, 4) < 0 && errno != EINTR) break;
    }
    kill(-pid, SIGKILL);
    int status = 0;
    pid_t reaped;
    do { reaped = waitpid(pid, &status, 0); } while (reaped < 0 && errno == EINTR);
    if (cancel || !complete || reaped != pid || !WIFEXITED(status)) return {};
    return {WEXITSTATUS(status), std::move(output)};
}

struct Temporary {
    gchar *path = nullptr;
    ~Temporary() { if (path) { unlink(path); g_free(path); } }
    bool write_module(const string &program) {
        int fd = g_file_open_tmp("strata-job-XXXXXX", &path, nullptr);
        if (fd < 0) return false;
        bool ok = write(fd, program.data(), program.size()) == ssize_t(program.size()) && !fchmod(fd, 0700);
        return !close(fd) && ok;
    }
};

inline Result calculate(const string &input, const std::atomic_bool &cancel, const Package *app,
                        const string &mode, unsigned char grant, const Progress &progress) {
    auto name = [](const string &s) { return char(s.size()) + s; };
    string frame{3, char(app ? 2 : 1), 1, 1, char(grant), char(app ? app->modes.size() : 1)};
    frame += name(mode);
    if (app) {
        int count=0;
        for (const auto &[key, row] : app->modes) {
            for (int bit:{1,2,4,8}) if (row.targets & bit) {
                frame+=name(key)+string{char(bit),char(row.capability),char(bit!=1 || !row.executable.empty())};
                ++count;
            }
        }
        frame[5]=char(count);
    } else frame += string{0, 1, 1, char(g_file_test(module, G_FILE_TEST_IS_EXECUTABLE))};
    frame.push_back(char(input.size() & 255));
    frame.push_back(char(input.size() >> 8));
    char *check[] = {const_cast<char *>(runtime), nullptr};
    auto choice = invoke(check, frame + input, cancel);
    if (choice.code || choice.data.size() != 2 || choice.data[0] != 3) return {};
    size_t index = static_cast<unsigned char>(choice.data[1]);
    if (!index || index > static_cast<unsigned char>(frame[5])) return {};
    const Module *selected = nullptr;
    if (app) {
        size_t expected=1;
        for (const auto &[key,row]:app->modes) {
            if (key==mode) {
                if (expected!=index || !(row.targets&1) || row.executable.empty()) return {};
                selected=&row;
                break;
            }
            for (int bit:{1,2,4,8}) if (row.targets&bit) ++expected;
        }
        if (!selected) return {};
    }
    gchar *uuid = g_uuid_string_random();
    string unit = "--unit=strata-" + string(uuid) + ".scope";
    g_free(uuid);
    Temporary tmp;
    if (selected && !tmp.write_module(selected->executable)) return {};
    string profile = selected ? (selected->capability == 2 ? "gpu" : "cpu") : "bundled";
    char *run[] = {const_cast<char *>(isolate), unit.data(), profile.data(),
                   app ? tmp.path : const_cast<char *>(module), nullptr};
    auto result = invoke(run, input, cancel, app ? progress : Progress{});
    if (app) return result;
    if (result.code == 2 || result.code == 3) return {result.code, {}};
    if (result.code || result.data.size() < 2 || result.data.back() != '\n') return {};
    result.data.pop_back();
    if (result.data.find_first_not_of("0123456789") != string::npos) return {};
    return result;
}
}
