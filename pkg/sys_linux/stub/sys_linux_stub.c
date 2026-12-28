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

int32_t bc_linux_ms_move(const char *source, const char *target) {
    (void)source;
    (void)target;
    return -ENOSYS;
}

int32_t bc_linux_switch_root(const char *new_root) {
    (void)new_root;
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

int32_t bc_linux_unix_connect_nonblock(const char *path) {
    (void)path;
    return -ENOSYS;
}

int32_t bc_linux_tcp_connect_nonblock(uint8_t family, uint32_t ipv4_be, uint16_t port) {
    (void)family;
    (void)ipv4_be;
    (void)port;
    return -ENOSYS;
}

int32_t bc_linux_shutdown_write(int32_t fd) {
    (void)fd;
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

int64_t bc_linux_alloc_pages_slot(uint32_t megabytes, uint8_t fill_byte, uint64_t *out_ptr, uint64_t *out_len) {
    (void)megabytes;
    (void)fill_byte;
    if (out_ptr != NULL) {
        *out_ptr = 0;
    }
    if (out_len != NULL) {
        *out_len = 0;
    }
    return -ENOSYS;
}

int64_t bc_linux_free_pages_slot(uint64_t ptr_raw, uint64_t len) {
    (void)ptr_raw;
    (void)len;
    return -ENOSYS;
}

int64_t bc_linux_read_file(const char *path, uint8_t *buf, size_t cap) {
    (void)path;
    (void)buf;
    (void)cap;
    return -ENOSYS;
}

int32_t bc_linux_write_file(const char *path, const uint8_t *buf, size_t len) {
    (void)path;
    (void)buf;
    (void)len;
    return -ENOSYS;
}

int32_t bc_linux_path_exists(const char *path) {
    (void)path;
    return 0;
}

int32_t bc_linux_fstrim(const char *mount_path, uint64_t *trimmed_bytes_out) {
    (void)mount_path;
    if (trimmed_bytes_out != NULL) {
        *trimmed_bytes_out = 0;
    }
    return -ENOSYS;
}

int32_t bc_linux_spawn_shell_bg(const char *cmd, const char *log_path) {
    (void)cmd;
    (void)log_path;
    return -ENOSYS;
}

int32_t bc_linux_run_shell_wait(const char *cmd, uint32_t timeout_ms) {
    (void)cmd;
    (void)timeout_ms;
    return -ENOSYS;
}

int32_t bc_linux_open_pty_shell(int32_t *child_pid_out) {
    if (child_pid_out != NULL) {
        *child_pid_out = -1;
    }
    return -ENOSYS;
}

int32_t bc_linux_pty_set_winsize(int32_t master_fd, uint16_t rows, uint16_t cols) {
    (void)master_fd;
    (void)rows;
    (void)cols;
    return -ENOSYS;
}

int64_t bc_linux_list_netns_pids(uint8_t *buf, size_t cap) {
    (void)buf;
    (void)cap;
    return 0;
}

int32_t bc_linux_reap_one(int32_t *exit_code_out) {
    if (exit_code_out != NULL) {
        *exit_code_out = 0;
    }
    return 0;
}

int32_t bc_linux_kill_pid(int32_t pid, int32_t sig) {
    (void)pid;
    (void)sig;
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
