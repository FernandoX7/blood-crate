/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#ifndef BLOODCRATE_VZ_BRIDGE_H
#define BLOODCRATE_VZ_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

uint64_t bc_vz_vm_create(
    uint32_t cpus,
    uint64_t memory_bytes,
    const char *kernel_path,
    const char *initrd_path,
    const char *cmdline,
    const char *share_dir,
    const char *share_tag,
    char *err_buf,
    size_t err_cap
);
int32_t bc_vz_vm_take_console_read_fd(uint64_t handle);
int32_t bc_vz_vm_start(uint64_t handle, uint32_t timeout_ms, char *err_buf, size_t err_cap);
int32_t bc_vz_vm_connect_vsock(uint64_t handle, uint32_t port, uint32_t timeout_ms, char *err_buf, size_t err_cap);
int32_t bc_vz_vm_set_balloon_target(uint64_t handle, uint64_t target_bytes);
uint64_t bc_vz_vm_get_balloon_target(uint64_t handle);
int32_t bc_vz_vm_stop(uint64_t handle, uint32_t timeout_ms);
void bc_vz_vm_destroy(uint64_t handle);

#endif
