"""Linux x86-64 native sandbox v1. Run this trusted bootstrap inside a fresh user scope."""
import ctypes as c
import errno
import hashlib
import os
from pathlib import Path
import resource
import sys
from uuid import uuid4

MIB = 1024 * 1024
BWRAP = "/usr/bin/bwrap"
SYSTEMD = "/usr/bin/systemd-run"
# Only reviewed GPU executables are eligible. A signed manifest cannot extend this set.
GPU_MODULES = {"241c9a32cfa31fe57c376e502324d99b7e352902ca534916455d73dce1032d09"}
LIB = "/lib/x86_64-linux-gnu"
WSL = Path("/usr/lib/wsl/lib")
BASE_LIBS = "libc.so.6 libm.so.6 libstdc++.so.6 libgcc_s.so.1"
CALLS = """
read write readv writev close fstat newfstatat stat statx lstat access faccessat faccessat2
openat open pread64 lseek readlink readlinkat getcwd getdents64
brk mmap munmap mprotect mremap madvise arch_prctl set_tid_address set_robust_list rseq
execve exit exit_group wait4 waitid futex sched_getaffinity sched_yield getcpu
clock_gettime clock_getres clock_nanosleep nanosleep gettimeofday time times getrusage
prlimit64 getrlimit getrandom uname getpid gettid getppid getuid geteuid getgid getegid
rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack restart_syscall
"""
GPU_CALLS = """
ioctl fcntl poll ppoll select pselect6 eventfd2 epoll_create1 epoll_ctl epoll_wait
pipe2 dup dup2 dup3 sysinfo getpriority sched_getparam sched_getscheduler
"""


def command(binary, profile):
    unit = f"strata-{uuid4().hex}.scope"
    return [SYSTEMD, "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
            "--unit=" + unit,
            "-p", "CPUQuota=800%", "-p", "TasksMax=32", "-p", "MemoryMax=512M",
            "-p", "MemorySwapMax=0", "-p", "RuntimeMaxSec=125",
            sys.executable, "-I", "-S", str(Path(__file__).resolve()), unit, profile, str(binary)]


def check_scope(unit):
    entry = Path("/proc/self/cgroup").read_text().strip()
    if not entry.startswith("0::/") or not entry.endswith("/" + unit):
        raise RuntimeError("Expected a cgroup v2 scope")
    root = Path("/sys/fs/cgroup") / entry[4:]
    for name, value in (("memory.max", 512*MIB), ("memory.swap.max", 0), ("pids.max", 32)):
        if int((root / name).read_text()) != value:
            raise RuntimeError(f"Missing {name} enforcement")
    quota, period = map(int, (root / "cpu.max").read_text().split())
    if not 0 < quota <= period * 8:
        raise RuntimeError("Missing CPU quota")


class Comparison(c.Structure):
    _fields_ = [("arg", c.c_uint), ("op", c.c_int), ("a", c.c_uint64), ("b", c.c_uint64)]


def filter_fd(gpu):
    # Generate a native-architecture filter using the libseccomp ABI. No compiled extension.
    lib = c.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = c.c_void_p
    deny, allow, equal = 0x00050000, 0x7fff0000, 4  # SCMP_ACT_ERRNO, SCMP_ACT_ALLOW, SCMP_CMP_EQ
    ctx = c.c_void_p(lib.seccomp_init(deny | errno.EPERM))
    if not ctx:
        raise RuntimeError("Cannot initialize seccomp")

    def rule(name, action=allow, comparison=None):
        number = lib.seccomp_syscall_resolve_name(name.encode())
        arg = c.byref(comparison) if comparison else None
        if number < 0 or lib.seccomp_rule_add_array(ctx, action, number, int(bool(arg)), arg):
            raise RuntimeError(f"Cannot install rule for {name}")

    try:
        for name in (CALLS + (GPU_CALLS if gpu else "")).split():
            rule(name)
        # glibc uses clone on ENOSYS. Only the exact pthread flag set is accepted.
        rule("clone3", deny | errno.ENOSYS)
        rule("clone", comparison=Comparison(0, equal, 0x3d0f00, 0))
        fd = os.memfd_create("strata-filter")
        if lib.seccomp_export_bpf(ctx, fd):
            raise RuntimeError("Cannot export seccomp filter")
        os.lseek(fd, 0, os.SEEK_SET)
        os.set_inheritable(fd, True)
        return fd
    finally:
        lib.seccomp_release(ctx)


def mounts(gpu):
    paths = ["/lib64/ld-linux-x86-64.so.2"]
    libs = BASE_LIBS
    args = []
    if gpu:
        libs += " libpthread.so.0 librt.so.1 libdl.so.2"
        drivers = list(Path("/usr/lib/wsl/drivers").glob("nv*/libcuda.so.1.1"))
        if len(drivers) != 1 or not Path("/dev/dxg").is_char_device():
            raise RuntimeError("WSL CUDA driver unavailable. Use Web or CPU.")
        driver = drivers[0].parent
        args += ["--proc", "/proc", "--remount-ro", "/proc", "--dev-bind", "/dev/dxg", "/dev/dxg",
                 "--ro-bind", str(drivers[0]), LIB + "/libcuda.so.1",
                 "--ro-bind", str(WSL / "libdxcore.so"), LIB + "/libdxcore.so",
                 "--setenv", "CUDA_CACHE_DISABLE", "1"]
        for name in ("nvcubins.bin", "libnvdxgdmal.so.1", "libnvidia-ptxjitcompiler.so.1"):
            args += ["--ro-bind", str(driver / name), str(driver / name)]
    else:
        libs += " libgomp.so.1"
    for path in paths + [LIB + "/" + lib for lib in libs.split()]:
        args += ["--ro-bind", path, path]
    return args


def enter(unit, profile, executable):
    check_scope(unit)
    if profile not in ("cpu", "gpu", "bundled"):
        raise RuntimeError("Unknown isolation profile")
    gpu = profile == "gpu"
    program = os.open(executable, os.O_RDONLY | os.O_NOFOLLOW)
    os.set_inheritable(program, True)
    if gpu:
        with os.fdopen(os.dup(program), "rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() not in GPU_MODULES:
                raise RuntimeError("GPU module not reviewed. Use Web or CPU.")
    fd = filter_fd(gpu)
    libraries = [] if profile == "bundled" else mounts(gpu)
    args = [BWRAP, "--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc",
            "--unshare-uts", "--unshare-cgroup", "--disable-userns", "--die-with-parent",
            "--cap-drop", "ALL", "--clearenv", "--hostname", "strata", "--chdir", "/",
            "--ro-bind-fd", str(program), "/app", *libraries, "--remount-ro", "/",
            "--seccomp", str(fd), "--", "/app"]
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:8])
    for kind, limit in ((resource.RLIMIT_CPU, 60), (resource.RLIMIT_CORE, 0),
                        (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_NOFILE, 128)):
        resource.setrlimit(kind, (limit, limit))
    if not gpu:
        resource.setrlimit(resource.RLIMIT_AS, (512*MIB, 512*MIB))
    os.execve(BWRAP, args, {})


if __name__ == "__main__":
    try:
        enter(*sys.argv[1:])
    except Exception as error:
        sys.exit(f"Linux sandbox unavailable: {error}")
