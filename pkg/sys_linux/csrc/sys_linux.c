/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <linux/vm_sockets.h>
#include <time.h>
#include <unistd.h>

#include "sys_linux.h"

struct bc_fstrim_range {
    uint64_t start;
    uint64_t len;
    uint64_t minlen;
};

#define BC_FITRIM _IOWR('X', 121, struct bc_fstrim_range)

static char *const BC_DEFAULT_ENVP[] = {
    "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME=/root",
    "TERM=xterm-256color",
    NULL
};

static void bc_mkdir_p(const char *path) {
    if (path == NULL || path[0] == '\0') {
        return;
    }
    char tmp[256];
    size_t n = strlen(path);
    if (n >= sizeof(tmp)) {
        return;
    }
    memcpy(tmp, path, n + 1);
    for (size_t i = 1; i < n; i++) {
        if (tmp[i] == '/') {
            tmp[i] = '\0';
            (void)mkdir(tmp, 0755);
            tmp[i] = '/';
        }
    }
    (void)mkdir(tmp, 0755);
}

int32_t bc_linux_mount(const char *source, const char *target, const char *fstype, uint64_t flags, const char *data) {
    if (source == NULL || target == NULL || fstype == NULL) {
        return -EINVAL;
    }
    bc_mkdir_p(target);
    const void *opt = (data != NULL && data[0] != '\0') ? (const void *)data : NULL;
    if (mount(source, target, fstype, (unsigned long)flags, opt) != 0) {
        if (errno == EBUSY) {
            return 0;
        }
        return -errno;
    }
    return 0;
}

int32_t bc_linux_ms_move(const char *source, const char *target) {
    if (source == NULL || target == NULL) {
        return -EINVAL;
    }
    bc_mkdir_p(target);
    if (mount(source, target, NULL, MS_MOVE, NULL) != 0) {
        return -errno;
    }
    return 0;
}

int32_t bc_linux_switch_root(const char *new_root) {
    if (new_root == NULL || new_root[0] == '\0') {
        return -EINVAL;
    }
    if (chdir(new_root) != 0) {
        return -errno;
    }
    if (mount(".", "/", NULL, MS_MOVE, NULL) != 0) {
        return -errno;
    }
    if (chroot(".") != 0) {
        return -errno;
    }
    if (chdir("/") != 0) {
        return -errno;
    }
    return 0;
}

int32_t bc_linux_load_module(const char *path) {
    if (path == NULL || path[0] == '\0') {
        return -EINVAL;
    }
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return -errno;
    }
    long rc = syscall(SYS_finit_module, fd, "", 0);
    int saved = errno;
    close(fd);
    if (rc != 0) {
        if (saved == EEXIST) {
            return 0;
        }
        return -saved;
    }
    return 0;
}

int32_t bc_linux_vsock_listen(uint32_t port, int32_t backlog) {
    int fd = socket(AF_VSOCK, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) {
        return -errno;
    }
    struct sockaddr_vm addr;
    memset(&addr, 0, sizeof(addr));
    addr.svm_family = AF_VSOCK;
    addr.svm_cid = VMADDR_CID_ANY;
    addr.svm_port = port;
    if (bind(fd, (const struct sockaddr *)&addr, sizeof(addr)) != 0) {
        int saved = errno;
        close(fd);
        return -saved;
    }
    if (listen(fd, backlog > 0 ? backlog : 64) != 0) {
        int saved = errno;
        close(fd);
        return -saved;
    }
    return fd;
}

int32_t bc_linux_vsock_accept(int32_t listen_fd) {
    int fd = accept4((int)listen_fd, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC);
    if (fd < 0) {
        if (errno == EAGAIN || errno == EWOULDBLOCK) {
            return -EAGAIN;
        }
        return -errno;
    }
    return fd;
}

int32_t bc_linux_unix_connect_nonblock(const char *path) {
    if (path == NULL || path[0] == '\0') {
        return -EINVAL;
    }
    size_t n = strlen(path);
    struct sockaddr_un addr;
    if (n >= sizeof(addr.sun_path)) {
        return -ENAMETOOLONG;
    }
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) {
        return -errno;
    }
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    memcpy(addr.sun_path, path, n + 1);
    if (connect(fd, (const struct sockaddr *)&addr, sizeof(addr)) != 0) {
        if (errno != EINPROGRESS && errno != EAGAIN) {
            int saved = errno;
            close(fd);
            return -saved;
        }
    }
    return fd;
}

int32_t bc_linux_shutdown_write(int32_t fd) {
    if (fd < 0) {
        return 0;
    }
    if (shutdown((int)fd, SHUT_WR) != 0) {
        return -errno;
    }
    return 0;
}

