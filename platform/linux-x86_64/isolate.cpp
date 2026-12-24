// Trusted Linux adapter shared by both desktop hosts. No shell or app-supplied options.
#include <fcntl.h>
#include <openssl/evp.h>
#include <sched.h>
#include <seccomp.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <unistd.h>

#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using std::string;
using Args = std::vector<string>;
constexpr long memory = 512L * 1024 * 1024;
constexpr auto gpu_digest = "241c9a32cfa31fe57c376e502324d99b7e352902ca534916455d73dce1032d09";

static void check(bool valid, const string &reason) {
    if (!valid) throw std::runtime_error(reason);
}

[[noreturn]] static void execute(Args args, Args env = {}) {
    std::vector<char *> argv, envp;
    for (auto &arg : args) argv.push_back(arg.data());
    for (auto &item : env) envp.push_back(item.data());
    argv.push_back(nullptr);
    envp.push_back(nullptr);
    execve(argv[0], argv.data(), envp.data());
    throw std::runtime_error("Cannot start " + args[0]);
}

static void check_scope(const string &unit) {
    string entry;
    std::getline(std::ifstream("/proc/self/cgroup"), entry);
    check(entry.starts_with("0::/") && entry.ends_with("/" + unit), "Expected a cgroup v2 scope");
    auto root = fs::path("/sys/fs/cgroup") / entry.substr(4);
    for (auto [name, expected] : std::vector<std::pair<string, long>>{
        {"memory.max", memory}, {"memory.swap.max", 0}, {"pids.max", 32}}) {
        long value;
        std::ifstream input(root / name);
        check((input >> value) && value == expected, "Missing " + name + " enforcement");
    }
    long quota, period;
    std::ifstream input(root / "cpu.max");
    check((input >> quota >> period) && quota > 0 && period > 0 && quota <= period * 8, "Missing CPU quota");
}

static int filter_fd(bool gpu) {
    const string common = R"(
read write readv writev close fstat newfstatat stat statx lstat access faccessat faccessat2
openat open pread64 lseek readlink readlinkat getcwd getdents64
brk mmap munmap mprotect mremap madvise arch_prctl set_tid_address set_robust_list rseq
execve exit exit_group wait4 waitid futex sched_getaffinity sched_yield getcpu
clock_gettime clock_getres clock_nanosleep nanosleep gettimeofday time times getrusage
prlimit64 getrlimit getrandom uname getpid gettid getppid getuid geteuid getgid getegid
rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack restart_syscall
)";
    const string driver = R"(
ioctl fcntl poll ppoll select pselect6 eventfd2 epoll_create1 epoll_ctl epoll_wait
pipe2 dup dup2 dup3 sysinfo getpriority sched_getparam sched_getscheduler
)";
    auto ctx = seccomp_init(SCMP_ACT_ERRNO(EPERM));
    check(ctx, "Cannot initialize seccomp");
    std::istringstream names(common + (gpu ? driver : ""));
    for (string name; names >> name;) {
        int n = seccomp_syscall_resolve_name(name.c_str());
        check(n >= 0 && seccomp_rule_add(ctx, SCMP_ACT_ALLOW, n, 0) == 0, "Missing filter for " + name);
    }
    // glibc retries with clone on ENOSYS. Permit only the pthread flag set.
    check(seccomp_rule_add(ctx, SCMP_ACT_ERRNO(ENOSYS), SCMP_SYS(clone3), 0) == 0 &&
          seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(clone), 1,
                           SCMP_A0(SCMP_CMP_EQ, 0x3d0f00, 0)) == 0, "Thread filter failed");
    int fd = memfd_create("strata-filter", 0);
    check(fd >= 0 && seccomp_export_bpf(ctx, fd) == 0 && lseek(fd, 0, SEEK_SET) == 0, "Filter export failed");
    seccomp_release(ctx);
    return fd;
}

static void review_gpu(int program) {
    std::vector<unsigned char> data;
    unsigned char block[16384], digest[EVP_MAX_MD_SIZE];
    for (;;) {
        ssize_t count = read(program, block, sizeof block);
        check(count >= 0 && data.size() + count <= 32 * 1024 * 1024, "Invalid GPU executable");
        if (!count) break;
        data.insert(data.end(), block, block + count);
    }
    check(EVP_Digest(data.data(), data.size(), digest, nullptr, EVP_sha256(), nullptr) == 1 &&
          lseek(program, 0, SEEK_SET) == 0, "GPU review failed");
    char hex[65];
    for (int i = 0; i < 32; ++i) snprintf(hex + 2 * i, 3, "%02x", digest[i]);
    check(string(hex) == gpu_digest, "GPU module not reviewed. Use Web or CPU.");
}

