/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <dispatch/dispatch.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <termios.h>
#include <unistd.h>

#include "sys_darwin.h"

#define BC_TTY_SLOTS 16

struct bc_tty_slot {
    int valid;
    int fd;
    struct termios saved;
};

static pthread_mutex_t g_tty_mu = PTHREAD_MUTEX_INITIALIZER;
static struct bc_tty_slot g_tty_slots[BC_TTY_SLOTS];

static pthread_mutex_t g_winch_mu = PTHREAD_MUTEX_INITIALIZER;
static _Atomic int g_winch_write_fd = -1;
static int g_winch_read_fd = -1;
static int g_winch_installed = 0;
static struct sigaction g_prev_winch_sa;

static pthread_mutex_t g_mp_mu = PTHREAD_MUTEX_INITIALIZER;
static dispatch_source_t g_mp_source = NULL;
static _Atomic int32_t g_mp_level = 0;

int32_t bc_darwin_isatty(int32_t fd) {
    return isatty((int)fd) ? 1 : 0;
}

int32_t bc_darwin_fd_is_reg(int32_t fd) {
    if (fd < 0) return 0;
    struct stat st;
    if (fstat((int)fd, &st) != 0) return 0;
    return S_ISREG(st.st_mode) ? 1 : 0;
}

int32_t bc_darwin_tty_set_raw(int32_t fd) {
    if (!isatty((int)fd)) {
        return -ENOTTY;
    }

    pthread_mutex_lock(&g_tty_mu);
    struct termios orig;
    if (tcgetattr((int)fd, &orig) != 0) {
        int saved_err = errno;
        pthread_mutex_unlock(&g_tty_mu);
        return -saved_err;
    }
    int slot = -1;
    int already_saved = 0;
    for (int i = 0; i < BC_TTY_SLOTS; i++) {
        if (g_tty_slots[i].valid && g_tty_slots[i].fd == (int)fd) {
            slot = i;
            already_saved = 1;
            break;
        }
        if (!g_tty_slots[i].valid && slot < 0) {
            slot = i;
        }
    }
    if (slot < 0) {
        pthread_mutex_unlock(&g_tty_mu);
        return -ENOSPC;
    }
    if (!already_saved) {
        g_tty_slots[slot].valid = 1;
        g_tty_slots[slot].fd = (int)fd;
        g_tty_slots[slot].saved = orig;
    }

    struct termios raw = orig;
    cfmakeraw(&raw);
    if (tcsetattr((int)fd, TCSANOW, &raw) != 0) {
        int saved_err = errno;
        if (!already_saved) {
            g_tty_slots[slot].valid = 0;
        }
        pthread_mutex_unlock(&g_tty_mu);
        return -saved_err;
    }
    pthread_mutex_unlock(&g_tty_mu);
    return 0;
}

int32_t bc_darwin_tty_restore(int32_t fd) {
    pthread_mutex_lock(&g_tty_mu);
    struct termios saved;
    int found = 0;
    for (int i = 0; i < BC_TTY_SLOTS; i++) {
        if (g_tty_slots[i].valid && g_tty_slots[i].fd == (int)fd) {
            saved = g_tty_slots[i].saved;
            g_tty_slots[i].valid = 0;
            found = 1;
            break;
        }
    }
    if (!found || !isatty((int)fd)) {
        pthread_mutex_unlock(&g_tty_mu);
        return 0;
    }
    int rc = 0;
    if (tcsetattr((int)fd, TCSANOW, &saved) != 0) {
        rc = -errno;
    }
    pthread_mutex_unlock(&g_tty_mu);
    return rc;
}

int32_t bc_darwin_tty_get_winsize(int32_t fd, uint16_t *rows_out, uint16_t *cols_out) {
    if (rows_out != NULL) {
        *rows_out = 0;
    }
    if (cols_out != NULL) {
        *cols_out = 0;
    }
    struct winsize ws;
    memset(&ws, 0, sizeof(ws));
    if (ioctl((int)fd, TIOCGWINSZ, &ws) != 0) {
        return -errno;
    }
    if (rows_out != NULL) {
        *rows_out = (uint16_t)ws.ws_row;
    }
    if (cols_out != NULL) {
        *cols_out = (uint16_t)ws.ws_col;
    }
    return 0;
}

static void bc_winch_handler(int sig) {
    (void)sig;
    int saved_errno = errno;
    int wfd = atomic_load_explicit(&g_winch_write_fd, memory_order_relaxed);
    if (wfd >= 0) {
        uint8_t byte = 1u;
        ssize_t unused = write(wfd, &byte, 1);
        (void)unused;
    }
    errno = saved_errno;
}