int64_t bc_linux_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len) {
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

int64_t bc_linux_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len) {
    if (len == 0) {
        return 0;
    }
    ssize_t n = send((int)fd, buf, len, MSG_NOSIGNAL);
    if (n >= 0) {
        return (int64_t)n;
    }
    if (errno == ENOTSOCK) {
        n = write((int)fd, buf, len);
        if (n >= 0) {
            return (int64_t)n;
        }
    }
    if (errno == EAGAIN || errno == EWOULDBLOCK) {
        return -1;
    }
    if (errno == EINTR) {
        return -2;
    }
    return -1000 - (int64_t)errno;
}

int32_t bc_linux_close_fd(int32_t fd) {
    if (fd < 0) {
        return 0;
    }
    if (close((int)fd) != 0) {
        return -errno;
    }
    return 0;
}

int64_t bc_linux_free_pages_slot(uint64_t ptr_raw, uint64_t len) {
    if (ptr_raw == 0 || len == 0) {
        return 0;
    }
    void *ptr = (void *)(uintptr_t)ptr_raw;
    (void)madvise(ptr, (size_t)len, MADV_DONTNEED);
    (void)munmap(ptr, (size_t)len);
    return (int64_t)len;
}

int64_t bc_linux_alloc_pages_slot(uint32_t megabytes, uint8_t fill_byte, uint64_t *out_ptr, uint64_t *out_len) {
    if (out_ptr == NULL || out_len == NULL || megabytes == 0 || megabytes > 4096) {
        return -EINVAL;
    }
    *out_ptr = 0;
    *out_len = 0;
    size_t bytes = (size_t)megabytes * 1024u * 1024u;
    void *mem = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (mem == MAP_FAILED) {
        return -errno;
    }
    volatile uint8_t *p = (volatile uint8_t *)mem;
    for (size_t off = 0; off < bytes; off += 4096u) {
        uint8_t v = (uint8_t)(fill_byte ^ (uint8_t)((off >> 12) & 0xFFu));
        if (v == 0) {
            v = 0xA5u;
        }
        p[off] = v;
        p[off + 2048u] = (uint8_t)(v ^ 0x5Au);
    }
    *out_ptr = (uint64_t)(uintptr_t)mem;
    *out_len = (uint64_t)bytes;
    return (int64_t)bytes;
}

int64_t bc_linux_read_file(const char *path, uint8_t *buf, size_t cap) {
    if (path == NULL || buf == NULL || cap == 0) {
        return -EINVAL;
    }
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return -errno;
    }
    size_t total = 0;
    while (total < cap) {
        ssize_t n = read(fd, buf + total, cap - total);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            int saved = errno;
            close(fd);
            return -saved;
        }
        if (n == 0) {
            break;
        }
        total += (size_t)n;
    }
    close(fd);
    return (int64_t)total;
}

int32_t bc_linux_write_file(const char *path, const uint8_t *buf, size_t len) {
    if (path == NULL) {
        return -EINVAL;
    }
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (fd < 0) {
        return -errno;
    }
    size_t off = 0;
    while (off < len) {
        ssize_t n = write(fd, buf + off, len - off);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            int saved = errno;
            close(fd);
            return -saved;
        }
        if (n == 0) {
            break;
        }
        off += (size_t)n;
    }
    close(fd);
    return 0;
}

int32_t bc_linux_path_exists(const char *path) {
    if (path == NULL || path[0] == '\0') {
        return 0;
    }
    return access(path, F_OK) == 0 ? 1 : 0;
}

int32_t bc_linux_fstrim(const char *mount_path, uint64_t *trimmed_bytes_out) {
    if (trimmed_bytes_out != NULL) {
        *trimmed_bytes_out = 0;
    }
    if (mount_path == NULL || mount_path[0] == '\0') {
        return -EINVAL;
    }
    int fd = open(mount_path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return -errno;
    }
    struct bc_fstrim_range range;
    range.start = 0;
    range.len = UINT64_MAX;
    range.minlen = 0;
    int rc = 0;
    if (ioctl(fd, BC_FITRIM, &range) != 0) {
        rc = -errno;
    } else if (trimmed_bytes_out != NULL) {
        *trimmed_bytes_out = range.len;
    }
    close(fd);
    return rc;
}

