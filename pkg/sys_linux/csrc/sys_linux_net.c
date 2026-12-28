/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/if_ether.h>
#include <linux/if_packet.h>
#include <net/if.h>
#include <net/route.h>
#include <netinet/in.h>
#include <poll.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#include "sys_linux.h"

static uint16_t bc_ip_checksum(const uint8_t *data, size_t len) {
    uint32_t sum = 0;
    size_t i = 0;
    while (i + 1u < len) {
        sum += ((uint32_t)data[i] << 8) | (uint32_t)data[i + 1u];
        i += 2u;
    }
    if (i < len) {
        sum += ((uint32_t)data[i] << 8);
    }
    while ((sum >> 16) != 0u) {
        sum = (sum & 0xFFFFu) + (sum >> 16);
    }
    return (uint16_t)(~sum & 0xFFFFu);
}

static int bc_if_set_up(int ioctl_fd, const char *ifname) {
    struct ifreq ifr;
    memset(&ifr, 0, sizeof(ifr));
    strncpy(ifr.ifr_name, ifname, IFNAMSIZ - 1);
    if (ioctl(ioctl_fd, SIOCGIFFLAGS, &ifr) != 0) return -errno;
    ifr.ifr_flags |= (short)(IFF_UP | IFF_RUNNING);
    if (ioctl(ioctl_fd, SIOCSIFFLAGS, &ifr) != 0) return -errno;
    return 0;
}

static int bc_if_set_ipv4(int ioctl_fd, const char *ifname, uint32_t ip_be, uint32_t mask_be) {
    struct ifreq ifr;
    memset(&ifr, 0, sizeof(ifr));
    strncpy(ifr.ifr_name, ifname, IFNAMSIZ - 1);
    struct sockaddr_in *sin = (struct sockaddr_in *)&ifr.ifr_addr;
    sin->sin_family = AF_INET;
    sin->sin_addr.s_addr = ip_be;
    if (ioctl(ioctl_fd, SIOCSIFADDR, &ifr) != 0) return -errno;
    if (mask_be != 0u) {
        memset(&ifr, 0, sizeof(ifr));
        strncpy(ifr.ifr_name, ifname, IFNAMSIZ - 1);
        sin = (struct sockaddr_in *)&ifr.ifr_netmask;
        sin->sin_family = AF_INET;
        sin->sin_addr.s_addr = mask_be;
        (void)ioctl(ioctl_fd, SIOCSIFNETMASK, &ifr);
    }
    return 0;
}

static void bc_add_default_gw(int ioctl_fd, const char *ifname, uint32_t gw_be) {
    if (gw_be == 0u) return;
    struct rtentry rt;
    memset(&rt, 0, sizeof(rt));
    ((struct sockaddr_in *)&rt.rt_dst)->sin_family = AF_INET;
    ((struct sockaddr_in *)&rt.rt_genmask)->sin_family = AF_INET;
    struct sockaddr_in *gw = (struct sockaddr_in *)&rt.rt_gateway;
    gw->sin_family = AF_INET;
    gw->sin_addr.s_addr = gw_be;
    rt.rt_flags = RTF_UP | RTF_GATEWAY;
    rt.rt_dev = (char *)ifname;
    (void)ioctl(ioctl_fd, SIOCADDRT, &rt);
}

