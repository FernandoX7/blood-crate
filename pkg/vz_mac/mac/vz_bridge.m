/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#import <Foundation/Foundation.h>
#import <Virtualization/Virtualization.h>
#include <dispatch/dispatch.h>
#include <errno.h>
#include <fcntl.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

#include "vz_bridge.h"

@interface BcAsyncGate : NSObject
- (BOOL)claimFinish;
@end

@implementation BcAsyncGate {
    _Atomic bool _finished;
}
- (instancetype)init {
    self = [super init];
    if (self != nil) {
        atomic_init(&_finished, false);
    }
    return self;
}
- (BOOL)claimFinish {
    return !atomic_exchange(&_finished, true);
}
@end

static NSString *bc_nsstring_utf8(const char *s) {
    if (s == NULL) {
        return nil;
    }
    return [NSString stringWithUTF8String:s];
}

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

static void bc_set_cloexec(int fd) {
    int fdflags = fcntl(fd, F_GETFD, 0);
    if (fdflags >= 0) {
        (void)fcntl(fd, F_SETFD, fdflags | FD_CLOEXEC);
    }
}

static int bc_configure_fd_nonblock(int fd) {
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags >= 0) {
        (void)fcntl(fd, F_SETFL, flags | O_NONBLOCK);
    }
    bc_set_cloexec(fd);
    int one = 1;
    if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one)) != 0) {
#ifdef F_SETNOSIGPIPE
        (void)fcntl(fd, F_SETNOSIGPIPE, 1);
#endif
    }
    return 0;
}

@interface BcVmBox : NSObject
@property (nonatomic, strong) VZVirtualMachine *vm;
@property (nonatomic, strong) dispatch_queue_t queue;
@property (nonatomic, assign) int consoleWriteFd;
- (instancetype)initWithConsoleReadFd:(int)readFd;
- (int)takeConsoleReadFd;
@end

