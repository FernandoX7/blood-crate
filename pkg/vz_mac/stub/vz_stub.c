/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#include "vz_bridge.h"

uint64_t bc_vz_vm_create(
    uint32_t cpus,
    uint64_t memory_bytes,
    const char *kernel_path,
    const char *initrd_path,
    const char *cmdline,
    const char *share_dir,
    const char *share_tag,
    const char *disk_path,
    uint32_t flags,
    const char *home_dir,
    const char *tmp_dir,
    const char *tmpdir_dir,
    char *err_buf,
    size_t err_cap
) {
    (void)cpus;
    (void)memory_bytes;
    (void)kernel_path;
    (void)initrd_path;
    (void)cmdline;
    (void)share_dir;
    (void)share_tag;
    (void)disk_path;
    (void)flags;
    (void)home_dir;
    (void)tmp_dir;
    (void)tmpdir_dir;
    if (err_buf != NULL && err_cap > 0) {
        snprintf(err_buf, err_cap, "Virtualization.framework requires macOS");
    }
    return 0;
}

int32_t bc_vz_vm_take_console_read_fd(uint64_t handle) {
    (void)handle;
    return -ENOSYS;
}

int32_t bc_vz_vm_start(uint64_t handle, uint32_t timeout_ms, char *err_buf, size_t err_cap) {
    (void)handle;
    (void)timeout_ms;
    if (err_buf != NULL && err_cap > 0) {
        snprintf(err_buf, err_cap, "Virtualization.framework requires macOS");
    }
    return -ENOSYS;
}

int32_t bc_vz_vm_connect_vsock(uint64_t handle, uint32_t port, uint32_t timeout_ms, char *err_buf, size_t err_cap) {
    (void)handle;
    (void)port;
    (void)timeout_ms;
    if (err_buf != NULL && err_cap > 0) {
        snprintf(err_buf, err_cap, "Virtualization.framework requires macOS");
    }
    return -ENOSYS;
}

int32_t bc_vz_vm_set_balloon_target(uint64_t handle, uint64_t target_bytes) {
    (void)handle;
    (void)target_bytes;
    return -ENOSYS;
}

uint64_t bc_vz_vm_get_balloon_target(uint64_t handle) {
    (void)handle;
    return 0;
}

int32_t bc_vz_rosetta_availability(void) {
    return BC_VZ_ROSETTA_NOT_SUPPORTED;
}

int32_t bc_vz_vm_rosetta_enabled(uint64_t handle) {
    (void)handle;
    return 0;
}

int32_t bc_vz_vm_stop(uint64_t handle, uint32_t timeout_ms) {
    (void)handle;
    (void)timeout_ms;
    return -ENOSYS;
}

void bc_vz_vm_destroy(uint64_t handle) {
    (void)handle;
}
