/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#define _DARWIN_C_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/clonefile.h>
#include <sys/stat.h>
#include <unistd.h>

#include "sys_darwin.h"

#define BC_ARCHIVE_MAGIC_LEN 8u
static const uint8_t BC_ARCHIVE_MAGIC[BC_ARCHIVE_MAGIC_LEN] = { 'B', 'C', 'M', 'A', '1', 0u, 0u, 0u };
#define BC_MAX_META_BYTES 65536u
#define BC_MAX_DISK_BYTES (1099511627776ULL) /* 1 TiB */
#define BC_IO_BUF_BYTES 65536u
#define BC_MAX_EXTENT_CHUNK (4u * 1024u * 1024u)

static _Atomic uint64_t g_tmp_seq = 0;

static int bc_format_tmp_path(char *dst, size_t cap, const char *base) {
    uint64_t seq = atomic_fetch_add_explicit(&g_tmp_seq, 1ULL, memory_order_relaxed) + 1ULL;
    int pn = snprintf(dst, cap, "%s.tmp.%d.%llu", base, (int)getpid(), (unsigned long long)seq);
    return (pn <= 0 || (size_t)pn >= cap) ? -ENAMETOOLONG : 0;
}

static uint64_t bc_fnv1a_update(uint64_t h, const uint8_t *buf, size_t len) {
    for (size_t i = 0; i < len; i++) {
        h ^= (uint64_t)buf[i];
        h *= 1099511628211ULL;
    }
    return h;
}

static void bc_put_be32(uint8_t *dst, uint32_t v) {
    dst[0] = (uint8_t)((v >> 24) & 0xFFu);
    dst[1] = (uint8_t)((v >> 16) & 0xFFu);
    dst[2] = (uint8_t)((v >> 8) & 0xFFu);
    dst[3] = (uint8_t)(v & 0xFFu);
}

static void bc_put_be64(uint8_t *dst, uint64_t v) {
    bc_put_be32(dst, (uint32_t)(v >> 32));
    bc_put_be32(dst + 4, (uint32_t)(v & 0xFFFFFFFFu));
}

static uint32_t bc_get_be32(const uint8_t *src) {
    return ((uint32_t)src[0] << 24)
        | ((uint32_t)src[1] << 16)
        | ((uint32_t)src[2] << 8)
        | (uint32_t)src[3];
}

static uint64_t bc_get_be64(const uint8_t *src) {
    return ((uint64_t)bc_get_be32(src) << 32) | (uint64_t)bc_get_be32(src + 4);
}

static int bc_io_full(int fd, uint8_t *buf, size_t len, uint64_t offset, int is_write, int use_off) {
    size_t done = 0;
    while (done < len) {
        ssize_t n;
        if (is_write) {
            n = use_off ? pwrite(fd, buf + done, len - done, (off_t)(offset + done))
                        : write(fd, buf + done, len - done);
        } else {
            n = use_off ? pread(fd, buf + done, len - done, (off_t)(offset + done))
                        : read(fd, buf + done, len - done);
        }
        if (n < 0) {
            if (errno == EINTR) continue;
            return -errno;
        }
        if (n == 0) return is_write ? -EIO : -EPIPE;
        done += (size_t)n;
    }
    return 0;
}

static int bc_write_full(int fd, const uint8_t *buf, size_t len) {
    return bc_io_full(fd, (uint8_t *)(uintptr_t)buf, len, 0, 1, 0);
}
static int bc_pwrite_full(int fd, const uint8_t *buf, size_t len, uint64_t offset) {
    return bc_io_full(fd, (uint8_t *)(uintptr_t)buf, len, offset, 1, 1);
}
static int bc_read_exact(int fd, uint8_t *buf, size_t len) {
    return bc_io_full(fd, buf, len, 0, 0, 0);
}
static int bc_pread_exact(int fd, uint8_t *buf, size_t len, uint64_t offset) {
    return bc_io_full(fd, buf, len, offset, 0, 1);
}

static int bc_is_all_zero(const uint8_t *buf, size_t len) {
    size_t i = 0;
    while (i + 8u <= len) {
        uint64_t w = 0;
        memcpy(&w, buf + i, 8u);
        if (w != 0ULL) return 0;
        i += 8u;
    }
    while (i < len) {
        if (buf[i] != 0u) return 0;
        i++;
    }
    return 1;
}

int32_t bc_darwin_clonefile(const char *src, const char *dst) {
    if (src == NULL || dst == NULL || src[0] == '\0' || dst[0] == '\0') {
        return -EINVAL;
    }
    if (clonefile(src, dst, 0u) != 0) {
        return -errno;
    }
    return 0;
}

