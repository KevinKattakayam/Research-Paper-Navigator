"""Linux confinement applied to the PDF child before reading any PDF bytes."""

import ctypes as c
import errno
import os
import platform
import sys

CREATE_RULESET = 444
ADD_RULE = 445
RESTRICT_SELF = 446
CREATE_VERSION = 1
PATH_BENEATH = 1
PR_SET_NO_NEW_PRIVS = 38
FS_READ_ONLY = (1 << 2) | (1 << 3)
SCMP_ACT_ALLOW = 0x7FFF0000
SCMP_ACT_EPERM = 0x00050000 | errno.EPERM
BLOCKED_SYSCALLS = (
    "socket", "socketpair", "io_uring_setup", "io_uring_enter", "io_uring_register",
    "fork", "vfork", "clone", "clone3", "execve", "execveat", "ptrace",
    "process_vm_readv", "process_vm_writev", "pidfd_getfd", "prlimit64", "rt_sigqueueinfo", "rt_tgsigqueueinfo", "kill", "tkill", "tgkill", "pidfd_send_signal",
)


class PathRule(c.Structure):
    _pack_ = 1
    _fields_ = [("access", c.c_uint64), ("parent_fd", c.c_int32)]


def _checked(result):
    if result < 0:
        error = c.get_errno()
        raise OSError(error, os.strerror(error))
    return result


def _filter_syscalls(library):
    library.seccomp_init.argtypes = [c.c_uint32]
    library.seccomp_init.restype = c.c_void_p
    library.seccomp_release.argtypes = [c.c_void_p]
    library.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
    library.seccomp_rule_add.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint]
    library.seccomp_load.argtypes = [c.c_void_p]
    context = library.seccomp_init(SCMP_ACT_ALLOW)
    if not context:
        raise RuntimeError("Cannot allocate the PDF syscall filter.")
    try:
        for name in BLOCKED_SYSCALLS:
            number = library.seccomp_syscall_resolve_name(name.encode("ascii"))
            if number < 0:
                raise RuntimeError("Cannot resolve a required PDF syscall restriction.")
            result = library.seccomp_rule_add(context, SCMP_ACT_EPERM, number, 0)
            if result < 0:
                raise OSError(-result, "Cannot add a PDF syscall restriction.")
        result = library.seccomp_load(context)
        if result < 0:
            raise OSError(-result, "Cannot enforce the PDF syscall filter.")
    finally:
        library.seccomp_release(context)


def confine(tessdata=None):
    if sys.platform != "linux" or platform.machine() not in {"x86_64", "aarch64"}:
        raise RuntimeError("PDF confinement requires Linux x86-64 or arm64.")
    library = c.CDLL("libseccomp.so.2")
    libc = c.CDLL(None, use_errno=True)
    _checked(libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
    abi = _checked(libc.syscall(CREATE_RULESET, 0, 0, CREATE_VERSION))
    if abi < 4:
        raise RuntimeError("PDF confinement requires Landlock ABI 4.")
    # ABI 4 covers filesystem actions through truncate, plus TCP bind/connect.
    attrs = (c.c_uint64 * 2)((1 << 15) - 1, 3)
    rules = _checked(libc.syscall(CREATE_RULESET, c.byref(attrs), c.sizeof(attrs), 0))
    try:
        if tessdata is not None:
            directory = os.open(tessdata, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                policy = PathRule(FS_READ_ONLY, directory)
                _checked(libc.syscall(ADD_RULE, rules, PATH_BENEATH, c.byref(policy), 0))
            finally:
                os.close(directory)
        _checked(libc.syscall(RESTRICT_SELF, rules, 0))
    finally:
        os.close(rules)
    _filter_syscalls(library)
