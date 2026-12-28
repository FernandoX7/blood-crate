/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#import <Foundation/Foundation.h>
#import <Virtualization/Virtualization.h>
#include <dispatch/dispatch.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include "vz_bridge.h"

static void bc_copy_err(char *err_buf, size_t err_cap, const char *msg) {
    if (err_buf == NULL || err_cap == 0) {
        return;
    }
    if (msg == NULL) {
        err_buf[0] = '\0';
        return;
    }
    snprintf(err_buf, err_cap, "%s", msg);
}

static void bc_copy_nserror(char *err_buf, size_t err_cap, NSError *err) {
    if (err == nil) {
        bc_copy_err(err_buf, err_cap, "unknown Virtualization error");
        return;
    }
    const char *desc = err.localizedDescription.UTF8String;
    bc_copy_err(err_buf, err_cap, desc != NULL ? desc : "Virtualization error");
}

static int bc_configure_fd_nonblock(int fd) {
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags >= 0) {
        (void)fcntl(fd, F_SETFL, flags | O_NONBLOCK);
    }
    int fdflags = fcntl(fd, F_GETFD, 0);
    if (fdflags >= 0) {
        (void)fcntl(fd, F_SETFD, fdflags | FD_CLOEXEC);
    }
    int one = 1;
    (void)setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
    return 0;
}

@interface BcVmBox : NSObject
@property (nonatomic, strong) VZVirtualMachine *vm;
@property (nonatomic, strong) dispatch_queue_t queue;
@property (nonatomic, assign) int consoleReadFd;
@property (nonatomic, assign) int consoleWriteFd;
@end

@implementation BcVmBox
- (void)dealloc {
    if (self.consoleReadFd >= 0) {
        close(self.consoleReadFd);
        self.consoleReadFd = -1;
    }
    if (self.consoleWriteFd >= 0) {
        close(self.consoleWriteFd);
        self.consoleWriteFd = -1;
    }
}
@end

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
) {
    @autoreleasepool {
        if (kernel_path == NULL || kernel_path[0] == '\0' || initrd_path == NULL || initrd_path[0] == '\0') {
            bc_copy_err(err_buf, err_cap, "null or empty kernel/initrd path");
            return 0;
        }

        int out_pipe[2] = { -1, -1 };
        int in_pipe[2] = { -1, -1 };
        if (pipe(out_pipe) != 0) {
            bc_copy_err(err_buf, err_cap, "pipe(out) failed");
            return 0;
        }
        if (pipe(in_pipe) != 0) {
            close(out_pipe[0]);
            close(out_pipe[1]);
            bc_copy_err(err_buf, err_cap, "pipe(in) failed");
            return 0;
        }
        bc_configure_fd_nonblock(out_pipe[0]);
        bc_configure_fd_nonblock(in_pipe[1]);

        VZVirtualMachineConfiguration *vzCfg = [[VZVirtualMachineConfiguration alloc] init];
        vzCfg.CPUCount = (NSUInteger)cpus;
        vzCfg.memorySize = memory_bytes;

        NSURL *kernelUrl = [NSURL fileURLWithPath:[NSString stringWithUTF8String:kernel_path]];
        VZLinuxBootLoader *boot = [[VZLinuxBootLoader alloc] initWithKernelURL:kernelUrl];
        boot.initialRamdiskURL = [NSURL fileURLWithPath:[NSString stringWithUTF8String:initrd_path]];
        if (cmdline != NULL && cmdline[0] != '\0') {
            boot.commandLine = [NSString stringWithUTF8String:cmdline];
        }
        vzCfg.bootLoader = boot;

        /* Serial console over VirtioConsole (hvc0). */
        NSFileHandle *guestRead = [[NSFileHandle alloc] initWithFileDescriptor:in_pipe[0] closeOnDealloc:YES];
        NSFileHandle *guestWrite = [[NSFileHandle alloc] initWithFileDescriptor:out_pipe[1] closeOnDealloc:YES];
        VZFileHandleSerialPortAttachment *serialAtt =
            [[VZFileHandleSerialPortAttachment alloc] initWithFileHandleForReading:guestRead
                                                              fileHandleForWriting:guestWrite];
        VZVirtioConsoleDeviceSerialPortConfiguration *serialCfg =
            [[VZVirtioConsoleDeviceSerialPortConfiguration alloc] init];
        serialCfg.attachment = serialAtt;
        vzCfg.serialPorts = @[serialCfg];

        /* Entropy so Linux CRNG initializes immediately. */
        VZVirtioEntropyDeviceConfiguration *entropyCfg = [[VZVirtioEntropyDeviceConfiguration alloc] init];
        vzCfg.entropyDevices = @[entropyCfg];

        /* VirtioSocket (vsock) for host <-> guest RPC. */
        VZVirtioSocketDeviceConfiguration *vsockCfg = [[VZVirtioSocketDeviceConfiguration alloc] init];
        vzCfg.socketDevices = @[vsockCfg];

        /* Traditional memory balloon for host physical RAM reclaim. */
        VZVirtioTraditionalMemoryBalloonDeviceConfiguration *balloonCfg =
            [[VZVirtioTraditionalMemoryBalloonDeviceConfiguration alloc] init];
        vzCfg.memoryBalloonDevices = @[balloonCfg];

        /* Optional VirtioFS directory share. */
        if (share_dir != NULL && share_dir[0] != '\0' &&
            share_tag != NULL && share_tag[0] != '\0') {
            NSString *tag = [NSString stringWithUTF8String:share_tag];
            NSError *tagErr = nil;
            if (![VZVirtioFileSystemDeviceConfiguration validateTag:tag error:&tagErr]) {
                close(out_pipe[0]);
                close(in_pipe[1]);
                bc_copy_nserror(err_buf, err_cap, tagErr);
                return 0;
            }
            NSURL *shareUrl = [NSURL fileURLWithPath:[NSString stringWithUTF8String:share_dir]];
            VZSharedDirectory *sharedDir = [[VZSharedDirectory alloc] initWithURL:shareUrl readOnly:NO];
            VZSingleDirectoryShare *share = [[VZSingleDirectoryShare alloc] initWithDirectory:sharedDir];
            VZVirtioFileSystemDeviceConfiguration *fsCfg =
                [[VZVirtioFileSystemDeviceConfiguration alloc] initWithTag:tag];
            fsCfg.share = share;
            vzCfg.directorySharingDevices = @[fsCfg];
        }

        NSError *valErr = nil;
        if (![vzCfg validateWithError:&valErr]) {
            close(out_pipe[0]);
            close(in_pipe[1]);
            bc_copy_nserror(err_buf, err_cap, valErr);
            return 0;
        }

        dispatch_queue_t queue = dispatch_queue_create("com.bloodcrate.vmm.serial", DISPATCH_QUEUE_SERIAL);
        VZVirtualMachine *vm = [[VZVirtualMachine alloc] initWithConfiguration:vzCfg queue:queue];
        if (vm == nil) {
            close(out_pipe[0]);
            close(in_pipe[1]);
            bc_copy_err(err_buf, err_cap, "VZVirtualMachine init returned nil");
            return 0;
        }

        BcVmBox *box = [[BcVmBox alloc] init];
        box.vm = vm;
        box.queue = queue;
        box.consoleReadFd = out_pipe[0];
        box.consoleWriteFd = in_pipe[1];

        return (uint64_t)(uintptr_t)CFBridgingRetain(box);
    }
}

