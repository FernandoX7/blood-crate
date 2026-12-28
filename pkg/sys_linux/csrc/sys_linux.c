/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <linux/vm_sockets.h>
#include <unistd.h>

#include "sys_linux.h"

static void *g_alloc_ptr = NULL;
static size_t g_alloc_len = 0;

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
    if (listen(fd, backlog > 0 ? backlog : 16) != 0) {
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

int64_t bc_linux_free_pages(void) {
    if (g_alloc_ptr == NULL || g_alloc_len == 0) {
        return 0;
    }
    size_t freed = g_alloc_len;
    (void)madvise(g_alloc_ptr, freed, MADV_DONTNEED);
    (void)munmap(g_alloc_ptr, freed);
    g_alloc_ptr = NULL;
    g_alloc_len = 0;
    return (int64_t)freed;
}

int64_t bc_linux_alloc_pages(uint32_t megabytes, uint8_t fill_byte) {
    if (megabytes == 0 || megabytes > 4096) {
        return -EINVAL;
    }
    (void)bc_linux_free_pages();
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
    g_alloc_ptr = mem;
    g_alloc_len = bytes;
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
