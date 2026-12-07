import ctypes
import errno

_ALLOW = 0x7FFF0000
_ERRNO = 0x00050000
_MASKED_EQ = 7
_CLONE_THREAD = 0x00010000


class _Argument(ctypes.Structure):
    _fields_ = (
        ("arg", ctypes.c_uint),
        ("op", ctypes.c_int),
        ("mask", ctypes.c_uint64),
        ("value", ctypes.c_uint64),
    )


def restrict_process_creation() -> None:
    """Оставляет рабочие потоки, а создание новых процессов запрещает в ядре."""
    seccomp = ctypes.CDLL("libseccomp.so.2")
    seccomp.seccomp_init.argtypes = (ctypes.c_uint32,)
    seccomp.seccomp_init.restype = ctypes.c_void_p
    seccomp.seccomp_release.argtypes = (ctypes.c_void_p,)
    seccomp.seccomp_load.argtypes = (ctypes.c_void_p,)
    seccomp.seccomp_syscall_resolve_name.argtypes = (ctypes.c_char_p,)
    seccomp.seccomp_rule_add_array.argtypes = (
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint,
        ctypes.POINTER(_Argument),
    )
    context = seccomp.seccomp_init(_ALLOW)
    if not context:
        raise RuntimeError("Не удалось создать фильтр процесса шаблона")
    try:
        clone_without_thread = _Argument(0, _MASKED_EQ, _CLONE_THREAD, 0)
        # glibc повторяет создание потока через clone, если clone3 недоступен.
        rules = [
            (b"clone3", errno.ENOSYS, None),
            (b"clone", errno.EPERM, clone_without_thread),
            *((name, errno.EPERM, None) for name in (b"fork", b"vfork", b"execve", b"execveat", b"setsid", b"setpgid")),
        ]
        for name, error, argument in rules:
            syscall = seccomp.seccomp_syscall_resolve_name(name)
            if syscall < 0:
                continue
            status = seccomp.seccomp_rule_add_array(
                context, _ERRNO | error, syscall, int(argument is not None), argument
            )
            if status < 0:
                raise OSError(-status, "Не удалось настроить фильтр процесса шаблона")
        if (status := seccomp.seccomp_load(context)) < 0:
            raise OSError(-status, "Не удалось применить фильтр процесса шаблона")
    finally:
        seccomp.seccomp_release(context)