static size_t bc_build_dhcp_pkt(
    uint8_t *out,
    const uint8_t mac[6],
    uint32_t xid_be,
    uint8_t msg_type,
    uint32_t req_ip_be,
    uint32_t srv_id_be
) {
    memset(out, 0, 548u);
    uint8_t *dhcp = out + 28u;
    dhcp[0] = 1u; /* BOOTREQUEST */
    dhcp[1] = 1u; /* Ethernet */
    dhcp[2] = 6u; /* HLEN */
    memcpy(dhcp + 4, &xid_be, 4u);
    dhcp[10] = 0x80u; /* broadcast flag */
    memcpy(dhcp + 28, mac, 6u);
    dhcp[236] = 99u;
    dhcp[237] = 130u;
    dhcp[238] = 83u;
    dhcp[239] = 99u;
    size_t o = 240u;
    dhcp[o++] = 53u; dhcp[o++] = 1u; dhcp[o++] = msg_type;
    if (msg_type == 3u && req_ip_be != 0u) {
        dhcp[o++] = 50u; dhcp[o++] = 4u; memcpy(dhcp + o, &req_ip_be, 4u); o += 4u;
        if (srv_id_be != 0u) {
            dhcp[o++] = 54u; dhcp[o++] = 4u; memcpy(dhcp + o, &srv_id_be, 4u); o += 4u;
        }
    }
    dhcp[o++] = 55u; dhcp[o++] = 3u; dhcp[o++] = 1u; dhcp[o++] = 3u; dhcp[o++] = 6u;
    dhcp[o++] = 255u;
    if (o < 300u) o = 300u;

    uint16_t udp_len = (uint16_t)(8u + o);
    uint16_t ip_len = (uint16_t)(20u + udp_len);
    out[0] = 0x45u;
    out[2] = (uint8_t)(ip_len >> 8);
    out[3] = (uint8_t)(ip_len & 0xFFu);
    out[8] = 64u;
    out[9] = 17u; /* UDP */
    out[16] = 255u; out[17] = 255u; out[18] = 255u; out[19] = 255u;
    uint16_t csum = bc_ip_checksum(out, 20u);
    out[10] = (uint8_t)(csum >> 8);
    out[11] = (uint8_t)(csum & 0xFFu);

    out[20] = 0u; out[21] = 68u; /* src port 68 */
    out[22] = 0u; out[23] = 67u; /* dst port 67 */
    out[24] = (uint8_t)(udp_len >> 8);
    out[25] = (uint8_t)(udp_len & 0xFFu);
    return (size_t)ip_len;
}

struct bc_dhcp_reply {
    uint8_t msg_type;
    uint32_t yiaddr_be;
    uint32_t mask_be;
    uint32_t gw_be;
    uint32_t dns_be;
    uint32_t srv_id_be;
};

static int bc_parse_dhcp_reply(
    const uint8_t *pkt,
    size_t n,
    uint32_t xid_be,
    const uint8_t mac[6],
    struct bc_dhcp_reply *out
) {
    if (n < 28u + 244u) return 0;
    if ((pkt[0] >> 4) != 4u || pkt[9] != 17u) return 0;
    size_t ihl = (size_t)(pkt[0] & 0x0Fu) * 4u;
    if (ihl < 20u || n < ihl + 8u + 244u) return 0;
    const uint8_t *udp = pkt + ihl;
    uint16_t dst_port = (uint16_t)(((uint16_t)udp[2] << 8) | (uint16_t)udp[3]);
    if (dst_port != 68u) return 0;
    const uint8_t *dhcp = udp + 8u;
    size_t dlen = n - (ihl + 8u);
    if (dhcp[0] != 2u) return 0; /* BOOTREPLY */
    if (memcmp(dhcp + 4, &xid_be, 4u) != 0) return 0;
    if (memcmp(dhcp + 28, mac, 6u) != 0) return 0;
    if (dhcp[236] != 99u || dhcp[237] != 130u || dhcp[238] != 83u || dhcp[239] != 99u) return 0;

    memset(out, 0, sizeof(*out));
    memcpy(&out->yiaddr_be, dhcp + 16, 4u);
    size_t o = 240u;
    while (o < dlen) {
        uint8_t code = dhcp[o++];
        if (code == 0u) continue;
        if (code == 255u) break;
        if (o >= dlen) break;
        uint8_t olen = dhcp[o++];
        if (olen > dlen - o) break;
        if (code == 53u && olen >= 1u) out->msg_type = dhcp[o];
        else if (code == 1u && olen >= 4u) memcpy(&out->mask_be, dhcp + o, 4u);
        else if (code == 3u && olen >= 4u) memcpy(&out->gw_be, dhcp + o, 4u);
        else if (code == 6u && olen >= 4u) memcpy(&out->dns_be, dhcp + o, 4u);
        else if (code == 54u && olen >= 4u) memcpy(&out->srv_id_be, dhcp + o, 4u);
        o += olen;
    }
    return out->msg_type != 0u && out->yiaddr_be != 0u;
}

static uint64_t bc_mono_ms(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0ULL;
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)(ts.tv_nsec / 1000000L);
}

