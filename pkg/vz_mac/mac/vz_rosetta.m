/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#import <Foundation/Foundation.h>
#import <Virtualization/Virtualization.h>
#include <stdio.h>
#include <sys/stat.h>

#include "vz_bridge.h"

static void bc_share_copy_err(char *err_buf, size_t err_cap, const char *msg) {
    if (err_buf == NULL || err_cap == 0) {
        return;
    }
    snprintf(err_buf, err_cap, "%s", msg != NULL ? msg : "");
}

BOOL bc_vz_add_virtiofs_share(
    NSMutableArray<VZDirectorySharingDeviceConfiguration *> *arr,
    const char *dir_path,
    const char *tag,
    char *err_buf,
    size_t err_cap
) {
    if (dir_path == NULL || dir_path[0] == '\0') {
        return YES;
    }
    if (tag == NULL || tag[0] == '\0') {
        bc_share_copy_err(err_buf, err_cap, "share_dir specified with empty share_tag");
        return NO;
    }
    struct stat st;
    if (stat(dir_path, &st) != 0 || !S_ISDIR(st.st_mode)) {
        bc_share_copy_err(err_buf, err_cap, "share_dir does not exist or is not a directory");
        return NO;
    }
    NSString *dirNs = [NSString stringWithUTF8String:dir_path];
    NSString *tagNs = [NSString stringWithUTF8String:tag];
    if (dirNs == nil || tagNs == nil) {
        bc_share_copy_err(err_buf, err_cap, "invalid UTF-8 in share_dir or share_tag");
        return NO;
    }
    NSError *tagErr = nil;
    if (![VZVirtioFileSystemDeviceConfiguration validateTag:tagNs error:&tagErr]) {
        const char *desc = tagErr != nil ? tagErr.localizedDescription.UTF8String : "invalid share tag";
        bc_share_copy_err(err_buf, err_cap, desc != NULL ? desc : "invalid share tag");
        return NO;
    }
    VZSharedDirectory *sharedDir =
        [[VZSharedDirectory alloc] initWithURL:[NSURL fileURLWithPath:dirNs] readOnly:NO];
    VZSingleDirectoryShare *share = [[VZSingleDirectoryShare alloc] initWithDirectory:sharedDir];
    VZVirtioFileSystemDeviceConfiguration *fsCfg =
        [[VZVirtioFileSystemDeviceConfiguration alloc] initWithTag:tagNs];
    fsCfg.share = share;
    [arr addObject:fsCfg];
    return YES;
}

int32_t bc_vz_rosetta_availability(void) {
#if defined(__aarch64__)
    if (@available(macOS 13.0, *)) {
        VZLinuxRosettaAvailability avail = VZLinuxRosettaDirectoryShare.availability;
        if (avail == VZLinuxRosettaAvailabilityInstalled) {
            return BC_VZ_ROSETTA_INSTALLED;
        }
        if (avail == VZLinuxRosettaAvailabilityNotInstalled) {
            return BC_VZ_ROSETTA_NOT_INSTALLED;
        }
        return BC_VZ_ROSETTA_NOT_SUPPORTED;
    }
#endif
    return BC_VZ_ROSETTA_NOT_SUPPORTED;
}

BOOL bc_vz_try_attach_rosetta(NSMutableArray<VZDirectorySharingDeviceConfiguration *> *arr) {
#if defined(__aarch64__)
    if (@available(macOS 13.0, *)) {
        if (VZLinuxRosettaDirectoryShare.availability != VZLinuxRosettaAvailabilityInstalled) {
            return NO;
        }
        NSError *err = nil;
        VZLinuxRosettaDirectoryShare *share = [[VZLinuxRosettaDirectoryShare alloc] initWithError:&err];
        if (share == nil || err != nil) {
            return NO;
        }
        VZVirtioFileSystemDeviceConfiguration *fsCfg =
            [[VZVirtioFileSystemDeviceConfiguration alloc] initWithTag:@"rosetta"];
        fsCfg.share = share;
        [arr addObject:fsCfg];
        return YES;
    }
#else
    (void)arr;
#endif
    return NO;
}