@implementation BcVmBox {
    _Atomic int _consoleReadFd;
}
- (instancetype)initWithConsoleReadFd:(int)readFd {
    self = [super init];
    if (self != nil) {
        atomic_init(&_consoleReadFd, readFd);
        _consoleWriteFd = -1;
    }
    return self;
}
- (int)takeConsoleReadFd {
    return atomic_exchange(&_consoleReadFd, -1);
}
- (void)dealloc {
    int readFd = atomic_exchange(&_consoleReadFd, -1);
    if (readFd >= 0) {
        close(readFd);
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
        if (access(kernel_path, R_OK) != 0) {
            bc_copy_err(err_buf, err_cap, "kernel path is not readable");
            return 0;
        }
        if (access(initrd_path, R_OK) != 0) {
            bc_copy_err(err_buf, err_cap, "initrd path is not readable");
            return 0;
        }
        NSString *kernelNs = bc_nsstring_utf8(kernel_path);
        NSString *initrdNs = bc_nsstring_utf8(initrd_path);
        if (kernelNs == nil || initrdNs == nil) {
            bc_copy_err(err_buf, err_cap, "invalid UTF-8 in kernel or initrd path");
            return 0;
        }
        NSString *cmdlineNs = nil;
        if (cmdline != NULL && cmdline[0] != '\0') {
            cmdlineNs = bc_nsstring_utf8(cmdline);
            if (cmdlineNs == nil) {
                bc_copy_err(err_buf, err_cap, "invalid UTF-8 in cmdline");
                return 0;
            }
        }
        NSString *shareDirNs = nil;
        NSString *shareTagNs = nil;
        if (share_dir != NULL && share_dir[0] != '\0') {
            if (share_tag == NULL || share_tag[0] == '\0') {
                bc_copy_err(err_buf, err_cap, "share_dir specified with empty share_tag");
                return 0;
            }
            struct stat st;
            if (stat(share_dir, &st) != 0 || !S_ISDIR(st.st_mode)) {
                bc_copy_err(err_buf, err_cap, "share_dir does not exist or is not a directory");
                return 0;
            }
            shareDirNs = bc_nsstring_utf8(share_dir);
            shareTagNs = bc_nsstring_utf8(share_tag);
            if (shareDirNs == nil || shareTagNs == nil) {
                bc_copy_err(err_buf, err_cap, "invalid UTF-8 in share_dir or share_tag");
                return 0;
            }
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
        bc_set_cloexec(out_pipe[1]);
        bc_set_cloexec(in_pipe[0]);

        VZVirtualMachineConfiguration *vzCfg = [[VZVirtualMachineConfiguration alloc] init];
        vzCfg.CPUCount = (NSUInteger)cpus;
        vzCfg.memorySize = memory_bytes;

        NSURL *kernelUrl = [NSURL fileURLWithPath:kernelNs];
        VZLinuxBootLoader *boot = [[VZLinuxBootLoader alloc] initWithKernelURL:kernelUrl];
        boot.initialRamdiskURL = [NSURL fileURLWithPath:initrdNs];
        if (cmdlineNs != nil) {
            boot.commandLine = cmdlineNs;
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
        if (shareDirNs != nil && shareTagNs != nil) {
            NSError *tagErr = nil;
            if (![VZVirtioFileSystemDeviceConfiguration validateTag:shareTagNs error:&tagErr]) {
                close(out_pipe[0]);
                close(in_pipe[1]);
                bc_copy_nserror(err_buf, err_cap, tagErr);
                return 0;
            }
            NSURL *shareUrl = [NSURL fileURLWithPath:shareDirNs];
            VZSharedDirectory *sharedDir = [[VZSharedDirectory alloc] initWithURL:shareUrl readOnly:NO];
            VZSingleDirectoryShare *share = [[VZSingleDirectoryShare alloc] initWithDirectory:sharedDir];
            VZVirtioFileSystemDeviceConfiguration *fsCfg =
                [[VZVirtioFileSystemDeviceConfiguration alloc] initWithTag:shareTagNs];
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

        BcVmBox *box = [[BcVmBox alloc] initWithConsoleReadFd:out_pipe[0]];
        box.vm = vm;
        box.queue = queue;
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
        int fd = [box takeConsoleReadFd];
        return fd >= 0 ? fd : -EBADF;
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
        BcAsyncGate *gate = [[BcAsyncGate alloc] init];
        __block int32_t rc = 0;
        __block NSString *errMsg = nil;

        dispatch_async(box.queue, ^{
            [box.vm startWithCompletionHandler:^(NSError * _Nullable err) {
                if (![gate claimFinish]) {
                    return;
                }
                if (err != nil) {
                    rc = -1;
                    errMsg = err.localizedDescription;
                }
                dispatch_semaphore_signal(sem);
            }];
        });

        dispatch_time_t deadline = dispatch_time(DISPATCH_TIME_NOW, (int64_t)timeout_ms * NSEC_PER_MSEC);
        if (dispatch_semaphore_wait(sem, deadline) != 0) {
            if ([gate claimFinish]) {
                bc_copy_err(err_buf, err_cap, "VM start timed out");
                return -ETIMEDOUT;
            }
            dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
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
        BcAsyncGate *gate = [[BcAsyncGate alloc] init];
        __block int32_t dup_fd = -ECONNREFUSED;
        __block NSString *errMsg = nil;

        dispatch_async(box.queue, ^{
            VZVirtioSocketDevice *dev = (VZVirtioSocketDevice *)box.vm.socketDevices.firstObject;
            if (dev == nil) {
                if ([gate claimFinish]) {
                    dup_fd = -ENODEV;
                    errMsg = @"no VZVirtioSocketDevice attached";
                    dispatch_semaphore_signal(sem);
                }
                return;
            }
            [dev connectToPort:port completionHandler:^(VZVirtioSocketConnection * _Nullable conn, NSError * _Nullable err) {
                if (![gate claimFinish]) {
                    return;
                }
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
            if ([gate claimFinish]) {
                bc_copy_err(err_buf, err_cap, "vsock connect timed out");
                return -ETIMEDOUT;
            }
            dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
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
        BcAsyncGate *gate = [[BcAsyncGate alloc] init];
        __block int32_t rc = 0;

        dispatch_async(box.queue, ^{
            if (box.vm.state == VZVirtualMachineStateStopped || !box.vm.canStop) {
                if ([gate claimFinish]) {
                    dispatch_semaphore_signal(sem);
                }
                return;
            }
            [box.vm stopWithCompletionHandler:^(NSError * _Nullable err) {
                if (![gate claimFinish]) {
                    return;
                }
                if (err != nil) {
                    rc = -1;
                }
                dispatch_semaphore_signal(sem);
            }];
        });

        dispatch_time_t deadline = dispatch_time(DISPATCH_TIME_NOW, (int64_t)timeout_ms * NSEC_PER_MSEC);
        if (dispatch_semaphore_wait(sem, deadline) != 0) {
            if ([gate claimFinish]) {
                return -ETIMEDOUT;
            }
            dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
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
        dispatch_queue_t q = box.queue;
        if (q != nil) {
            dispatch_sync(q, ^{
                box.vm = nil;
            });
        } else {
            box.vm = nil;
        }
    }
}
