/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#ifndef BLOODCRATE_SYS_DARWIN_H
#define BLOODCRATE_SYS_DARWIN_H

#include <stddef.h>
#include <stdint.h>

int32_t bc_darwin_getpid(void);
int64_t bc_darwin_phys_footprint(int32_t pid);
int64_t bc_darwin_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len);
int64_t bc_darwin_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len);
int32_t bc_darwin_set_nonblocking(int32_t fd);
int32_t bc_darwin_close_fd(int32_t fd);

#endif
