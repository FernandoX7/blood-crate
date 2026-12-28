/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#ifndef BLOODCRATE_SYS_LINUX_H
#define BLOODCRATE_SYS_LINUX_H

#include <stddef.h>
#include <stdint.h>

int32_t bc_linux_mount(const char *source, const char *target, const char *fstype, uint64_t flags, const char *data);
int32_t bc_linux_ms_move(const char *source, const char *target);
int32_t bc_linux_switch_root(const char *new_root);
int32_t bc_linux_load_module(const char *path);
int32_t bc_linux_vsock_listen(uint32_t port, int32_t backlog);
int32_t bc_linux_vsock_accept(int32_t listen_fd);
int32_t bc_linux_unix_connect_nonblock(const char *path);
int32_t bc_linux_tcp_connect_nonblock(uint8_t family, uint32_t ipv4_be, uint16_t port);
int32_t bc_linux_shutdown_write(int32_t fd);
int64_t bc_linux_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len);
int64_t bc_linux_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len);
int32_t bc_linux_close_fd(int32_t fd);
int64_t bc_linux_alloc_pages_slot(uint32_t megabytes, uint8_t fill_byte, uint64_t *out_ptr, uint64_t *out_len);
int64_t bc_linux_free_pages_slot(uint64_t ptr_raw, uint64_t len);
int64_t bc_linux_read_file(const char *path, uint8_t *buf, size_t cap);
int32_t bc_linux_write_file(const char *path, const uint8_t *buf, size_t len);
int32_t bc_linux_path_exists(const char *path);
int32_t bc_linux_fstrim(const char *mount_path, uint64_t *trimmed_bytes_out);
int32_t bc_linux_spawn_shell_bg(const char *cmd, const char *log_path);
int32_t bc_linux_run_shell_wait(const char *cmd, uint32_t timeout_ms);
int32_t bc_linux_open_pty_shell(int32_t *child_pid_out);
int32_t bc_linux_pty_set_winsize(int32_t master_fd, uint16_t rows, uint16_t cols);
int64_t bc_linux_list_netns_pids(uint8_t *buf, size_t cap);
int32_t bc_linux_reap_one(int32_t *exit_code_out);
int32_t bc_linux_kill_pid(int32_t pid, int32_t sig);
int64_t bc_linux_write_console(const uint8_t *buf, size_t len);
int32_t bc_linux_poweroff(void);

#endif
