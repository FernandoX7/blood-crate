/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>

#include "sys_linux.h"

int32_t bc_linux_mount(const char *source, const char *target, const char *fstype, uint64_t flags, const char *data) {
    (void)source;
    (void)target;
    (void)fstype;
    (void)flags;
    (void)data;
    return -ENOSYS;
}

int32_t bc_linux_load_module(const char *path) {
    (void)path;
    return -ENOSYS;
}

int32_t bc_linux_vsock_listen(uint32_t port, int32_t backlog) {
    (void)port;
    (void)backlog;
    return -ENOSYS;
}

int32_t bc_linux_vsock_accept(int32_t listen_fd) {
    (void)listen_fd;
    return -ENOSYS;
}

int64_t bc_linux_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len) {
    (void)fd;
    (void)buf;
    (void)len;
    return -1000 - ENOSYS;
}

int64_t bc_linux_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len) {
    (void)fd;
    (void)buf;
    (void)len;
    return -1000 - ENOSYS;
}

int32_t bc_linux_close_fd(int32_t fd) {
    (void)fd;
    return -ENOSYS;
}

int64_t bc_linux_alloc_pages(uint32_t megabytes, uint8_t fill_byte) {
    (void)megabytes;
    (void)fill_byte;
    return -ENOSYS;
}

int64_t bc_linux_free_pages(void) {
    return -ENOSYS;
}

int64_t bc_linux_read_file(const char *path, uint8_t *buf, size_t cap) {
    (void)path;
    (void)buf;
    (void)cap;
    return -ENOSYS;
}

int64_t bc_linux_write_console(const uint8_t *buf, size_t len) {
    (void)buf;
    (void)len;
    return -ENOSYS;
}

int32_t bc_linux_poweroff(void) {
    return -ENOSYS;
}