int32_t bc_vz_vm_take_console_read_fd(uint64_t handle) {
    if (handle == 0) {
        return -EBADF;
    }
    @autoreleasepool {
        BcVmBox *box = (__bridge BcVmBox *)(void *)(uintptr_t)handle;
        int fd = box.consoleReadFd;
        if (fd < 0) {
            return -EBADF;
        }
        box.consoleReadFd = -1;
        return fd;
    }
}

int32_t bc_vz_vm_start(uint64_t handle, uint32_t timeout_ms, char *err_buf, size_t err_cap) {
    if (handle == 0) {
        bc_copy_err(err_buf, err_cap, "invalid VM handle");
        return -EINVAL;
    }
    @autoreleasepool {
        BcVmBox *box = (__bridge BcVmBox *)(void *)(uintptr_t)handle;
        dispatch_semaphore_t sem = dispatch_semaphore_create(0);
        __block int32_t rc = 0;
        __block NSString *errMsg = nil;

        dispatch_async(box.queue, ^{
            [box.vm startWithCompletionHandler:^(NSError * _Nullable err) {
                if (err != nil) {
                    rc = -1;
                    errMsg = err.localizedDescription;
                }
                dispatch_semaphore_signal(sem);
            }];
        });

        dispatch_time_t deadline = dispatch_time(DISPATCH_TIME_NOW, (int64_t)timeout_ms * NSEC_PER_MSEC);
        if (dispatch_semaphore_wait(sem, deadline) != 0) {
            bc_copy_err(err_buf, err_cap, "VM start timed out");
            return -ETIMEDOUT;
        }
        if (rc != 0) {
            bc_copy_err(err_buf, err_cap, errMsg != nil ? errMsg.UTF8String : "VM start failed");
        }
        return rc;
    }
}

