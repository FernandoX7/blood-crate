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

int32_t bc_darwin_pid_metrics(
    int32_t pid,
    uint64_t *cpu_ns_out,
    uint64_t *disk_read_out,
    uint64_t *disk_write_out,
    uint64_t *phys_footprint_out
) {
    (void)pid;
    if (cpu_ns_out != NULL) {
        *cpu_ns_out = 0;
    }
    if (disk_read_out != NULL) {
        *disk_read_out = 0;
    }
    if (disk_write_out != NULL) {
        *disk_write_out = 0;
    }
    if (phys_footprint_out != NULL) {
        *phys_footprint_out = 0;
    }
    return -ENOSYS;
}

void bc_darwin_relieve_malloc_pressure(void) {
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

int32_t bc_darwin_spawn_detached_compact(const char *exe, const uint8_t *argv_nul, size_t argv_len, const char *log_path) {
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

int32_t bc_darwin_waitpid_exit(int32_t pid, int32_t *exit_code_out) {
    (void)pid;
    if (exit_code_out != NULL) {
        *exit_code_out = -1;
    }
    return -ENOSYS;
}

int32_t bc_darwin_kill_pgrp(int32_t pgid, int32_t sig) {
    (void)pgid;
    (void)sig;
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

int32_t bc_darwin_wake_pipe_open(int32_t *read_fd_out, int32_t *write_fd_out) {
    if (read_fd_out != NULL) {
        *read_fd_out = -1;
    }
    if (write_fd_out != NULL) {
        *write_fd_out = -1;
    }
    return -ENOSYS;
}

int32_t bc_darwin_wake_pipe_signal(int32_t write_fd) {
    (void)write_fd;
    return -ENOSYS;
}

void bc_darwin_wake_pipe_drain(int32_t read_fd) {
    (void)read_fd;
}

void bc_darwin_wake_pipe_close(int32_t read_fd, int32_t write_fd) {
    (void)read_fd;
    (void)write_fd;
}

int32_t bc_darwin_menubar_init(const char *title_utf8, const char *tooltip_utf8) {
    (void)title_utf8;
    (void)tooltip_utf8;
    return -ENOSYS;
}

int32_t bc_darwin_menubar_wake_fd(void) {
    return -1;
}

int32_t bc_darwin_menubar_set_menu(const uint8_t *items_nul, size_t items_len) {
    (void)items_nul;
    (void)items_len;
    return -ENOSYS;
}

int32_t bc_darwin_menubar_poll_action(uint8_t *out_buf, size_t out_cap) {
    (void)out_buf;
    (void)out_cap;
    return 0;
}

int32_t bc_darwin_menubar_activate_app(void) {
    return -ENOSYS;
}

void bc_darwin_menubar_shutdown(void) {
}

int32_t bc_darwin_system_is_dark(void) {
    return 1;
}

int32_t bc_darwin_prefers_reduced_motion(void) {
    return 0;
}

int32_t bc_darwin_preferred_language(uint8_t *out_buf, size_t out_cap) {
    (void)out_buf;
    (void)out_cap;
    return 0;
}

int32_t bc_darwin_updater_prepare(const char *data_dir_utf8, uint8_t *build_out, size_t build_cap) {
    (void)data_dir_utf8;
    (void)build_out;
    (void)build_cap;
    return 0;
}

int32_t bc_darwin_updater_start(int32_t auto_schedule) {
    (void)auto_schedule;
    return 0;
}

int32_t bc_darwin_updater_wake_fd(void) {
    return -1;
}

int32_t bc_darwin_updater_attach_app_menu(const char *check_title_utf8) {
    (void)check_title_utf8;
    return -ENOSYS;
}

int32_t bc_darwin_updater_status(void) {
    return 0;
}

int32_t bc_darwin_updater_get_auto_checks(void) {
    return 0;
}

int32_t bc_darwin_updater_set_auto_checks(int32_t enabled) {
    (void)enabled;
    return -ENOSYS;
}

int32_t bc_darwin_updater_can_check(void) {
    return 0;
}

int32_t bc_darwin_updater_check_for_updates(void) {
    return -ENOSYS;
}

int32_t bc_darwin_updater_poll_event(uint8_t *out_buf, size_t out_cap) {
    (void)out_buf;
    (void)out_cap;
    return 0;
}

void bc_darwin_updater_shutdown(void) {
}
