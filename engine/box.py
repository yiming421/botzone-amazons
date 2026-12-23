"""Linux-only execution. Run inside a private user, mount, IPC, PID and network namespace."""
from contextlib import contextmanager
import ctypes as ct
import errno
import math
import os
from pathlib import Path
import resource
import select
import shutil
import signal
import subprocess as sp
import tempfile
import time

M = 1024 ** 2
MAX_SOURCE = 4 * M
COMPILE_LIMIT = 20
LIMIT = 1.0
MEMORY = 256 * M
ENV = {"LANG": "C", "PATH": "/usr/bin:/bin", "TMPDIR": "/tmp", "HOME": "/tmp"}
libc = ct.CDLL(None, use_errno=True)
sc = ct.CDLL("libseccomp.so.2")
sc.seccomp_init.restype = ct.c_void_p
sc.seccomp_rule_add.argtypes = [ct.c_void_p, ct.c_uint32, ct.c_int, ct.c_uint]
sc.seccomp_load.argtypes = [ct.c_void_p]
sc.seccomp_release.argtypes = [ct.c_void_p]

# At runtime only the bot binary and the dynamic libraries are present.
RUN_ALLOW = """
read readv write writev close close_range open openat access faccessat faccessat2
fstat stat lstat newfstatat statx lseek pread64 readlink readlinkat ioctl fcntl
brk mmap mprotect munmap mremap madvise arch_prctl set_tid_address
set_robust_list rseq futex rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack
prlimit64 getrlimit getrusage gettimeofday time clock_gettime clock_getres
clock_nanosleep nanosleep getrandom getpid gettid getuid getgid geteuid getegid
getcwd uname sched_getaffinity sched_yield getcpu sysinfo
execve exit exit_group restart_syscall
"""
BUILD_DENY = """
socket socketpair connect bind listen accept accept4 ptrace mount umount2
pivot_root chroot setns unshare bpf keyctl add_key request_key
process_vm_readv process_vm_writev pidfd_getfd pidfd_send_signal
setsid setpgid kill tkill tgkill io_uring_setup perf_event_open userfaultfd
open_tree move_mount fsopen fsmount mount_setattr
"""


def filter_for(build):
    allow, denied = 0x7fff0000, 0x50000 | errno.EPERM
    ctx = sc.seccomp_init(allow if build else denied)
    if not ctx:
        raise RuntimeError("seccomp_init failed")
    for name in (BUILD_DENY if build else RUN_ALLOW).split():
        num = sc.seccomp_syscall_resolve_name(name.encode())
        if num < 0 or sc.seccomp_rule_add(ctx, denied if build else allow, num, 0):
            raise RuntimeError(f"seccomp failed for {name}")
    return ctx


def mount(*args):
    sp.run(["/usr/bin/mount", *args], check=True, env=ENV)


def limits(root, policy, build, wall):
    os.chroot(root)
    os.chdir("/tmp" if build else "/")
    os.umask(0o077)
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    for kind, value in (
        (resource.RLIMIT_AS, 1024 * M if build else MEMORY),
        (resource.RLIMIT_CPU, max(1, math.ceil(wall))),
        (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 64),
        (resource.RLIMIT_FSIZE, 16 * M if build else 0),
    ):
        resource.setrlimit(kind, (value, value))
    # Prevent UID 0 in the user namespace regaining capabilities on exec.
    if libc.prctl(38, 1, 0, 0, 0) or libc.prctl(28, 3, 0, 0, 0):
        raise OSError(ct.get_errno(), "prctl")
    header = (ct.c_uint * 2)(0x20080522, 0)
    if libc.capset(header, (ct.c_uint * 6)()) or sc.seccomp_load(policy):
        raise RuntimeError("could not drop capabilities or load seccomp")


class OutOfTime(Exception):
    pass


class BotError(Exception):
    def __init__(self, kind, detail="", elapsed=0.0):
        super().__init__(kind + (" " + detail if detail else ""))
        self.kind, self.detail, self.elapsed = kind, detail, elapsed