int32_t bc_darwin_stat_disk_usage(const char *path, uint64_t *logical_out, uint64_t *allocated_out) {
    if (logical_out != NULL) *logical_out = 0;
    if (allocated_out != NULL) *allocated_out = 0;
    if (path == NULL || path[0] == '\0') {
        return -EINVAL;
    }
    struct stat st;
    if (stat(path, &st) != 0) {
        return -errno;
    }
    if (logical_out != NULL) {
        *logical_out = st.st_size > 0 ? (uint64_t)st.st_size : 0ULL;
    }
    if (allocated_out != NULL) {
        *allocated_out = st.st_blocks > 0 ? (uint64_t)st.st_blocks * 512ULL : 0ULL;
    }
    return 0;
}

static void bc_try_punch_range(int fd, uint64_t start, uint64_t end, uint64_t blk) {
    if (end <= start || blk == 0) return;
    uint64_t aligned_start = (start + blk - 1ULL) & ~(blk - 1ULL);
    uint64_t aligned_end = end & ~(blk - 1ULL);
    if (aligned_end <= aligned_start) return;
    struct fpunchhole fp;
    memset(&fp, 0, sizeof(fp));
    fp.fp_flags = 0u;
    fp.fp_offset = (off_t)aligned_start;
    fp.fp_length = (off_t)(aligned_end - aligned_start);
    (void)fcntl(fd, F_PUNCHHOLE, &fp);
}

int32_t bc_darwin_punch_zero_holes(const char *path, uint64_t *reclaimed_bytes_out) {
    if (reclaimed_bytes_out != NULL) *reclaimed_bytes_out = 0;
    if (path == NULL || path[0] == '\0') {
        return -EINVAL;
    }
    int fd = open(path, O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        return -errno;
    }
    struct stat st0;
    if (fstat(fd, &st0) != 0) {
        int err = errno;
        close(fd);
        return -err;
    }
    uint64_t before = st0.st_blocks > 0 ? (uint64_t)st0.st_blocks * 512ULL : 0ULL;
    uint64_t file_size = st0.st_size > 0 ? (uint64_t)st0.st_size : 0ULL;
    uint64_t blk = 4096ULL;
    if (st0.st_blksize >= 4096 && st0.st_blksize <= 65536 && ((st0.st_blksize & (st0.st_blksize - 1)) == 0)) {
        blk = (uint64_t)st0.st_blksize;
    }

    uint8_t *buf = (uint8_t *)malloc(BC_IO_BUF_BYTES);
    if (buf == NULL) {
        close(fd);
        return -ENOMEM;
    }

    int io_rc = 0;
    uint64_t pos = 0;
    while (io_rc == 0 && pos < file_size) {
        off_t data_off = lseek(fd, (off_t)pos, SEEK_DATA);
        if (data_off < 0) {
            if (errno == ENXIO) break;
            data_off = (off_t)pos;
        }
        if ((uint64_t)data_off >= file_size) break;
        off_t hole_off = lseek(fd, data_off, SEEK_HOLE);
        uint64_t ext_end = (hole_off > data_off && (uint64_t)hole_off <= file_size)
            ? (uint64_t)hole_off
            : file_size;

        uint64_t cur = (uint64_t)data_off;
        uint64_t zero_start = UINT64_MAX;
        while (cur < ext_end) {
            uint64_t rem = ext_end - cur;
            size_t want = rem > BC_IO_BUF_BYTES ? BC_IO_BUF_BYTES : (size_t)rem;
            io_rc = bc_pread_exact(fd, buf, want, cur);
            if (io_rc != 0) {
                zero_start = UINT64_MAX;
                break;
            }
            size_t sub = 0;
            while (sub < want) {
                size_t step = (want - sub) >= (size_t)blk ? (size_t)blk : (want - sub);
                if (step == (size_t)blk && bc_is_all_zero(buf + sub, step)) {
                    if (zero_start == UINT64_MAX) zero_start = cur + sub;
                } else if (zero_start != UINT64_MAX) {
                    bc_try_punch_range(fd, zero_start, cur + sub, blk);
                    zero_start = UINT64_MAX;
                }
                sub += step;
            }
            cur += (uint64_t)want;
        }
        if (io_rc == 0 && zero_start != UINT64_MAX) {
            bc_try_punch_range(fd, zero_start, ext_end, blk);
        }
        pos = ext_end;
    }

    free(buf);
    if (io_rc != 0) { close(fd); return io_rc; }
    (void)fsync(fd);
    struct stat st1;
    if (fstat(fd, &st1) == 0 && reclaimed_bytes_out != NULL) {
        uint64_t after = st1.st_blocks > 0 ? (uint64_t)st1.st_blocks * 512ULL : 0ULL;
        *reclaimed_bytes_out = before > after ? (before - after) : 0ULL;
    }
    close(fd);
    return 0;
}

