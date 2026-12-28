/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <errno.h>
#include <stdint.h>

#include "sys_darwin.h"

int32_t bc_darwin_getpid(void) {
    return -ENOSYS;
}

int64_t bc_darwin_phys_footprint(int32_t pid) {
    (void)pid;
    return -ENOSYS;
}

int64_t bc_darwin_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len) {
    (void)fd;
    (void)buf;
    (void)len;
    return -1000 - ENOSYS;
}

int64_t bc_darwin_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len) {
    (void)fd;
    (void)buf;
    (void)len;
    return -1000 - ENOSYS;
}

int32_t bc_darwin_set_nonblocking(int32_t fd) {
    (void)fd;
    return -ENOSYS;
}

int32_t bc_darwin_close_fd(int32_t fd) {
    (void)fd;
    return -ENOSYS;
}
