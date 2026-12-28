/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <libproc.h>
#include <malloc/malloc.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include "sys_darwin.h"

extern char **environ;

int32_t bc_darwin_getpid(void) {
    return (int32_t)getpid();
}

int64_t bc_darwin_phys_footprint(int32_t pid) {
    pid_t target = (pid <= 0) ? getpid() : (pid_t)pid;
    struct rusage_info_v4 ri;
    if (proc_pid_rusage(target, RUSAGE_INFO_V4, (rusage_info_t *)&ri) != 0) {
        return -(int64_t)errno;
    }
    return (int64_t)ri.ri_phys_footprint;
}

void bc_darwin_relieve_malloc_pressure(void) {
    (void)malloc_zone_pressure_relief(NULL, 0);
}

int64_t bc_darwin_fd_read_nonblock(int32_t fd, uint8_t *buf, size_t len) {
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

int64_t bc_darwin_fd_write_nonblock(int32_t fd, const uint8_t *buf, size_t len) {
    if (len == 0) {
        return 0;
    }
    ssize_t n = write((int)fd, buf, len);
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

int32_t bc_darwin_set_nonblocking(int32_t fd) {
    int flags = fcntl((int)fd, F_GETFL, 0);
    if (flags < 0) {
        return -errno;
    }
    if (fcntl((int)fd, F_SETFL, flags | O_NONBLOCK) < 0) {
        return -errno;
    }
    int fdflags = fcntl((int)fd, F_GETFD, 0);
    if (fdflags >= 0) {
        (void)fcntl((int)fd, F_SETFD, fdflags | FD_CLOEXEC);
    }
    int one = 1;
    if (setsockopt((int)fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one)) != 0) {
#ifdef F_SETNOSIGPIPE
        (void)fcntl((int)fd, F_SETNOSIGPIPE, 1);
#endif
    }
    return 0;
}

int32_t bc_darwin_close_fd(int32_t fd) {
    if (fd < 0) {
        return 0;
    }
    if (close((int)fd) != 0) {
        return -errno;
    }
    return 0;
}

int32_t bc_darwin_send_fd(int32_t sock_fd, int32_t fd_to_send, const uint8_t *meta, size_t meta_len) {
    uint8_t fallback = 0x56u;
    struct iovec iov;
    if (meta != NULL && meta_len > 0) {
        iov.iov_base = (void *)meta;
        iov.iov_len = meta_len;
    } else {
        iov.iov_base = &fallback;
        iov.iov_len = 1;
    }

    struct msghdr msg;
    memset(&msg, 0, sizeof(msg));
    msg.msg_iov = &iov;
    msg.msg_iovlen = 1;

    union {
        struct cmsghdr align;
        char buf[CMSG_SPACE(sizeof(int))];
    } cmsg_buf;
    memset(&cmsg_buf, 0, sizeof(cmsg_buf));

    if (fd_to_send >= 0) {
        msg.msg_control = cmsg_buf.buf;
        msg.msg_controllen = sizeof(cmsg_buf.buf);
        struct cmsghdr *cmsg = CMSG_FIRSTHDR(&msg);
        cmsg->cmsg_level = SOL_SOCKET;
        cmsg->cmsg_type = SCM_RIGHTS;
        cmsg->cmsg_len = CMSG_LEN(sizeof(int));
        int raw = (int)fd_to_send;
        memcpy(CMSG_DATA(cmsg), &raw, sizeof(int));
    }

    int retries = 0;
    for (;;) {
        ssize_t n = sendmsg((int)sock_fd, &msg, 0);
        if (n >= 0) {
            return 0;
        }
        if (errno == EINTR) {
            continue;
        }
        if ((errno == EAGAIN || errno == EWOULDBLOCK) && retries < 20) {
            struct pollfd pfd = { .fd = (int)sock_fd, .events = POLLOUT, .revents = 0 };
            (void)poll(&pfd, 1, 50);
            retries++;
            continue;
        }
        return -errno;
    }
}

int64_t bc_darwin_recv_fd(int32_t sock_fd, uint8_t *meta, size_t meta_cap, int32_t *out_fd) {
    if (out_fd != NULL) {
        *out_fd = -1;
    }
    uint8_t fallback = 0;
    struct iovec iov;
    if (meta != NULL && meta_cap > 0) {
        iov.iov_base = (void *)meta;
        iov.iov_len = meta_cap;
    } else {
        iov.iov_base = &fallback;
        iov.iov_len = 1;
    }

    union {
        struct cmsghdr align;
        char buf[CMSG_SPACE(sizeof(int) * 4)];
    } cmsg_buf;
    memset(&cmsg_buf, 0, sizeof(cmsg_buf));

    struct msghdr msg;
    memset(&msg, 0, sizeof(msg));
    msg.msg_iov = &iov;
    msg.msg_iovlen = 1;
    msg.msg_control = cmsg_buf.buf;
    msg.msg_controllen = sizeof(cmsg_buf.buf);

    ssize_t n = recvmsg((int)sock_fd, &msg, 0);
    if (n < 0) {
        if (errno == EAGAIN || errno == EWOULDBLOCK) {
            return -1;
        }
        if (errno == EINTR) {
            return -2;
        }
        return -1000 - (int64_t)errno;
    }

    int received = -1;
    for (struct cmsghdr *cmsg = CMSG_FIRSTHDR(&msg); cmsg != NULL; cmsg = CMSG_NXTHDR(&msg, cmsg)) {
        if (cmsg->cmsg_level == SOL_SOCKET && cmsg->cmsg_type == SCM_RIGHTS) {
            size_t data_len = cmsg->cmsg_len - CMSG_LEN(0);
            size_t count = data_len / sizeof(int);
            const int *fds = (const int *)CMSG_DATA(cmsg);
            for (size_t i = 0; i < count; i++) {
                if (received < 0 && fds[i] >= 0) {
                    received = fds[i];
                } else if (fds[i] >= 0) {
                    close(fds[i]);
                }
            }
        }
    }
    if (received >= 0) {
        (void)bc_darwin_set_nonblocking(received);
        if (out_fd != NULL) {
            *out_fd = (int32_t)received;
        } else {
            close(received);
        }
    }
    return (int64_t)n;
}

int32_t bc_darwin_create_sparse_file(const char *path, uint64_t size_bytes) {
    if (path == NULL || path[0] == '\0' || size_bytes == 0 || (size_bytes % 512u) != 0) {
        return -EINVAL;
    }
    int fd = open(path, O_RDWR | O_CREAT | O_CLOEXEC, 0644);
    if (fd < 0) {
        return -errno;
    }
    int rc = 0;
    if (ftruncate(fd, (off_t)size_bytes) != 0) {
        rc = -errno;
    }
    close(fd);
    return rc;
}

int32_t bc_darwin_open_log_append(const char *path) {
    if (path == NULL || path[0] == '\0') {
        return -EINVAL;
    }
    int fd = open(path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
    if (fd < 0) {
        return -errno;
    }
    return (int32_t)fd;
}

static int32_t bc_spawn_detached_impl(
    const char *exe,
    const uint8_t *argv_nul,
    size_t argv_len,
    const char *log_path,
    int compact_heap
) {
    if (exe == NULL || exe[0] == '\0') {
        return -EINVAL;
    }
    char *copy = NULL;
    char *argv[128];
    size_t argc = 0;
    argv[argc++] = (char *)exe;

    if (argv_nul != NULL && argv_len > 0) {
        copy = (char *)malloc(argv_len + 1);
        if (copy == NULL) {
            return -ENOMEM;
        }
        memcpy(copy, argv_nul, argv_len);
        copy[argv_len] = '\0';
        size_t pos = 0;
        while (pos < argv_len && argc < 127) {
            argv[argc++] = copy + pos;
            size_t slen = strlen(copy + pos);
            pos += slen + 1;
        }
    }
    argv[argc] = NULL;

    posix_spawn_file_actions_t actions;
    if (posix_spawn_file_actions_init(&actions) != 0) {
        free(copy);
        return -ENOMEM;
    }
    (void)posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
    if (log_path != NULL && log_path[0] != '\0') {
        (void)posix_spawn_file_actions_addopen(
            &actions,
            STDOUT_FILENO,
            log_path,
            O_WRONLY | O_CREAT | O_APPEND,
            0644
        );
        (void)posix_spawn_file_actions_adddup2(&actions, STDOUT_FILENO, STDERR_FILENO);
    } else {
        (void)posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, "/dev/null", O_WRONLY, 0);
        (void)posix_spawn_file_actions_adddup2(&actions, STDOUT_FILENO, STDERR_FILENO);
    }

    posix_spawnattr_t attr;
    if (posix_spawnattr_init(&attr) != 0) {
        posix_spawn_file_actions_destroy(&actions);
        free(copy);
        return -ENOMEM;
    }
    short flags = 0;
#ifdef POSIX_SPAWN_SETSID
    flags |= POSIX_SPAWN_SETSID;
#endif
#ifdef POSIX_SPAWN_CLOEXEC_DEFAULT
    flags |= POSIX_SPAWN_CLOEXEC_DEFAULT;
#endif
    if (flags != 0) {
        (void)posix_spawnattr_setflags(&attr, flags);
    }

    char **child_envp = NULL;
    char *const *eff_envp = environ;
    if (compact_heap) {
        size_t n_env = 0;
        int has_compact = 0;
        if (environ != NULL) {
            while (environ[n_env] != NULL) {
                if (strncmp(environ[n_env], "MallocSpaceEfficient=", 21) == 0) {
                    has_compact = 1;
                }
                n_env++;
            }
        }
        if (!has_compact) {
            child_envp = (char **)malloc((n_env + 2u) * sizeof(char *));
            if (child_envp != NULL) {
                for (size_t i = 0; i < n_env; i++) {
                    child_envp[i] = environ[i];
                }
                child_envp[n_env] = "MallocSpaceEfficient=1";
                child_envp[n_env + 1u] = NULL;
                eff_envp = child_envp;
            }
        }
    }

    pid_t child = -1;
    int rc = posix_spawn(&child, exe, &actions, &attr, argv, eff_envp);
    free(child_envp);
    posix_spawnattr_destroy(&attr);
    posix_spawn_file_actions_destroy(&actions);
    free(copy);
    if (rc != 0) {
        return -rc;
    }
    return (int32_t)child;
}

int32_t bc_darwin_spawn_detached(
    const char *exe,
    const uint8_t *argv_nul,
    size_t argv_len,
    const char *log_path
) {
    return bc_spawn_detached_impl(exe, argv_nul, argv_len, log_path, 0);
}

int32_t bc_darwin_spawn_detached_compact(
    const char *exe,
    const uint8_t *argv_nul,
    size_t argv_len,
    const char *log_path
) {
    return bc_spawn_detached_impl(exe, argv_nul, argv_len, log_path, 1);
}

int32_t bc_darwin_waitpid_nonblock(int32_t pid) {
    if (pid <= 0) {
        return -EINVAL;
    }
    int status = 0;
    pid_t got = waitpid((pid_t)pid, &status, WNOHANG);
    if (got == 0) {
        return 0;
    }
    if (got == (pid_t)pid) {
        return 1;
    }
    return -errno;
}

int32_t bc_darwin_waitpid_exit(int32_t pid, int32_t *exit_code_out) {
    if (exit_code_out != NULL) {
        *exit_code_out = -1;
    }
    if (pid <= 0) {
        return -EINVAL;
    }
    int status = 0;
    pid_t got = waitpid((pid_t)pid, &status, WNOHANG);
    if (got == 0) {
        return 0;
    }
    if (got == (pid_t)pid) {
        int code = 1;
        if (WIFEXITED(status)) {
            code = WEXITSTATUS(status);
        } else if (WIFSIGNALED(status)) {
            code = 128 + WTERMSIG(status);
        }
        if (exit_code_out != NULL) {
            *exit_code_out = (int32_t)code;
        }
        return 1;
    }
    return -errno;
}

int32_t bc_darwin_kill_pgrp(int32_t pgid, int32_t sig) {
    if (pgid <= 1 || sig < 0 || sig > 31) {
        return -EINVAL;
    }
    if (kill(-(pid_t)pgid, (int)sig) == 0) {
        return 0;
    }
    return -errno;
}

int32_t bc_darwin_pid_alive(int32_t pid) {
    if (pid <= 0) {
        return 0;
    }
    if (kill((pid_t)pid, 0) == 0) {
        return 1;
    }
    return (errno == EPERM) ? 1 : 0;
}

int32_t bc_darwin_symlink(const char *target, const char *link_path) {
    if (target == NULL || link_path == NULL || target[0] == '\0' || link_path[0] == '\0') {
        return -EINVAL;
    }
    (void)unlink(link_path);
    if (symlink(target, link_path) != 0) {
        return -errno;
    }
    return 0;
}