def execute(root, policy, args, data, wall, deadline, build=False):
    if deadline is not None and time.time() >= deadline:
        raise OutOfTime
    remaining = float("inf") if deadline is None else deadline - time.time()
    started = time.monotonic()
    end = started + min(wall, remaining)
    outputs = [bytearray(), bytearray()]
    reason = ""
    # Inputs are always one game history (well below PIPE_BUF). The controller
    # is single threaded. Never let a failed setup fall back to host execution.
    assert len(data) < 4096
    with sp.Popen(args, env=ENV, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE,
                  start_new_session=True, close_fds=True,
                  preexec_fn=lambda: limits(root, policy, build, wall)) as p:
        try:
            try:
                p.stdin.write(data)
                p.stdin.close()
            except BrokenPipeError:
                pass
            fds = {p.stdout.fileno(): outputs[0], p.stderr.fileno(): outputs[1]}
            while fds and not reason:
                remaining_io = end - time.monotonic()
                if remaining_io <= 0:
                    reason = "timeout"
                    break
                ready = select.select(list(fds), [], [], remaining_io)[0]
                for fd in ready:
                    chunk = os.read(fd, 8192)
                    if not chunk:
                        del fds[fd]
                    else:
                        fds[fd].extend(chunk)
                        if len(fds[fd]) > (32768 if build else 8192):
                            reason = "output-limit"
            if not reason:
                try:
                    p.wait(timeout=max(0.0, end-time.monotonic()))
                except sp.TimeoutExpired:
                    reason = "timeout"
        finally:
            if p.poll() is None or build:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            p.wait()
    dt = time.monotonic() - started
    if deadline is not None and time.time() >= deadline:
        raise OutOfTime
    if dt > wall or p.returncode == -signal.SIGXCPU:
        reason = "timeout"
    if reason or p.returncode:
        details = bytes(outputs[1][:3500]).decode(errors="replace")
        raise BotError(reason or ("compile" if build else "crash"),
                       f"exit={p.returncode} {details}".strip(), dt)
    return bytes(outputs[0]), dt


class Sandbox:
    def __init__(self, base, deadline):
        self.base, self.deadline = base, deadline
        self.compile_policy, self.run_policy = filter_for(True), filter_for(False)
        self.compiler = base / "compiler"
        cc = self.compiler
        cc.mkdir()
        (cc / "tmp").mkdir()
        for path in ("usr/bin", "usr/lib/gcc", "usr/lib/x86_64-linux-gnu",
                     "usr/lib64", "usr/include", "usr/libexec/gcc", "dev/null"):
            # Ubuntu 22.04 keeps GCC helpers in /usr/lib/gcc.
            if path == "usr/libexec/gcc" and not Path("/usr/libexec/gcc").is_dir():
                continue
            dest = cc / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.touch() if path == "dev/null" else dest.mkdir()
            mount("--bind", "/" + path, dest)
            if path != "dev/null":
                mount("-o", "remount,bind,ro,nosuid,nodev,relatime", dest)
        for name in ("lib", "bin", "lib64"):
            (cc / name).symlink_to("usr/" + name)

    def compile(self, data, name="bot", *, cpp17=False):
        if not data or len(data) > MAX_SOURCE:
            raise BotError("source-size", "need 1 byte to 4 MiB")
        wd = self.compiler / "tmp"
        src = wd / "main.cpp"
        src.write_bytes(data)
        binary = wd / "player"
        binary.unlink(missing_ok=True)
        execute(self.compiler, self.compile_policy, [
            "/usr/bin/g++", "-std=c++17" if cpp17 else "-std=c++14", "-O2", "-D_BOTZONE_ONLINE",
            "-fdiagnostics-color=never", "main.cpp", "-o", "player"
        ], b"", COMPILE_LIMIT, self.deadline, build=True)
        if binary.is_symlink() or not binary.is_file():
            raise BotError("compile", "missing executable")
        # A separate read-only tree for each player. No /proc, host disks or source.
        root = self.base / name
        root.mkdir()
        mount("-t", "tmpfs", "-o", "size=32m,nr_inodes=128,nosuid,nodev", "tmpfs", root)
        for lib in ["lib64/ld-linux-x86-64.so.2"] + [
            "lib/x86_64-linux-gnu/" + item for item in
            ("libstdc++.so.6", "libgcc_s.so.1", "libm.so.6", "libc.so.6", "libpthread.so.0")
        ]:
            (root / lib).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile("/" + lib, root / lib)
            (root / lib).chmod(0o555)
        shutil.copyfile(binary, root / "player")
        (root / "player").chmod(0o555)
        mount("-o", "remount,bind,ro,nosuid,nodev,relatime", root)
        binary.unlink()
        src.unlink()
        return root

    def run(self, root, data, first=False, extra=(), wall=None):
        return execute(root, self.run_policy, ["/player", *extra], data,
                       (2 * LIMIT if first else LIMIT) if wall is None else wall, self.deadline)


@contextmanager
def isolated(deadline=None):
    if os.getpid() != 1 or os.getuid() != 0:
        raise RuntimeError("requires a new unprivileged PID and user namespace")
    base = Path(tempfile.mkdtemp(prefix="amz-", dir="/tmp"))
    try:
        mount("-t", "tmpfs", "-o", "size=96m,nr_inodes=512,nosuid,nodev", "tmpfs", base)
        yield Sandbox(base, deadline)
    finally:
        # Only a private mount tree. A failed umount must never trigger recursive deletion.
        if os.path.ismount(base):
            sp.run(["/usr/bin/umount", "-R", base], env=ENV, check=True)
        base.rmdir()
