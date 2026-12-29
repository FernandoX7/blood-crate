/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <libproc.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/proc.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#define BC_TD_PATH_MAX 1024

static void bc_td_set_nb_cloexec(int fd) {
    int fl = fcntl(fd, F_GETFL, 0);
    if (fl >= 0) (void)fcntl(fd, F_SETFL, fl | O_NONBLOCK);
    int fdfl = fcntl(fd, F_GETFD, 0);
    if (fdfl >= 0) (void)fcntl(fd, F_SETFD, fdfl | FD_CLOEXEC);
}

static int32_t bc_td_read_pid_file(const char *path) {
    FILE *fp = fopen(path, "r");
    if (fp == NULL) return -1;
    char buf[64];
    size_t n = fread(buf, 1, sizeof(buf) - 1, fp);
    fclose(fp);
    buf[n] = '\0';
    char *end = NULL;
    long v = strtol(buf, &end, 10);
    if (end == buf || v <= 1 || v > INT32_MAX) return -1;
    return (int32_t)v;
}

static int bc_td_pid_alive(int32_t pid) {
    if (pid <= 1) return 0;
    if (kill((pid_t)pid, 0) != 0) return errno == EPERM ? 1 : 0;
    struct proc_bsdinfo info;
    if (proc_pidinfo((int)pid, PROC_PIDTBSDINFO, 0, &info, (int)sizeof(info)) == (int)sizeof(info)) {
        if (info.pbi_status == SZOMB) return 0;
    }
    return 1;
}

static int bc_td_unix_connect(const char *sock_path, int timeout_ms) {
    if (sock_path == NULL || sock_path[0] == '\0') return -1;
    size_t plen = strlen(sock_path);
    struct sockaddr_un addr;
    if (plen >= sizeof(addr.sun_path)) return -1;
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    bc_td_set_nb_cloexec(fd);
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    memcpy(addr.sun_path, sock_path, plen + 1);
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0) return fd;
    if (errno != EINPROGRESS && errno != EAGAIN) {
        close(fd);
        return -1;
    }
    struct pollfd pfd = { .fd = fd, .events = POLLOUT, .revents = 0 };
    if (poll(&pfd, 1, timeout_ms) <= 0) {
        close(fd);
        return -1;
    }
    int so_err = 0;
    socklen_t slen = sizeof(so_err);
    if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &so_err, &slen) != 0 || so_err != 0) {
        close(fd);
        return -1;
    }
    return fd;
}

static void bc_td_send_daemon_stop(const char *sock_path) {
    int fd = bc_td_unix_connect(sock_path, 1500);
    if (fd < 0) return;
    static const char req[] =
        "POST /_bloodcrate/daemon/stop HTTP/1.1\r\n"
        "Host: localhost\r\n"
        "Connection: close\r\n"
        "Content-Length: 0\r\n\r\n";
    size_t sent = 0;
    size_t total = sizeof(req) - 1;
    while (sent < total) {
        ssize_t n = write(fd, req + sent, total - sent);
        if (n > 0) {
            sent += (size_t)n;
        } else if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            struct pollfd pfd = { .fd = fd, .events = POLLOUT, .revents = 0 };
            if (poll(&pfd, 1, 1000) <= 0) break;
        } else {
            break;
        }
    }
    char drain[512];
    for (int i = 0; i < 8; i++) {
        struct pollfd pfd = { .fd = fd, .events = POLLIN, .revents = 0 };
        if (poll(&pfd, 1, 250) <= 0) break;
        if (read(fd, drain, sizeof(drain)) <= 0) break;
    }
    close(fd);
}

/* Gracefully stops bloodcrate-daemon + bloodcrate-vmm before Sparkle swaps BloodCrate.app. */
void bc_updater_stop_daemon_and_vmm_bounded(const char *data_dir, int max_wait_ms) {
    if (data_dir == NULL || data_dir[0] == '\0') return;
    char sock_path[BC_TD_PATH_MAX];
    char daemon_pid_path[BC_TD_PATH_MAX];
    char vmm_pid_path[BC_TD_PATH_MAX];
    int n1 = snprintf(sock_path, sizeof(sock_path), "%s/run/docker.sock", data_dir);
    int n2 = snprintf(daemon_pid_path, sizeof(daemon_pid_path), "%s/run/daemon.pid", data_dir);
    int n3 = snprintf(vmm_pid_path, sizeof(vmm_pid_path), "%s/run/vmm.pid", data_dir);
    if (n1 <= 0 || n1 >= (int)sizeof(sock_path) ||
        n2 <= 0 || n2 >= (int)sizeof(daemon_pid_path) ||
        n3 <= 0 || n3 >= (int)sizeof(vmm_pid_path)) {
        return;
    }

    int32_t dpid = bc_td_read_pid_file(daemon_pid_path);
    int32_t vpid = bc_td_read_pid_file(vmm_pid_path);
    bc_td_send_daemon_stop(sock_path);

    int elapsed_ms = 0;
    int sent_term = 0;
    int soft_limit_ms = max_wait_ms > 2000 ? (max_wait_ms - 2000) : (max_wait_ms / 2);
    while (elapsed_ms < max_wait_ms) {
        int32_t cur_dpid = bc_td_read_pid_file(daemon_pid_path);
        int32_t cur_vpid = bc_td_read_pid_file(vmm_pid_path);
        if (cur_dpid > 1) dpid = cur_dpid;
        if (cur_vpid > 1) vpid = cur_vpid;

        int d_alive = bc_td_pid_alive(dpid);
        int v_alive = bc_td_pid_alive(vpid);
        int sock_up = 0;
        int probe_fd = bc_td_unix_connect(sock_path, 100);
        if (probe_fd >= 0) {
            close(probe_fd);
            sock_up = 1;
        }
        if (!d_alive && !v_alive && !sock_up) break;

        if (!sent_term && elapsed_ms >= soft_limit_ms) {
            sent_term = 1;
            if (d_alive) (void)kill((pid_t)dpid, SIGTERM);
            if (v_alive) (void)kill((pid_t)vpid, SIGTERM);
        }
        struct timespec ts = { .tv_sec = 0, .tv_nsec = 50000000L };
        nanosleep(&ts, NULL);
        elapsed_ms += 50;
    }
}