int32_t bc_darwin_export_sparse_archive(
    const char *disk_path,
    const uint8_t *meta,
    size_t meta_len,
    const char *out_path
) {
    if (disk_path == NULL || out_path == NULL || disk_path[0] == '\0' || out_path[0] == '\0') {
        return -EINVAL;
    }
    if (meta_len > BC_MAX_META_BYTES || (meta_len > 0 && meta == NULL)) {
        return -EINVAL;
    }
    int src = open(disk_path, O_RDONLY | O_CLOEXEC);
    if (src < 0) return -errno;
    struct stat st;
    if (fstat(src, &st) != 0) {
        int err = errno;
        close(src);
        return -err;
    }
    uint64_t logical_size = st.st_size > 0 ? (uint64_t)st.st_size : 0ULL;

    char tmp_path[1024];
    if (bc_format_tmp_path(tmp_path, sizeof(tmp_path), out_path) != 0) {
        close(src);
        return -ENAMETOOLONG;
    }
    int dst = open(tmp_path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (dst < 0) {
        int err = errno;
        close(src);
        return -err;
    }

    uint8_t *buf = (uint8_t *)malloc(BC_IO_BUF_BYTES);
    if (buf == NULL) {
        close(src);
        close(dst);
        (void)unlink(tmp_path);
        return -ENOMEM;
    }

    uint64_t hash = 14695981039346656037ULL;
    uint8_t hdr[20];
    memcpy(hdr, BC_ARCHIVE_MAGIC, BC_ARCHIVE_MAGIC_LEN);
    bc_put_be32(hdr + 8, (uint32_t)meta_len);
    bc_put_be64(hdr + 12, logical_size);
    hash = bc_fnv1a_update(hash, hdr, sizeof(hdr));
    int rc = bc_write_full(dst, hdr, sizeof(hdr));
    if (rc == 0 && meta_len > 0) {
        hash = bc_fnv1a_update(hash, meta, meta_len);
        rc = bc_write_full(dst, meta, meta_len);
    }

    uint64_t pos = 0;
    while (rc == 0 && pos < logical_size) {
        off_t data_off = lseek(src, (off_t)pos, SEEK_DATA);
        if (data_off < 0) {
            if (errno == ENXIO) break;
            data_off = (off_t)pos;
        }
        if ((uint64_t)data_off >= logical_size) break;
        off_t hole_off = lseek(src, data_off, SEEK_HOLE);
        uint64_t ext_end = (hole_off > data_off && (uint64_t)hole_off <= logical_size)
            ? (uint64_t)hole_off
            : logical_size;

        uint64_t cur = (uint64_t)data_off;
        while (rc == 0 && cur < ext_end) {
            uint64_t chunk = ext_end - cur;
            if (chunk > BC_MAX_EXTENT_CHUNK) chunk = BC_MAX_EXTENT_CHUNK;
            uint8_t ehdr[16];
            bc_put_be64(ehdr, cur);
            bc_put_be64(ehdr + 8, chunk);
            hash = bc_fnv1a_update(hash, ehdr, sizeof(ehdr));
            rc = bc_write_full(dst, ehdr, sizeof(ehdr));
            uint64_t left = chunk;
            uint64_t roff = cur;
            while (rc == 0 && left > 0) {
                size_t want = left > BC_IO_BUF_BYTES ? BC_IO_BUF_BYTES : (size_t)left;
                rc = bc_pread_exact(src, buf, want, roff);
                if (rc == 0) {
                    hash = bc_fnv1a_update(hash, buf, want);
                    rc = bc_write_full(dst, buf, want);
                }
                roff += (uint64_t)want;
                left -= (uint64_t)want;
            }
            cur += chunk;
        }
        pos = ext_end;
    }

    if (rc == 0) {
        uint8_t end_mark[16];
        memset(end_mark, 0, sizeof(end_mark));
        hash = bc_fnv1a_update(hash, end_mark, sizeof(end_mark));
        rc = bc_write_full(dst, end_mark, sizeof(end_mark));
    }
    if (rc == 0) {
        uint8_t trailer[8];
        bc_put_be64(trailer, hash);
        rc = bc_write_full(dst, trailer, sizeof(trailer));
    }
    if (rc == 0) {
        (void)fsync(dst);
    }
    free(buf);
    close(src);
    close(dst);
    if (rc != 0) {
        (void)unlink(tmp_path);
        return rc;
    }
    if (rename(tmp_path, out_path) != 0) {
        int err = errno;
        (void)unlink(tmp_path);
        return -err;
    }
    return 0;
}

int32_t bc_darwin_import_sparse_archive(
    const char *archive_path,
    const char *disk_out_path,
    uint8_t *meta_out,
    size_t meta_cap,
    uint64_t *meta_len_out
) {
    if (meta_len_out != NULL) *meta_len_out = 0;
    if (archive_path == NULL || disk_out_path == NULL || archive_path[0] == '\0' || disk_out_path[0] == '\0') {
        return -EINVAL;
    }
    int src = open(archive_path, O_RDONLY | O_CLOEXEC);
    if (src < 0) return -errno;

    uint8_t hdr[20];
    int rc = bc_read_exact(src, hdr, sizeof(hdr));
    if (rc != 0) {
        close(src);
        return rc;
    }
    if (memcmp(hdr, BC_ARCHIVE_MAGIC, BC_ARCHIVE_MAGIC_LEN) != 0) {
        close(src);
        return -EINVAL;
    }
    uint32_t meta_len = bc_get_be32(hdr + 8);
    uint64_t logical_size = bc_get_be64(hdr + 12);
    if (meta_len > BC_MAX_META_BYTES || meta_len > meta_cap || logical_size > BC_MAX_DISK_BYTES) {
        close(src);
        return -EINVAL;
    }
    if (meta_len > 0 && meta_out == NULL) {
        close(src);
        return -EINVAL;
    }
    uint64_t hash = 14695981039346656037ULL;
    hash = bc_fnv1a_update(hash, hdr, sizeof(hdr));
    if (meta_len > 0) {
        rc = bc_read_exact(src, meta_out, meta_len);
        if (rc != 0) {
            close(src);
            return rc;
        }
        hash = bc_fnv1a_update(hash, meta_out, meta_len);
    }

    char tmp_path[1024];
    if (bc_format_tmp_path(tmp_path, sizeof(tmp_path), disk_out_path) != 0) {
        close(src);
        return -ENAMETOOLONG;
    }
    int dst = open(tmp_path, O_RDWR | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (dst < 0) {
        int err = errno;
        close(src);
        return -err;
    }
    if (logical_size > 0 && ftruncate(dst, (off_t)logical_size) != 0) {
        int err = errno;
        close(src);
        close(dst);
        (void)unlink(tmp_path);
        return -err;
    }

    uint8_t *buf = (uint8_t *)malloc(BC_IO_BUF_BYTES);
    if (buf == NULL) {
        close(src);
        close(dst);
        (void)unlink(tmp_path);
        return -ENOMEM;
    }

    uint64_t prev_end = 0;
    for (;;) {
        uint8_t ehdr[16];
        rc = bc_read_exact(src, ehdr, sizeof(ehdr));
        if (rc != 0) break;
        hash = bc_fnv1a_update(hash, ehdr, sizeof(ehdr));
        uint64_t off = bc_get_be64(ehdr);
        uint64_t len = bc_get_be64(ehdr + 8);
        if (off == 0ULL && len == 0ULL) {
            break;
        }
        if (len == 0ULL || len > BC_MAX_EXTENT_CHUNK || off < prev_end || off > logical_size || len > logical_size - off) {
            rc = -EINVAL;
            break;
        }
        uint64_t left = len;
        uint64_t woff = off;
        while (rc == 0 && left > 0) {
            size_t want = left > BC_IO_BUF_BYTES ? BC_IO_BUF_BYTES : (size_t)left;
            rc = bc_read_exact(src, buf, want);
            if (rc == 0) {
                hash = bc_fnv1a_update(hash, buf, want);
                rc = bc_pwrite_full(dst, buf, want, woff);
            }
            woff += (uint64_t)want;
            left -= (uint64_t)want;
        }
        if (rc != 0) break;
        if (off > prev_end) {
            bc_try_punch_range(dst, prev_end, off, 4096ULL);
        }
        if (off + len > prev_end) {
            prev_end = off + len;
        }
    }

    if (rc == 0) {
        uint8_t trailer[8];
        rc = bc_read_exact(src, trailer, sizeof(trailer));
        if (rc == 0) {
            uint64_t want_hash = bc_get_be64(trailer);
            if (want_hash != hash) {
                rc = -EILSEQ;
            } else {
                uint8_t extra = 0;
                ssize_t tr;
                do { tr = read(src, &extra, 1u); } while (tr < 0 && errno == EINTR);
                if (tr != 0) rc = -EINVAL;
            }
        }
    }
    if (rc == 0) {
        (void)fsync(dst);
    }
    free(buf);
    close(src);
    close(dst);
    if (rc != 0) {
        (void)unlink(tmp_path);
        return rc;
    }
    if (rename(tmp_path, disk_out_path) != 0) {
        int err = errno;
        (void)unlink(tmp_path);
        return -err;
    }
    if (meta_len_out != NULL) *meta_len_out = (uint64_t)meta_len;
    return 0;
}