int32_t bc_linux_spawn_shell_bg(const char *cmd, const char *log_path) {
    if (cmd == NULL || cmd[0] == '\0') {
        return -EINVAL;
    }
    pid_t pid = fork();
    if (pid < 0) {
        return -errno;
    }
    if (pid == 0) {
        (void)setsid();
        int dn = open("/dev/null", O_RDONLY);
        if (dn >= 0) {
            (void)dup2(dn, 0);
            if (dn > 2) close(dn);
        }
        if (log_path != NULL && log_path[0] != '\0') {
            int lf = open(log_path, O_WRONLY | O_CREAT | O_APPEND, 0644);
            if (lf >= 0) {
                (void)dup2(lf, 1);
                (void)dup2(lf, 2);
                if (lf > 2) close(lf);
            }
        }
        char *argv[] = { "/bin/sh", "-c", (char *)cmd, NULL };
        execve("/bin/sh", argv, BC_DEFAULT_ENVP);
        _exit(127);
    }
    return (int32_t)pid;
}

int32_t bc_linux_run_shell_wait(const char *cmd, uint32_t timeout_ms) {
    if (cmd == NULL || cmd[0] == '\0') {
        return -EINVAL;
    }
    pid_t pid = fork();
    if (pid < 0) {
        return -errno;
    }
    if (pid == 0) {
        char *argv[] = { "/bin/sh", "-c", (char *)cmd, NULL };
        execve("/bin/sh", argv, BC_DEFAULT_ENVP);
        _exit(127);
    }
    uint32_t waited = 0;
    for (;;) {
        int status = 0;
        pid_t got = waitpid(pid, &status, WNOHANG);
        if (got == pid) {
            if (WIFEXITED(status)) {
                return WEXITSTATUS(status);
            }
            return 128 + WTERMSIG(status);
        }
        if (got < 0) {
            return -errno;
        }
        if (timeout_ms > 0 && waited >= timeout_ms) {
            (void)kill(pid, SIGKILL);
            (void)waitpid(pid, &status, 0);
            return -ETIMEDOUT;
        }
        struct timespec ts = { .tv_sec = 0, .tv_nsec = 20000000L };
        (void)nanosleep(&ts, NULL);
        waited += 20u;
    }
}

int32_t bc_linux_open_pty_shell(int32_t *child_pid_out) {
    if (child_pid_out != NULL) {
        *child_pid_out = -1;
    }
    int master = open("/dev/ptmx", O_RDWR | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (master < 0) {
        return -errno;
    }
    int unlock = 0;
    if (ioctl(master, TIOCSPTLCK, &unlock) != 0) {
        int saved = errno;
        close(master);
        return -saved;
    }
    unsigned int ptn = 0;
    if (ioctl(master, TIOCGPTN, &ptn) != 0) {
        int saved = errno;
        close(master);
        return -saved;
    }
    char slave_path[64];
    snprintf(slave_path, sizeof(slave_path), "/dev/pts/%u", ptn);

    pid_t pid = fork();
    if (pid < 0) {
        int saved = errno;
        close(master);
        return -saved;
    }
    if (pid == 0) {
        close(master);
        (void)setsid();
        int slave = open(slave_path, O_RDWR);
        if (slave < 0) {
            _exit(126);
        }
        (void)ioctl(slave, TIOCSCTTY, 0);
        (void)dup2(slave, 0);
        (void)dup2(slave, 1);
        (void)dup2(slave, 2);
        if (slave > 2) {
            close(slave);
        }
        char *argv[] = { "-sh", NULL };
        execve("/bin/sh", argv, BC_DEFAULT_ENVP);
        _exit(127);
    }
    if (child_pid_out != NULL) {
        *child_pid_out = (int32_t)pid;
    }
    return master;
}

int32_t bc_linux_reap_one(int32_t *exit_code_out) {
    int status = 0;
    pid_t got = waitpid(-1, &status, WNOHANG);
    if (got <= 0) {
        return 0;
    }
    if (exit_code_out != NULL) {
        *exit_code_out = WIFEXITED(status) ? WEXITSTATUS(status) : -1;
    }
    return (int32_t)got;
}

int32_t bc_linux_kill_pid(int32_t pid, int32_t sig) {
    if (pid <= 1) {
        return -EINVAL;
    }
    if (kill((pid_t)pid, (int)sig) != 0) {
        return -errno;
    }
    return 0;
}

int64_t bc_linux_write_console(const uint8_t *buf, size_t len) {
    if (buf == NULL || len == 0) {
        return 0;
    }
    size_t written = 0;
    while (written < len) {
        ssize_t n = write(1, buf + written, len - written);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            return -errno;
        }
        if (n == 0) {
            break;
        }
        written += (size_t)n;
    }
    return (int64_t)written;
}

int32_t bc_linux_poweroff(void) {
    sync();
    if (reboot(LINUX_REBOOT_CMD_POWER_OFF) != 0) {
        return -errno;
    }
    return 0;
}