static int bc_dhcp_wait_reply(
    int pfd,
    uint32_t xid_be,
    const uint8_t mac[6],
    uint8_t want_msg_type,
    uint64_t timeout_ms,
    struct bc_dhcp_reply *out
) {
    uint8_t rx[1500];
    uint64_t deadline = bc_mono_ms() + timeout_ms;
    for (;;) {
        uint64_t now = bc_mono_ms();
        if (now >= deadline) return 0;
        int wait_ms = (int)(deadline - now);
        if (wait_ms > 100) wait_ms = 100;
        struct pollfd pf = { .fd = pfd, .events = POLLIN, .revents = 0 };
        if (poll(&pf, 1, wait_ms) > 0) {
            ssize_t n = recv(pfd, rx, sizeof(rx), 0);
            if (n > 0 && bc_parse_dhcp_reply(rx, (size_t)n, xid_be, mac, out) && out->msg_type == want_msg_type) {
                return 1;
            }
        }
    }
}

int32_t bc_linux_net_up_dhcp(uint8_t *ip_buf, size_t ip_cap) {
    int ifd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (ifd < 0) return -errno;
    (void)bc_if_set_up(ifd, "lo");
    (void)bc_if_set_ipv4(ifd, "lo", htonl(0x7F000001u), htonl(0xFF000000u));

    struct ifreq ifr;
    memset(&ifr, 0, sizeof(ifr));
    strncpy(ifr.ifr_name, "eth0", IFNAMSIZ - 1);
    if (ioctl(ifd, SIOCGIFINDEX, &ifr) != 0) {
        int err = errno;
        close(ifd);
        return -err;
    }
    int ifindex = ifr.ifr_ifindex;
    (void)bc_if_set_up(ifd, "eth0");

    memset(&ifr, 0, sizeof(ifr));
    strncpy(ifr.ifr_name, "eth0", IFNAMSIZ - 1);
    if (ioctl(ifd, SIOCGIFHWADDR, &ifr) != 0) {
        int err = errno;
        close(ifd);
        return -err;
    }
    uint8_t mac[6];
    memcpy(mac, ifr.ifr_hwaddr.sa_data, 6u);

    int pfd = socket(AF_PACKET, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, htons(ETH_P_IP));
    if (pfd < 0) {
        int err = errno;
        close(ifd);
        return -err;
    }
    struct sockaddr_ll sll;
    memset(&sll, 0, sizeof(sll));
    sll.sll_family = AF_PACKET;
    sll.sll_protocol = htons(ETH_P_IP);
    sll.sll_ifindex = ifindex;
    if (bind(pfd, (const struct sockaddr *)&sll, sizeof(sll)) != 0) {
        int err = errno;
        close(pfd);
        close(ifd);
        return -err;
    }
    sll.sll_halen = 6u;
    memset(sll.sll_addr, 0xFF, 6u);

    uint32_t xid_be = htonl(0x42435233u ^ ((uint32_t)mac[4] << 8) ^ (uint32_t)mac[5]);
    uint8_t tx[548];
    struct bc_dhcp_reply offer;
    struct bc_dhcp_reply ack;
    memset(&offer, 0, sizeof(offer));
    memset(&ack, 0, sizeof(ack));

    int got_offer = 0;
    for (int attempt = 0; attempt < 3 && !got_offer; attempt++) {
        size_t len = bc_build_dhcp_pkt(tx, mac, xid_be, 1u, 0u, 0u);
        (void)sendto(pfd, tx, len, 0, (const struct sockaddr *)&sll, sizeof(sll));
        got_offer = bc_dhcp_wait_reply(pfd, xid_be, mac, 2u, 600ULL, &offer);
    }
    if (!got_offer) {
        close(pfd);
        close(ifd);
        return -ETIMEDOUT;
    }

    int got_ack = 0;
    for (int attempt = 0; attempt < 3 && !got_ack; attempt++) {
        size_t len = bc_build_dhcp_pkt(tx, mac, xid_be, 3u, offer.yiaddr_be, offer.srv_id_be);
        (void)sendto(pfd, tx, len, 0, (const struct sockaddr *)&sll, sizeof(sll));
        got_ack = bc_dhcp_wait_reply(pfd, xid_be, mac, 5u, 600ULL, &ack);
    }
    close(pfd);
    if (!got_ack) {
        ack = offer;
    }

    uint32_t mask_be = ack.mask_be != 0u ? ack.mask_be : htonl(0xFFFFFF00u);
    int cfg_rc = bc_if_set_ipv4(ifd, "eth0", ack.yiaddr_be, mask_be);
    if (cfg_rc == 0) {
        uint32_t gw_be = ack.gw_be != 0u ? ack.gw_be : offer.gw_be;
        bc_add_default_gw(ifd, "eth0", gw_be);
    }
    close(ifd);
    if (cfg_rc != 0) return cfg_rc;

    char ip_str[32];
    struct in_addr ia = { .s_addr = ack.yiaddr_be };
    if (inet_ntop(AF_INET, &ia, ip_str, sizeof(ip_str)) == NULL) return -EINVAL;
    size_t ip_len = strlen(ip_str);
    (void)bc_linux_write_file("/run/bloodcrate-ip", (const uint8_t *)ip_str, ip_len);

    uint32_t dns_be = ack.dns_be != 0u ? ack.dns_be : offer.dns_be;
    char resolv[128];
    if (dns_be != 0u) {
        char dns_str[32];
        struct in_addr da = { .s_addr = dns_be };
        if (inet_ntop(AF_INET, &da, dns_str, sizeof(dns_str)) != NULL) {
            int rn = snprintf(resolv, sizeof(resolv), "nameserver %s\nnameserver 1.1.1.1\n", dns_str);
            if (rn > 0) (void)bc_linux_write_file("/etc/resolv.conf", (const uint8_t *)resolv, (size_t)rn);
        }
    } else {
        const char *fb = "nameserver 1.1.1.1\nnameserver 8.8.8.8\n";
        (void)bc_linux_write_file("/etc/resolv.conf", (const uint8_t *)fb, strlen(fb));
    }

    if (ip_buf != NULL && ip_cap > 0) {
        size_t copy_n = ip_len < ip_cap ? ip_len : ip_cap;
        memcpy(ip_buf, ip_str, copy_n);
        return (int32_t)copy_n;
    }
    return 0;
}

