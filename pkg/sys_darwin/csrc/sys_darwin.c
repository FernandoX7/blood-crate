/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <libproc.h>
#include <stdint.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <unistd.h>

#include "sys_darwin.h"

int32_t bc_darwin_getpid(void) {
    return (int32_t)getpid();
}

int64_t bc_darwin_phys_footprint(int32_t pid) {
    pid_t target = (pid <= 0) ? getpid() : (pid_t)pid;
    struct rusage_info_v4 ri;
    if (proc_pid_rusage(target, RUSAGE_INFO_V4, (rusage_info_t *)&ri) != 0) {
        return -(int64_t)errno;
    }
    return (int64_t)ri.ri_phys_footprint;
}

int64_t bc_darwin_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len) {
    if (len == 0) {
        return 0;
    }
    ssize_t n = read((int)fd, buf, len);
    if (n >= 0) {
        return (int64_t)n;
    }
    if (errno == EAGAIN || errno == EWOULDBLOCK) {
        return -1;
    }
    if (errno == EINTR) {
        return -2;
    }
    return -1000 - (int64_t)errno;
}

int64_t bc_darwin_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len) {
    if (len == 0) {
        return 0;
    }
    ssize_t n = write((int)fd, buf, len);
    if (n >= 0) {
        return (int64_t)n;
    }
    if (errno == EAGAIN || errno == EWOULDBLOCK) {
        return -1;
    }
    if (errno == EINTR) {
        return -2;
    }
    return -1000 - (int64_t)errno;
}

int32_t bc_darwin_set_nonblocking(int32_t fd) {
    int flags = fcntl((int)fd, F_GETFL, 0);
    if (flags < 0) {
        return -errno;
    }
    if (fcntl((int)fd, F_SETFL, flags | O_NONBLOCK) < 0) {
        return -errno;
    }
    int fdflags = fcntl((int)fd, F_GETFD, 0);
    if (fdflags >= 0) {
        (void)fcntl((int)fd, F_SETFD, fdflags | FD_CLOEXEC);
    }
    int one = 1;
    if (setsockopt((int)fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one)) != 0) {
#ifdef F_SETNOSIGPIPE
        (void)fcntl((int)fd, F_SETNOSIGPIPE, 1);
#endif
    }
    return 0;
}

int32_t bc_darwin_close_fd(int32_t fd) {
    if (fd < 0) {
        return 0;
    }
    if (close((int)fd) != 0) {
        return -errno;
    }
    return 0;
}
