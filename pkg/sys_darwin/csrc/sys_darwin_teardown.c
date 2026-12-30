/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <dirent.h>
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
#define BC_TD_MAX_PIDS 64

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

static int bc_td_pid_alive_as(int32_t pid, const char *expected_exe) {
    if (pid <= 1 || expected_exe == NULL) return 0;
    if (kill((pid_t)pid, 0) != 0) return 0;
    struct proc_bsdinfo info;
    if (proc_pidinfo((int)pid, PROC_PIDTBSDINFO, 0, &info, (int)sizeof(info)) == (int)sizeof(info)) {
        if (info.pbi_status == SZOMB) return 0;
    }
    char pathbuf[PROC_PIDPATHINFO_MAXSIZE];
    int n = proc_pidpath((int)pid, pathbuf, (uint32_t)sizeof(pathbuf));
    if (n > 0) {
        pathbuf[(size_t)n < sizeof(pathbuf) ? (size_t)n : (sizeof(pathbuf) - 1)] = '\0';
        const char *slash = strrchr(pathbuf, '/');
        const char *base = slash != NULL ? (slash + 1) : pathbuf;
        return strcmp(base, expected_exe) == 0 ? 1 : 0;
    }
    if (proc_pidinfo((int)pid, PROC_PIDTBSDINFO, 0, &info, (int)sizeof(info)) == (int)sizeof(info)) {
        size_t comm_cap = sizeof(info.pbi_comm) - 1;
        size_t exp_len = strlen(expected_exe);
        size_t cmp_len = exp_len < comm_cap ? exp_len : comm_cap;
        return strncmp(info.pbi_comm, expected_exe, cmp_len) == 0 ? 1 : 0;
    }
    return 0;
}

static void bc_td_add_pid(int32_t *pids, size_t *count, int32_t pid) {
    if (pid <= 1 || *count >= BC_TD_MAX_PIDS) return;
    for (size_t i = 0; i < *count; i++) {
        if (pids[i] == pid) return;
    }
    pids[(*count)++] = pid;
}

static void bc_td_scan_vmm_pids(const char *run_dir, int32_t *pids, size_t *count) {
    char vmm_path[BC_TD_PATH_MAX];
    int vn = snprintf(vmm_path, sizeof(vmm_path), "%s/vmm.pid", run_dir);
    if (vn > 0 && vn < (int)sizeof(vmm_path)) {
        bc_td_add_pid(pids, count, bc_td_read_pid_file(vmm_path));
    }
    DIR *dp = opendir(run_dir);
    if (dp == NULL) return;
    struct dirent *ent = NULL;
    while ((ent = readdir(dp)) != NULL) {
        const char *name = ent->d_name;
        size_t len = strlen(name);
        if (len > 6 && strncmp(name, "m-", 2) == 0 && strcmp(name + len - 4, ".pid") == 0) {
            char mpath[BC_TD_PATH_MAX];
            int mn = snprintf(mpath, sizeof(mpath), "%s/%s", run_dir, name);
            if (mn > 0 && mn < (int)sizeof(mpath)) {
                bc_td_add_pid(pids, count, bc_td_read_pid_file(mpath));
            }
        }
    }
    closedir(dp);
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
        } else if (n < 0 && errno == EINTR) {
            continue;
        } else if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            struct pollfd pfd = { .fd = fd, .events = POLLOUT, .revents = 0 };
            int pr = poll(&pfd, 1, 1000);
            if (pr < 0 && errno == EINTR) continue;
            if (pr <= 0) break;
        } else {
            break;
        }
    }
    char drain[512];
    for (int i = 0; i < 2; i++) {
        struct pollfd pfd = { .fd = fd, .events = POLLIN, .revents = 0 };
        int pr = poll(&pfd, 1, 250);
        if (pr < 0 && errno == EINTR) { i--; continue; }
        if (pr <= 0) break;
        ssize_t r = read(fd, drain, sizeof(drain));
        if (r < 0 && errno == EINTR) { i--; continue; }
        if (r <= 0) break;
    }
    close(fd);
}