static void bc_set_pipe_nonblock_cloexec(int fd) {
    int fl = fcntl(fd, F_GETFL, 0);
    if (fl >= 0) {
        (void)fcntl(fd, F_SETFL, fl | O_NONBLOCK);
    }
    int fdfl = fcntl(fd, F_GETFD, 0);
    if (fdfl >= 0) {
        (void)fcntl(fd, F_SETFD, fdfl | FD_CLOEXEC);
    }
}

int32_t bc_darwin_winch_watch_open(void) {
    pthread_mutex_lock(&g_winch_mu);
    if (g_winch_installed) {
        pthread_mutex_unlock(&g_winch_mu);
        return -EBUSY;
    }
    int fds[2] = { -1, -1 };
    if (pipe(fds) != 0) {
        int err = errno;
        pthread_mutex_unlock(&g_winch_mu);
        return -err;
    }
    bc_set_pipe_nonblock_cloexec(fds[0]);
    bc_set_pipe_nonblock_cloexec(fds[1]);
    atomic_store_explicit(&g_winch_write_fd, fds[1], memory_order_release);

    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = bc_winch_handler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = SA_RESTART;
    if (sigaction(SIGWINCH, &sa, &g_prev_winch_sa) != 0) {
        int err = errno;
        atomic_store_explicit(&g_winch_write_fd, -1, memory_order_release);
        close(fds[0]);
        close(fds[1]);
        pthread_mutex_unlock(&g_winch_mu);
        return -err;
    }
    g_winch_read_fd = fds[0];
    g_winch_installed = 1;
    pthread_mutex_unlock(&g_winch_mu);
    return (int32_t)fds[0];
}

void bc_darwin_winch_watch_close(int32_t read_fd) {
    pthread_mutex_lock(&g_winch_mu);
    if (g_winch_installed && g_winch_read_fd == (int)read_fd) {
        (void)sigaction(SIGWINCH, &g_prev_winch_sa, NULL);
        int wfd = atomic_exchange_explicit(&g_winch_write_fd, -1, memory_order_acq_rel);
        if (wfd >= 0) {
            close(wfd);
        }
        if (g_winch_read_fd >= 0) {
            close(g_winch_read_fd);
            g_winch_read_fd = -1;
        }
        g_winch_installed = 0;
    } else if (read_fd >= 0) {
        close((int)read_fd);
    }
    pthread_mutex_unlock(&g_winch_mu);
}

int32_t bc_darwin_mempressure_start(void) {
    pthread_mutex_lock(&g_mp_mu);
    if (g_mp_source != NULL) {
        pthread_mutex_unlock(&g_mp_mu);
        return 0;
    }
    dispatch_queue_t q = dispatch_get_global_queue(QOS_CLASS_UTILITY, 0);
    unsigned long mask = DISPATCH_MEMORYPRESSURE_NORMAL
        | DISPATCH_MEMORYPRESSURE_WARN
        | DISPATCH_MEMORYPRESSURE_CRITICAL;
    dispatch_source_t src = dispatch_source_create(DISPATCH_SOURCE_TYPE_MEMORYPRESSURE, 0, mask, q);
    if (src == NULL) {
        pthread_mutex_unlock(&g_mp_mu);
        return -ENOMEM;
    }
    atomic_store_explicit(&g_mp_level, 0, memory_order_release);
    dispatch_source_set_event_handler(src, ^{
        unsigned long data = dispatch_source_get_data(src);
        int32_t level = 0;
        if ((data & DISPATCH_MEMORYPRESSURE_CRITICAL) != 0) {
            level = 2;
        } else if ((data & DISPATCH_MEMORYPRESSURE_WARN) != 0) {
            level = 1;
        }
        atomic_store_explicit(&g_mp_level, level, memory_order_release);
    });
    g_mp_source = src;
    dispatch_resume(src);
    pthread_mutex_unlock(&g_mp_mu);
    return 0;
}

int32_t bc_darwin_mempressure_level(void) {
    return atomic_load_explicit(&g_mp_level, memory_order_acquire);
}

void bc_darwin_mempressure_stop(void) {
    pthread_mutex_lock(&g_mp_mu);
    if (g_mp_source != NULL) {
        dispatch_source_t src = g_mp_source;
        g_mp_source = NULL;
        dispatch_source_cancel(src);
        dispatch_release(src);
    }
    atomic_store_explicit(&g_mp_level, 0, memory_order_release);
    pthread_mutex_unlock(&g_mp_mu);
}
