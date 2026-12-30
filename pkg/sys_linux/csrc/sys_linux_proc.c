/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <linux/reboot.h>
#include <time.h>
#include <unistd.h>

#include "sys_linux.h"

static void bc_apply_base_env(void) {
    (void)setenv("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", 1);
    (void)setenv("HOME", "/root", 1);
    (void)setenv("TERM", "xterm-256color", 1);
    (void)setenv("SSH_AUTH_SOCK", "/run/bloodcrate-ssh-agent.sock", 1);
    uint8_t tz[64];
    int64_t n = bc_linux_read_file("/run/bloodcrate-tz", tz, sizeof(tz) - 1u);
    if (n > 0) {
        size_t len = (size_t)n;
        while (len > 0 && (tz[len - 1u] == '\n' || tz[len - 1u] == '\r' || tz[len - 1u] == ' ')) len--;
        tz[len] = '\0';
        if (len > 0) (void)setenv("TZ", (const char *)tz, 1);
    }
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
        bc_apply_base_env();
        char *argv[] = { "/bin/sh", "-c", (char *)cmd, NULL };
        execv("/bin/sh", argv);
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
        bc_apply_base_env();
        char *argv[] = { "/bin/sh", "-c", (char *)cmd, NULL };
        execv("/bin/sh", argv);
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
        bc_apply_base_env();
        char *argv[] = { "-sh", NULL };
        execv("/bin/sh", argv);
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

int64_t bc_linux_list_netns_pids(uint8_t *buf, size_t cap) {
    if (buf == NULL || cap == 0) {
        return 0;
    }
    struct stat root_st;
    if (stat("/proc/1/ns/net", &root_st) != 0) {
        return 0;
    }
    DIR *dir = opendir("/proc");
    if (dir == NULL) {
        return 0;
    }
    dev_t seen_dev[64];
    ino_t seen_ino[64];
    size_t seen_n = 0;
    size_t pos = 0;

    struct dirent *ent = NULL;
    while ((ent = readdir(dir)) != NULL && seen_n < 64) {
        const char *name = ent->d_name;
        if (name[0] < '1' || name[0] > '9') {
            continue;
        }
        int all_digits = 1;
        for (size_t i = 0; name[i] != '\0'; i++) {
            if (name[i] < '0' || name[i] > '9') {
                all_digits = 0;
                break;
            }
        }
        if (!all_digits) {
            continue;
        }
        char ns_path[64];
        int pn = snprintf(ns_path, sizeof(ns_path), "/proc/%s/ns/net", name);
        if (pn <= 0 || (size_t)pn >= sizeof(ns_path)) {
            continue;
        }
        struct stat st;
        if (stat(ns_path, &st) != 0) {
            continue;
        }
        if (st.st_dev == root_st.st_dev && st.st_ino == root_st.st_ino) {
            continue;
        }
        int dup = 0;
        for (size_t k = 0; k < seen_n; k++) {
            if (seen_dev[k] == st.st_dev && seen_ino[k] == st.st_ino) {
                dup = 1;
                break;
            }
        }
        if (dup) {
            continue;
        }
        size_t nlen = strlen(name);
        if (pos + nlen + 1u > cap) {
            break;
        }
        memcpy(buf + pos, name, nlen);
        pos += nlen;
        buf[pos++] = (uint8_t)'\n';
        seen_dev[seen_n] = st.st_dev;
        seen_ino[seen_n] = st.st_ino;
        seen_n++;
    }
    closedir(dir);
    return (int64_t)pos;
}

int32_t bc_linux_reap_one(int32_t *exit_code_out) {
    int status = 0;
    pid_t got = waitpid(-1, &status, WNOHANG);
    if (got <= 0) {
        return 0;
    }
    if (exit_code_out != NULL) {
        if (WIFEXITED(status)) {
            *exit_code_out = WEXITSTATUS(status);
        } else if (WIFSIGNALED(status)) {
            *exit_code_out = 128 + WTERMSIG(status);
        } else {
            *exit_code_out = -1;
        }
    }
    return (int32_t)got;
}

static void bc_set_fd_nb_cloexec(int fd) {
    int fl = fcntl(fd, F_GETFL, 0);
    if (fl >= 0) (void)fcntl(fd, F_SETFL, fl | O_NONBLOCK);
    int dfl = fcntl(fd, F_GETFD, 0);
    if (dfl >= 0) (void)fcntl(fd, F_SETFD, dfl | FD_CLOEXEC);
}

static void bc_child_exec_with_env(
    char **argv,
    char **extra_env,
    size_t extra_envc,
    const char *cwd
) {
    if (cwd != NULL && cwd[0] != '\0') (void)chdir(cwd);
    bc_apply_base_env();
    for (size_t k = 0; k < extra_envc; k++) {
        char *eq = strchr(extra_env[k], '=');
        if (eq != NULL && eq != extra_env[k]) {
            *eq = '\0';
            (void)setenv(extra_env[k], eq + 1, 1);
        }
    }
    execvp(argv[0], argv);
    _exit(127);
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
    if (stdin_fd_out != NULL) *stdin_fd_out = -1;
    if (stdout_fd_out != NULL) *stdout_fd_out = -1;
    if (stderr_fd_out != NULL) *stderr_fd_out = -1;
    if (child_pid_out != NULL) *child_pid_out = -1;
    if (argv_nul == NULL || argv_len == 0) return -EINVAL;

    char *argv_copy = (char *)malloc(argv_len + 1u);
    if (argv_copy == NULL) return -ENOMEM;
    memcpy(argv_copy, argv_nul, argv_len);
    argv_copy[argv_len] = '\0';

    char *argv[128];
    size_t argc = 0;
    size_t pos = 0;
    for (; pos < argv_len && argc < 127u; pos += strlen(argv_copy + pos) + 1u) {
        argv[argc++] = argv_copy + pos;
    }
    argv[argc] = NULL;
    if (pos < argv_len) { free(argv_copy); return -E2BIG; }
    if (argc == 0 || argv[0][0] == '\0') { free(argv_copy); return -EINVAL; }

    char *env_copy = NULL;
    char *extra_env[64];
    size_t extra_envc = 0;
    if (env_nul != NULL && env_len > 0) {
        env_copy = (char *)malloc(env_len + 1u);
        if (env_copy == NULL) { free(argv_copy); return -ENOMEM; }
        memcpy(env_copy, env_nul, env_len);
        env_copy[env_len] = '\0';
        for (size_t ep = 0; ep < env_len; ep += strlen(env_copy + ep) + 1u) {
            if (env_copy[ep] != '\0') {
                if (extra_envc >= 63u) { free(argv_copy); free(env_copy); return -E2BIG; }
                extra_env[extra_envc++] = env_copy + ep;
            }
        }
    }

    if (use_tty != 0) {
        int master = open("/dev/ptmx", O_RDWR | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
        if (master < 0) {
            int saved = errno; free(argv_copy); free(env_copy); return -saved;
        }
        int unlock = 0;
        unsigned int ptn = 0;
        if (ioctl(master, TIOCSPTLCK, &unlock) != 0 || ioctl(master, TIOCGPTN, &ptn) != 0) {
            int saved = errno; close(master); free(argv_copy); free(env_copy); return -saved;
        }
        if (rows > 0 && cols > 0) (void)bc_linux_pty_set_winsize(master, rows, cols);
        char slave_path[64];
        snprintf(slave_path, sizeof(slave_path), "/dev/pts/%u", ptn);

        pid_t pid = fork();
        if (pid < 0) {
            int saved = errno; close(master); free(argv_copy); free(env_copy); return -saved;
        }
        if (pid == 0) {
            close(master);
            (void)setsid();
            int slave = open(slave_path, O_RDWR);
            if (slave < 0) _exit(126);
            (void)ioctl(slave, TIOCSCTTY, 0);
            (void)dup2(slave, 0); (void)dup2(slave, 1); (void)dup2(slave, 2);
            if (slave > 2) close(slave);
            bc_child_exec_with_env(argv, extra_env, extra_envc, cwd);
        }
        free(argv_copy); free(env_copy);
        if (stdin_fd_out != NULL) *stdin_fd_out = master;
        if (stdout_fd_out != NULL) *stdout_fd_out = master;
        if (child_pid_out != NULL) *child_pid_out = (int32_t)pid;
        return 0;
    }

    int in_p[2] = { -1, -1 }, out_p[2] = { -1, -1 }, err_p[2] = { -1, -1 };
    if (pipe(in_p) != 0 || pipe(out_p) != 0 || pipe(err_p) != 0) {
        int saved = errno;
        if (in_p[0] >= 0) { close(in_p[0]); close(in_p[1]); }
        if (out_p[0] >= 0) { close(out_p[0]); close(out_p[1]); }
        if (err_p[0] >= 0) { close(err_p[0]); close(err_p[1]); }
        free(argv_copy); free(env_copy); return -saved;
    }
    bc_set_fd_nb_cloexec(in_p[1]);
    bc_set_fd_nb_cloexec(out_p[0]);
    bc_set_fd_nb_cloexec(err_p[0]);

    pid_t pid = fork();
    if (pid < 0) {
        int saved = errno;
        close(in_p[0]); close(in_p[1]); close(out_p[0]); close(out_p[1]); close(err_p[0]); close(err_p[1]);
        free(argv_copy); free(env_copy); return -saved;
    }
    if (pid == 0) {
        close(in_p[1]); close(out_p[0]); close(err_p[0]);
        (void)dup2(in_p[0], 0); (void)dup2(out_p[1], 1); (void)dup2(err_p[1], 2);
        if (in_p[0] > 2) close(in_p[0]);
        if (out_p[1] > 2) close(out_p[1]);
        if (err_p[1] > 2) close(err_p[1]);
        bc_child_exec_with_env(argv, extra_env, extra_envc, cwd);
    }
    close(in_p[0]); close(out_p[1]); close(err_p[1]);
    free(argv_copy); free(env_copy);
    if (stdin_fd_out != NULL) *stdin_fd_out = in_p[1];
    if (stdout_fd_out != NULL) *stdout_fd_out = out_p[0];
    if (stderr_fd_out != NULL) *stderr_fd_out = err_p[0];
    if (child_pid_out != NULL) *child_pid_out = (int32_t)pid;
    return 0;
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