/* Gracefully stops bloodcrate-daemon, primary VMM, and secondary distro VMMs before app swap. */
void bc_updater_stop_daemon_and_vmm_bounded(const char *data_dir, int max_wait_ms) {
    if (data_dir == NULL || data_dir[0] == '\0' || max_wait_ms <= 0) return;
    char run_dir[BC_TD_PATH_MAX];
    char sock_path[BC_TD_PATH_MAX];
    char daemon_pid_path[BC_TD_PATH_MAX];
    int n0 = snprintf(run_dir, sizeof(run_dir), "%s/run", data_dir);
    int n1 = snprintf(sock_path, sizeof(sock_path), "%s/run/docker.sock", data_dir);
    int n2 = snprintf(daemon_pid_path, sizeof(daemon_pid_path), "%s/run/daemon.pid", data_dir);
    if (n0 <= 0 || n0 >= (int)sizeof(run_dir) ||
        n1 <= 0 || n1 >= (int)sizeof(sock_path) ||
        n2 <= 0 || n2 >= (int)sizeof(daemon_pid_path)) {
        return;
    }

    int32_t dpid = bc_td_read_pid_file(daemon_pid_path);
    int32_t vmm_pids[BC_TD_MAX_PIDS];
    size_t vmm_count = 0;
    bc_td_scan_vmm_pids(run_dir, vmm_pids, &vmm_count);
    bc_td_send_daemon_stop(sock_path);

    int elapsed_ms = 0;
    int sent_term = 0;
    int soft_limit_ms = max_wait_ms > 2500 ? (max_wait_ms - 2500) : (max_wait_ms / 2);
    while (elapsed_ms < max_wait_ms) {
        int32_t cur_dpid = bc_td_read_pid_file(daemon_pid_path);
        if (cur_dpid > 1) dpid = cur_dpid;
        bc_td_scan_vmm_pids(run_dir, vmm_pids, &vmm_count);

        int d_alive = bc_td_pid_alive_as(dpid, "bloodcrate-daemon");
        int any_vmm_alive = 0;
        for (size_t i = 0; i < vmm_count; i++) {
            if (bc_td_pid_alive_as(vmm_pids[i], "bloodcrate-vmm")) {
                any_vmm_alive = 1;
            }
        }
        int sock_up = 0;
        int probe_fd = bc_td_unix_connect(sock_path, 100);
        if (probe_fd >= 0) {
            close(probe_fd);
            sock_up = 1;
        }
        if (!d_alive && !any_vmm_alive && !sock_up) break;

        if (!sent_term && elapsed_ms >= soft_limit_ms) {
            sent_term = 1;
            if (d_alive) (void)kill((pid_t)dpid, SIGTERM);
            for (size_t i = 0; i < vmm_count; i++) {
                if (bc_td_pid_alive_as(vmm_pids[i], "bloodcrate-vmm")) {
                    (void)kill((pid_t)vmm_pids[i], SIGTERM);
                }
            }
        }
        struct timespec ts = { .tv_sec = 0, .tv_nsec = 50000000L };
        nanosleep(&ts, NULL);
        elapsed_ms += 50;
    }
}

int bc_updater_valid_feed_url(const char *s) {
    if (s == NULL || s[0] == '\0') return 0;
    size_t len = strlen(s);
    if (len >= 512) return 0;
    for (size_t i = 0; i < len; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c <= 0x20u || c >= 0x7Fu || c == '@' || c == '?' || c == '#') return 0;
    }
    if (strncmp(s, "https://", 8) == 0 && len > 9) {
        const char *slash = strchr(s + 8, '/');
        return (slash != NULL && slash > s + 8) ? 1 : 0;
    }
    const char *port = NULL;
    if (strncmp(s, "http://127.0.0.1:", 17) == 0) port = s + 17;
    else if (strncmp(s, "http://localhost:", 17) == 0) port = s + 17;
    if (port != NULL) {
        size_t digits = 0;
        while (port[digits] >= '0' && port[digits] <= '9' && digits < 6) digits++;
        return (digits >= 1 && digits <= 5 && port[digits] == '/') ? 1 : 0;
    }
    return 0;
}

int bc_updater_valid_ed_key(const char *s) {
    if (s == NULL || strlen(s) != 44 || s[43] != '=') return 0;
    for (size_t i = 0; i < 43; i++) {
        unsigned char c = (unsigned char)s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '+' || c == '/')) return 0;
    }
    return strchr("AEIMQUYcgkosw048", (int)s[42]) != NULL ? 1 : 0;
}