static void mounts(Args &args, bool gpu) {
    const string lib = "/lib/x86_64-linux-gnu/";
    const string loader = "/lib64/ld-linux-x86-64.so.2";
    args.insert(args.end(), {"--ro-bind", loader, loader});
    Args libs{"libc.so.6", "libm.so.6", "libstdc++.so.6", "libgcc_s.so.1"};
    if (gpu) {
        libs.insert(libs.end(), {"libpthread.so.0", "librt.so.1", "libdl.so.2"});
        Args drivers;
        for (auto &item : fs::directory_iterator("/usr/lib/wsl/drivers"))
            if (item.path().filename().string().starts_with("nv") && fs::exists(item.path() / "libcuda.so.1.1"))
                drivers.push_back(item.path().string() + "/");
        check(drivers.size() == 1 && fs::is_character_file("/dev/dxg"), "WSL CUDA unavailable. Use Web or CPU.");
        auto dir = drivers.front();
        args.insert(args.end(), {"--proc", "/proc", "--remount-ro", "/proc", "--dev-bind", "/dev/dxg", "/dev/dxg",
             "--ro-bind", dir + "libcuda.so.1.1", lib + "libcuda.so.1",
             "--ro-bind", "/usr/lib/wsl/lib/libdxcore.so", lib + "libdxcore.so",
             "--setenv", "CUDA_CACHE_DISABLE", "1"});
        for (auto name : {"nvcubins.bin", "libnvdxgdmal.so.1", "libnvidia-ptxjitcompiler.so.1"})
            args.insert(args.end(), {"--ro-bind", dir + name, dir + name});
    } else libs.push_back("libgomp.so.1");
    for (const auto &name : libs) args.insert(args.end(), {"--ro-bind", lib + name, lib + name});
}

static void limit(int resource, rlim_t maximum) {
    rlimit value{maximum, maximum};
    check(setrlimit(resource, &value) == 0, "Cannot apply process limits");
}

static void enter(const string &unit, const string &profile, const char *path) {
    check_scope(unit);
    bool gpu = profile == "gpu";
    check(gpu || profile == "cpu" || profile == "bundled", "Unknown isolation profile");
    int program = open(path, O_RDONLY | O_NOFOLLOW);
    check(program >= 0, "Cannot open native module");
    if (gpu) review_gpu(program);
    int fd = filter_fd(gpu);
    Args args{"/usr/bin/bwrap", "--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc",
              "--unshare-uts", "--unshare-cgroup", "--disable-userns", "--die-with-parent",
              "--cap-drop", "ALL", "--clearenv", "--hostname", "strata", "--chdir", "/",
              "--ro-bind-fd", std::to_string(program), "/app"};
    if (profile != "bundled") mounts(args, gpu);
    args.insert(args.end(), {"--remount-ro", "/", "--seccomp", std::to_string(fd), "--", "/app"});
    cpu_set_t cpus;
    check(sched_getaffinity(0, sizeof cpus, &cpus) == 0, "Cannot read affinity");
    int count = 0;
    for (int i = 0; i < CPU_SETSIZE; ++i)
        if (CPU_ISSET(i, &cpus) && ++count > 8) CPU_CLR(i, &cpus);
    check(sched_setaffinity(0, sizeof cpus, &cpus) == 0, "Cannot limit CPUs");
    limit(RLIMIT_CPU, 60);
    limit(RLIMIT_CORE, 0);
    limit(RLIMIT_FSIZE, 0);
    limit(RLIMIT_NOFILE, 128);
    if (!gpu) limit(RLIMIT_AS, memory);
    execute(args);
}

int main(int argc, char **argv) try {
    if (argc == 5 && string(argv[1]) == "--enter") {
        enter(argv[2], argv[3], argv[4]);
    }
    check(argc == 4 && string(argv[1]).starts_with("--unit=strata-"), "Invalid isolation request");
    string unit = string(argv[1]).substr(7);
    check(unit.ends_with(".scope") && unit.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-.") == string::npos,
          "Invalid scope name");
    execute({"/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
             argv[1], "-p", "CPUQuota=800%", "-p", "TasksMax=32", "-p", "MemoryMax=512M",
             "-p", "MemorySwapMax=0", "-p", "RuntimeMaxSec=125",
             fs::read_symlink("/proc/self/exe").string(), "--enter", unit, argv[2], argv[3]},
            {"XDG_RUNTIME_DIR=/run/user/" + std::to_string(getuid()), "PATH=/usr/bin:/bin"});
} catch (const std::exception &error) {
    std::cerr << "Linux sandbox unavailable: " << error.what() << '\n';
    return 1;
}
