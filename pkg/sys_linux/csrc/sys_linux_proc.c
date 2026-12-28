/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <termios.h>
#include <linux/reboot.h>
#include <time.h>
#include <unistd.h>

#include "sys_linux.h"

static char *const BC_DEFAULT_ENVP[] = {
    "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME=/root",
    "TERM=xterm-256color",
    NULL
};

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

int32_t bc_linux_pty_set_winsize(int32_t master_fd, uint16_t rows, uint16_t cols) {
    if (master_fd < 0 || rows == 0 || cols == 0) {
        return -EINVAL;
    }
    struct winsize ws;
    memset(&ws, 0, sizeof(ws));
    ws.ws_row = rows;
    ws.ws_col = cols;
    if (ioctl((int)master_fd, TIOCSWINSZ, &ws) != 0) {
        return -errno;
    }
    return 0;
}

int32_t bc_linux_tcp_connect_nonblock(uint8_t family, uint32_t ipv4_be, uint16_t port) {
    if (port == 0) {
        return -EINVAL;
    }
    if (family == 6u) {
        int fd = socket(AF_INET6, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
        if (fd < 0) {
            return -errno;
        }
        int one = 1;
        (void)setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
        struct sockaddr_in6 addr6;
        memset(&addr6, 0, sizeof(addr6));
        addr6.sin6_family = AF_INET6;
        addr6.sin6_addr = in6addr_loopback;
        addr6.sin6_port = htons(port);
        if (connect(fd, (const struct sockaddr *)&addr6, sizeof(addr6)) != 0) {
            if (errno != EINPROGRESS && errno != EAGAIN) {
                int saved = errno;
                close(fd);
                return -saved;
            }
        }
        return fd;
    }
    int fd = socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) {
        return -errno;
    }
    int one = 1;
    (void)setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    struct sockaddr_in addr4;
    memset(&addr4, 0, sizeof(addr4));
    addr4.sin_family = AF_INET;
    addr4.sin_addr.s_addr = htonl(ipv4_be);
    addr4.sin_port = htons(port);
    if (connect(fd, (const struct sockaddr *)&addr4, sizeof(addr4)) != 0) {
        if (errno != EINPROGRESS && errno != EAGAIN) {
            int saved = errno;
            close(fd);
            return -saved;
        }
    }
    return fd;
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
    (void)mount(NULL, "/", NULL, MS_REMOUNT | MS_RDONLY, NULL);
    sync();
    if (reboot(LINUX_REBOOT_CMD_POWER_OFF) != 0) {
        return -errno;
    }
    return 0;
}
