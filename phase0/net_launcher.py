"""Linux x86-64, fixture-only transport. The supervisor pins every TCP channel."""

import ctypes
import errno
import fcntl
import os
import select
import socket
import struct
import sys

# Linux seccomp.h and libseccomp ABI for this x86-64 test image.
NOTIF_RECV = 0xC0502100
NOTIF_SEND = 0xC0182101
NOTIF_ADDFD = 0x40182103
ADDFD_SEND = 2
NOTIFY = 0x7FC00000
ERRNO = 0x00050000


def restrict(channel):
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    context = ctypes.c_void_p(lib.seccomp_init(0x7FFF0000))
    if not context.value:
        raise RuntimeError("No seccomp context")
    # connect() is emulated as successful on the preconnected descriptor.
    # The worker never gets a kernel connect to its requested address.
    for name, action in [
        (b"socket", NOTIFY),
        (b"connect", ERRNO),
        (b"io_uring_setup", ERRNO | errno.EPERM),
        (b"bind", ERRNO | errno.EPERM),
        (b"listen", ERRNO | errno.EPERM),
    ]:
        nr = lib.seccomp_syscall_resolve_name(name)
        if nr < 0 or lib.seccomp_rule_add(context, action, nr, 0):
            raise RuntimeError("Missing network rule")
    if lib.seccomp_load(context):
        raise RuntimeError("Filter load failed")
    fd = lib.seccomp_notify_fd(context)
    if fd < 0 or socket.send_fds(channel, [b"N"], [fd]) != 1:
        raise RuntimeError("No notification channel")
    os.close(fd)
    channel.close()


def permitted(domain, kind, protocol):
    flags = socket.SOCK_NONBLOCK | socket.SOCK_CLOEXEC
    return (
        domain == socket.AF_INET
        and (kind & ~flags) == socket.SOCK_STREAM
        and protocol in (0, socket.IPPROTO_TCP)
    )


def deliver(fd, port):
    request = bytearray(80)
    fcntl.ioctl(fd, NOTIF_RECV, request, True)
    ident = struct.unpack_from("=Q", request)[0]
    domain, kind, protocol = struct.unpack_from("=QQQ", request, 32)
    if not permitted(domain, kind, protocol):
        fcntl.ioctl(fd, NOTIF_SEND, struct.pack("=QqiI", ident, 0, -errno.EPERM, 0))
        return
    # No worker-controlled destination is consulted by the supervisor.
    with socket.create_connection(("127.0.0.1", port), timeout=2) as conn:
        conn.setblocking(not bool(kind & socket.SOCK_NONBLOCK))
        flags = os.O_CLOEXEC if kind & socket.SOCK_CLOEXEC else 0
        payload = struct.pack("=QIIII", ident, ADDFD_SEND, conn.fileno(), 0, flags)
        fcntl.ioctl(fd, NOTIF_ADDFD, payload)


def supervise(port, args):
    if os.uname().machine != "x86_64" or struct.calcsize("P") != 8:
        raise RuntimeError("Unsupported seccomp ABI")
    parent, child = socket.socketpair()
    pid = os.fork()
    if not pid:
        parent.close()
        restrict(child)
        os.execv(args[0], args)
    child.close()
    with parent:
        tag, descriptors, _, _ = socket.recv_fds(parent, 1, 1)
    if tag != b"N" or len(descriptors) != 1:
        raise RuntimeError("Worker did not install policy")
    fd = descriptors[0]
    poll = select.poll()
    poll.register(fd, select.POLLIN)
    try:
        while True:
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                return os.waitstatus_to_exitcode(status)
            for _, event in poll.poll(100):
                if event & select.POLLIN:
                    deliver(fd, port)
                elif event & select.POLLHUP:
                    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
                else:
                    raise RuntimeError("Network supervisor lost the listener")
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(supervise(int(sys.argv[1]), sys.argv[2:]))
