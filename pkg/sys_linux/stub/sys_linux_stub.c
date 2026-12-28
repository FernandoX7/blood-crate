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

int32_t bc_linux_net_up_dhcp(uint8_t *ip_buf, size_t ip_cap) {
    (void)ip_buf;
    (void)ip_cap;
    return -ENOSYS;
}

int32_t bc_linux_unix_listen(const char *path, uint32_t mode, int32_t backlog) {
    (void)path;
    (void)mode;
    (void)backlog;
    return -ENOSYS;
}

int32_t bc_linux_unix_accept(int32_t listen_fd) {
    (void)listen_fd;
    return -ENOSYS;
}

int32_t bc_linux_sync_clock(int64_t host_epoch_secs, int64_t *drift_ms_out) {
    (void)host_epoch_secs;
    if (drift_ms_out != NULL) *drift_ms_out = 0;
    return -ENOSYS;
}

int32_t bc_linux_symlink_force(const char *target, const char *link_path) {
    (void)target;
    (void)link_path;
    return -ENOSYS;
}

int32_t bc_linux_spawn_exec(
    const uint8_t *argv_nul,
    size_t argv_len,
    const uint8_t *env_nul,
    size_t env_len,
    const char *cwd,
    int32_t use_tty,
    uint16_t rows,
    uint16_t cols,
    int32_t *stdin_fd_out,
    int32_t *stdout_fd_out,
    int32_t *stderr_fd_out,
    int32_t *child_pid_out
) {
    (void)argv_nul;
    (void)argv_len;
    (void)env_nul;
    (void)env_len;
    (void)cwd;
    (void)use_tty;
    (void)rows;
    (void)cols;
    if (stdin_fd_out != NULL) *stdin_fd_out = -1;
    if (stdout_fd_out != NULL) *stdout_fd_out = -1;
    if (stderr_fd_out != NULL) *stderr_fd_out = -1;
    if (child_pid_out != NULL) *child_pid_out = -1;
    return -ENOSYS;
}
