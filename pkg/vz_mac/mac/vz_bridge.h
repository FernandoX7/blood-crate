/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#ifndef BLOODCRATE_VZ_BRIDGE_H
#define BLOODCRATE_VZ_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

#define BC_VZ_FLAG_DISK_RO        (1u << 0)
#define BC_VZ_FLAG_ENABLE_NAT     (1u << 1)
#define BC_VZ_FLAG_ENABLE_ROSETTA (1u << 2)

#define BC_VZ_ROSETTA_NOT_SUPPORTED 0
#define BC_VZ_ROSETTA_NOT_INSTALLED 1
#define BC_VZ_ROSETTA_INSTALLED     2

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
);
int32_t bc_vz_vm_take_console_read_fd(uint64_t handle);
int32_t bc_vz_vm_start(uint64_t handle, uint32_t timeout_ms, char *err_buf, size_t err_cap);
int32_t bc_vz_vm_connect_vsock(uint64_t handle, uint32_t port, uint32_t timeout_ms, char *err_buf, size_t err_cap);
int32_t bc_vz_vm_set_balloon_target(uint64_t handle, uint64_t target_bytes);
uint64_t bc_vz_vm_get_balloon_target(uint64_t handle);
int32_t bc_vz_rosetta_availability(void);
int32_t bc_vz_vm_rosetta_enabled(uint64_t handle);
int32_t bc_vz_vm_stop(uint64_t handle, uint32_t timeout_ms);
void bc_vz_vm_destroy(uint64_t handle);

#endif