int32_t bc_linux_unix_listen(const char *path, uint32_t mode, int32_t backlog) {
    if (path == NULL || path[0] == '\0') return -EINVAL;
    size_t n = strlen(path);
    struct sockaddr_un addr;
    if (n >= sizeof(addr.sun_path)) return -ENAMETOOLONG;
    (void)unlink(path);
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) return -errno;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    memcpy(addr.sun_path, path, n + 1);
    if (bind(fd, (const struct sockaddr *)&addr, sizeof(addr)) != 0) {
        int saved = errno;
        close(fd);
        return -saved;
    }
    (void)chmod(path, (mode_t)(mode != 0u ? mode : 0666u));
    if (listen(fd, backlog > 0 ? backlog : 32) != 0) {
        int saved = errno;
        close(fd);
        return -saved;
    }
    return fd;
}

int32_t bc_linux_unix_accept(int32_t listen_fd) {
    int fd = accept4((int)listen_fd, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC);
    if (fd < 0) {
        if (errno == EAGAIN || errno == EWOULDBLOCK) return -EAGAIN;
        return -errno;
    }
    return fd;
}

int32_t bc_linux_sync_clock(int64_t host_epoch_secs, int64_t *drift_ms_out) {
    if (drift_ms_out != NULL) *drift_ms_out = 0;
    if (host_epoch_secs < 1577836800LL) return -EINVAL;
    struct timespec now;
    if (clock_gettime(CLOCK_REALTIME, &now) != 0) return -errno;
    int64_t guest_ms = (int64_t)now.tv_sec * 1000LL + (int64_t)(now.tv_nsec / 1000000L);
    int64_t host_ms = host_epoch_secs * 1000LL;
    int64_t drift = host_ms - guest_ms;
    if (drift_ms_out != NULL) *drift_ms_out = drift;
    if (drift >= 1000LL || drift <= -1000LL) {
        struct timespec target = { .tv_sec = (time_t)host_epoch_secs, .tv_nsec = 0L };
        if (clock_settime(CLOCK_REALTIME, &target) != 0) return -errno;
    }
    return 0;
}

int32_t bc_linux_symlink_force(const char *target, const char *link_path) {
    if (target == NULL || link_path == NULL || target[0] == '\0' || link_path[0] == '\0') {
        return -EINVAL;
    }
    (void)unlink(link_path);
    if (symlink(target, link_path) != 0) return -errno;
    return 0;
}