int32_t bc_vz_vm_connect_vsock(uint64_t handle, uint32_t port, uint32_t timeout_ms, char *err_buf, size_t err_cap) {
    if (handle == 0) {
        bc_copy_err(err_buf, err_cap, "invalid VM handle");
        return -EINVAL;
    }
    @autoreleasepool {
        BcVmBox *box = (__bridge BcVmBox *)(void *)(uintptr_t)handle;
        dispatch_semaphore_t sem = dispatch_semaphore_create(0);
        __block int32_t dup_fd = -ECONNREFUSED;
        __block NSString *errMsg = nil;

        dispatch_async(box.queue, ^{
            VZVirtioSocketDevice *dev = (VZVirtioSocketDevice *)box.vm.socketDevices.firstObject;
            if (dev == nil) {
                dup_fd = -ENODEV;
                errMsg = @"no VZVirtioSocketDevice attached";
                dispatch_semaphore_signal(sem);
                return;
            }
            [dev connectToPort:port completionHandler:^(VZVirtioSocketConnection * _Nullable conn, NSError * _Nullable err) {
                if (err != nil || conn == nil) {
                    dup_fd = -ECONNREFUSED;
                    errMsg = err != nil ? err.localizedDescription : @"null vsock connection";
                } else {
                    /* dup() BEFORE ARC releases conn so closing conn never invalidates Blood's std.os.Fd. */
                    int raw = conn.fileDescriptor;
                    int cloned = dup(raw);
                    if (cloned < 0) {
                        dup_fd = -errno;
                        errMsg = @"dup(vsock fd) failed";
                    } else {
                        bc_configure_fd_nonblock(cloned);
                        dup_fd = cloned;
                    }
                }
                dispatch_semaphore_signal(sem);
            }];
        });

        dispatch_time_t deadline = dispatch_time(DISPATCH_TIME_NOW, (int64_t)timeout_ms * NSEC_PER_MSEC);
        if (dispatch_semaphore_wait(sem, deadline) != 0) {
            bc_copy_err(err_buf, err_cap, "vsock connect timed out");
            return -ETIMEDOUT;
        }
        if (dup_fd < 0) {
            bc_copy_err(err_buf, err_cap, errMsg != nil ? errMsg.UTF8String : "vsock connect failed");
        }
        return dup_fd;
    }
}

int32_t bc_vz_vm_set_balloon_target(uint64_t handle, uint64_t target_bytes) {
    if (handle == 0) {
        return -EINVAL;
    }
    @autoreleasepool {
        BcVmBox *box = (__bridge BcVmBox *)(void *)(uintptr_t)handle;
        __block int32_t rc = 0;
        dispatch_sync(box.queue, ^{
            VZVirtioTraditionalMemoryBalloonDevice *dev =
                (VZVirtioTraditionalMemoryBalloonDevice *)box.vm.memoryBalloonDevices.firstObject;
            if (dev == nil) {
                rc = -ENODEV;
                return;
            }
            dev.targetVirtualMachineMemorySize = target_bytes;
        });
        return rc;
    }
}

uint64_t bc_vz_vm_get_balloon_target(uint64_t handle) {
    if (handle == 0) {
        return 0;
    }
    @autoreleasepool {
        BcVmBox *box = (__bridge BcVmBox *)(void *)(uintptr_t)handle;
        __block uint64_t target = 0;
        dispatch_sync(box.queue, ^{
            VZVirtioTraditionalMemoryBalloonDevice *dev =
                (VZVirtioTraditionalMemoryBalloonDevice *)box.vm.memoryBalloonDevices.firstObject;
            if (dev != nil) {
                target = dev.targetVirtualMachineMemorySize;
            }
        });
        return target;
    }
}

int32_t bc_vz_vm_stop(uint64_t handle, uint32_t timeout_ms) {
    if (handle == 0) {
        return -EINVAL;
    }
    @autoreleasepool {
        BcVmBox *box = (__bridge BcVmBox *)(void *)(uintptr_t)handle;
        dispatch_semaphore_t sem = dispatch_semaphore_create(0);
        __block int32_t rc = 0;

        dispatch_async(box.queue, ^{
            if (box.vm.state == VZVirtualMachineStateStopped) {
                dispatch_semaphore_signal(sem);
                return;
            }
            [box.vm stopWithCompletionHandler:^(NSError * _Nullable err) {
                if (err != nil) {
                    rc = -1;
                }
                dispatch_semaphore_signal(sem);
            }];
        });

        dispatch_time_t deadline = dispatch_time(DISPATCH_TIME_NOW, (int64_t)timeout_ms * NSEC_PER_MSEC);
        if (dispatch_semaphore_wait(sem, deadline) != 0) {
            return -ETIMEDOUT;
        }
        return rc;
    }
}

void bc_vz_vm_destroy(uint64_t handle) {
    if (handle == 0) {
        return;
    }
    @autoreleasepool {
        BcVmBox *box = (__bridge_transfer BcVmBox *)(void *)(uintptr_t)handle;
        (void)box;
    }
}
