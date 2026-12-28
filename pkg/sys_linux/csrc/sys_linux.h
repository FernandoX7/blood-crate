/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#ifndef BLOODCRATE_SYS_LINUX_H
#define BLOODCRATE_SYS_LINUX_H

#include <stddef.h>
#include <stdint.h>

int32_t bc_linux_mount(const char *source, const char *target, const char *fstype, uint64_t flags, const char *data);
int32_t bc_linux_load_module(const char *path);
int32_t bc_linux_vsock_listen(uint32_t port, int32_t backlog);
int32_t bc_linux_vsock_accept(int32_t listen_fd);
int64_t bc_linux_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len);
int64_t bc_linux_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len);
int32_t bc_linux_close_fd(int32_t fd);
int64_t bc_linux_alloc_pages(uint32_t megabytes, uint8_t fill_byte);
int64_t bc_linux_free_pages(void);
int64_t bc_linux_read_file(const char *path, uint8_t *buf, size_t cap);
int64_t bc_linux_write_console(const uint8_t *buf, size_t len);
int32_t bc_linux_poweroff(void);

#endif
