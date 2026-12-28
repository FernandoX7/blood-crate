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

int32_t bc_darwin_send_fd(int32_t sock_fd, int32_t fd_to_send, const uint8_t *meta, size_t meta_len) {
    (void)sock_fd;
    (void)fd_to_send;
    (void)meta;
    (void)meta_len;
    return -ENOSYS;
}

int64_t bc_darwin_recv_fd(int32_t sock_fd, uint8_t *meta, size_t meta_cap, int32_t *out_fd) {
    (void)sock_fd;
    (void)meta;
    (void)meta_cap;
    if (out_fd != NULL) {
        *out_fd = -1;
    }
    return -1000 - ENOSYS;
}

int32_t bc_darwin_create_sparse_file(const char *path, uint64_t size_bytes) {
    (void)path;
    (void)size_bytes;
    return -ENOSYS;
}

int32_t bc_darwin_open_log_append(const char *path) {
    (void)path;
    return -ENOSYS;
}

int32_t bc_darwin_isatty(int32_t fd) {
    (void)fd;
    return 0;
}

int32_t bc_darwin_fd_is_reg(int32_t fd) {
    (void)fd;
    return 0;
}

int32_t bc_darwin_tty_set_raw(int32_t fd) {
    (void)fd;
    return -ENOSYS;
}

int32_t bc_darwin_tty_restore(int32_t fd) {
    (void)fd;
    return -ENOSYS;
}

int32_t bc_darwin_tty_get_winsize(int32_t fd, uint16_t *rows_out, uint16_t *cols_out) {
    (void)fd;
    if (rows_out != NULL) {
        *rows_out = 0;
    }
    if (cols_out != NULL) {
        *cols_out = 0;
    }
    return -ENOSYS;
}

int32_t bc_darwin_winch_watch_open(void) {
    return -ENOSYS;
}

void bc_darwin_winch_watch_close(int32_t read_fd) {
    (void)read_fd;
}

int32_t bc_darwin_mempressure_start(void) {
    return 0;
}

int32_t bc_darwin_mempressure_level(void) {
    return 0;
}

void bc_darwin_mempressure_stop(void) {
}

int32_t bc_darwin_spawn_detached(const char *exe, const uint8_t *argv_nul, size_t argv_len, const char *log_path) {
    (void)exe;
    (void)argv_nul;
    (void)argv_len;
    (void)log_path;
    return -ENOSYS;
}

int32_t bc_darwin_waitpid_nonblock(int32_t pid) {
    (void)pid;
    return -ENOSYS;
}

int32_t bc_darwin_pid_alive(int32_t pid) {
    (void)pid;
    return 0;
}

int32_t bc_darwin_symlink(const char *target, const char *link_path) {
    (void)target;
    (void)link_path;
    return -ENOSYS;
}

int32_t bc_darwin_clonefile(const char *src, const char *dst) {
    (void)src;
    (void)dst;
    return -ENOSYS;
}

int32_t bc_darwin_stat_disk_usage(const char *path, uint64_t *logical_out, uint64_t *allocated_out) {
    (void)path;
    if (logical_out != NULL) {
        *logical_out = 0;
    }
    if (allocated_out != NULL) {
        *allocated_out = 0;
    }
    return -ENOSYS;
}

int32_t bc_darwin_punch_zero_holes(const char *path, uint64_t *reclaimed_bytes_out) {
    (void)path;
    if (reclaimed_bytes_out != NULL) {
        *reclaimed_bytes_out = 0;
    }
    return -ENOSYS;
}

int32_t bc_darwin_export_sparse_archive(const char *disk_path, const uint8_t *meta, size_t meta_len, const char *out_path) {
    (void)disk_path;
    (void)meta;
    (void)meta_len;
    (void)out_path;
    return -ENOSYS;
}

int32_t bc_darwin_import_sparse_archive(const char *archive_path, const char *disk_out_path, uint8_t *meta_out, size_t meta_cap, uint64_t *meta_len_out) {
    (void)archive_path;
    (void)disk_out_path;
    (void)meta_out;
    (void)meta_cap;
    if (meta_len_out != NULL) {
        *meta_len_out = 0;
    }
    return -ENOSYS;
}
