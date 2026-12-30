/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <Block.h>
#include <dispatch/dispatch.h>
#include <errno.h>
#include <fcntl.h>
#include <objc/message.h>
#include <objc/objc.h>
#include <objc/runtime.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "sys_darwin.h"

extern void *objc_autoreleasePoolPush(void);
extern void objc_autoreleasePoolPop(void *pool);
extern void bc_updater_stop_daemon_and_vmm_bounded(const char *data_dir, int max_wait_ms);
extern int bc_updater_valid_feed_url(const char *s);
extern int bc_updater_valid_ed_key(const char *s);

#define BC_UPD_DEV_BUILD 0
#define BC_UPD_READY 1
#define BC_UPD_LOAD_FAILED 2
#define BC_UPD_Q_CAP 16
#define BC_UPD_EV_MAX 64
#define BC_UPD_FEED_MAX 512
#define BC_UPD_PATH_MAX 1024
typedef unsigned long (*BcShouldTerminateFn)(id, SEL, id);
static pthread_mutex_t g_upd_mu = PTHREAD_MUTEX_INITIALIZER;
static char g_upd_queue[BC_UPD_Q_CAP][BC_UPD_EV_MAX];
static size_t g_upd_q_head = 0, g_upd_q_tail = 0, g_upd_q_count = 0;
static int g_upd_wake_rfd = -1;
static _Atomic int g_upd_wake_wfd = -1;
static int g_upd_prepared = 0, g_upd_can_load = 0, g_upd_started = 0;
static _Atomic int g_upd_status = BC_UPD_DEV_BUILD, g_upd_relaunching = 0, g_upd_teardown_done = 0, g_upd_teardown_in_flight = 0;
static char g_upd_data_dir[BC_UPD_PATH_MAX], g_upd_feed_url[BC_UPD_FEED_MAX], g_upd_fw_path[BC_UPD_PATH_MAX];
static id g_upd_delegate = nil, g_upd_controller = nil, g_upd_menu_target = nil, g_app_menu_check_item = nil;
static Class g_swizzled_delegate_cls = Nil;
static BcShouldTerminateFn g_orig_should_terminate = NULL;

static void bc_upd_set_fd_nb_cloexec(int fd) {
    int fl = fcntl(fd, F_GETFL, 0);
    if (fl >= 0) (void)fcntl(fd, F_SETFL, fl | O_NONBLOCK);
    int fdfl = fcntl(fd, F_GETFD, 0);
    if (fdfl >= 0) (void)fcntl(fd, F_SETFD, fdfl | FD_CLOEXEC);
}

static id bc_upd_nsstring(const char *utf8) {
    Class cls = objc_getClass("NSString");
    return cls != Nil ? ((id (*)(Class, SEL, const char *))objc_msgSend)(cls, sel_registerName("stringWithUTF8String:"), utf8 != NULL ? utf8 : "") : nil;
}

static const char *bc_upd_utf8(id nsstr) {
    if (nsstr == nil) return NULL;
    SEL utf8_sel = sel_registerName("UTF8String");
    if (!((BOOL (*)(id, SEL, SEL))objc_msgSend)(nsstr, sel_registerName("respondsToSelector:"), utf8_sel)) return NULL;
    return ((const char *(*)(id, SEL))objc_msgSend)(nsstr, utf8_sel);
}

static void bc_upd_enqueue(const char *ev_utf8) {
    if (ev_utf8 == NULL || ev_utf8[0] == '\0') return;
    pthread_mutex_lock(&g_upd_mu);
    if (g_upd_q_count < BC_UPD_Q_CAP) {
        size_t len = strlen(ev_utf8);
        if (len >= BC_UPD_EV_MAX) len = BC_UPD_EV_MAX - 1;
        memcpy(g_upd_queue[g_upd_q_tail], ev_utf8, len);
        g_upd_queue[g_upd_q_tail][len] = '\0';
        g_upd_q_tail = (g_upd_q_tail + 1) % BC_UPD_Q_CAP;
        g_upd_q_count++;
    }
    int wfd = atomic_load_explicit(&g_upd_wake_wfd, memory_order_acquire);
    if (wfd >= 0) {
        uint8_t byte = 1u;
        ssize_t unused = write(wfd, &byte, 1);
        (void)unused;
    }
    pthread_mutex_unlock(&g_upd_mu);
}

static unsigned long bc_swizzled_should_terminate(id self, SEL _cmd, id sender) {
    if (atomic_load_explicit(&g_upd_relaunching, memory_order_acquire) != 0) return 1UL; /* NSTerminateNow */
    return g_orig_should_terminate != NULL ? g_orig_should_terminate(self, _cmd, sender) : 1UL;
}

static void bc_ensure_terminate_swizzle(void) {
    Class app_cls = objc_getClass("NSApplication");
    if (app_cls == Nil) return;
    id app = ((id (*)(Class, SEL))objc_msgSend)(app_cls, sel_registerName("sharedApplication"));
    id del = app != nil ? ((id (*)(id, SEL))objc_msgSend)(app, sel_registerName("delegate")) : nil;
    Class del_cls = del != nil ? object_getClass(del) : Nil;
    if (del_cls == Nil || del_cls == g_swizzled_delegate_cls) return;
    Method m = class_getInstanceMethod(del_cls, sel_registerName("applicationShouldTerminate:"));
    if (m != NULL) {
        g_orig_should_terminate = (BcShouldTerminateFn)method_setImplementation(m, (IMP)bc_swizzled_should_terminate);
        g_swizzled_delegate_cls = del_cls;
    }
}

/* --- SPUUpdaterDelegate callbacks (pure libobjc, zero telemetry, safe VM/daemon teardown) --- */

static id bc_del_feed_url(id s, SEL c, id u) { (void)s; (void)c; (void)u; return bc_upd_nsstring(g_upd_feed_url); }
static id bc_del_allowed_channels(id s, SEL c, id u) {
    (void)s; (void)c; (void)u;
    Class cls = objc_getClass("NSSet");
    return cls != Nil ? ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("set")) : nil;
}
static id bc_del_feed_params(id s, SEL c, id u, BOOL sp) {
    (void)s; (void)c; (void)u; (void)sp;
    Class cls = objc_getClass("NSArray");
    return cls != Nil ? ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("array")) : nil;
}
static id bc_del_allowed_profile_keys(id s, SEL c, id u) {
    (void)s; (void)c; (void)u;
    Class cls = objc_getClass("NSArray");
    return cls != Nil ? ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("array")) : nil;
}
static void bc_del_will_download(id s, SEL c, id u, id item, id req) {
    (void)s; (void)c; (void)u; (void)item;
    if (req != nil) ((void (*)(id, SEL, double))objc_msgSend)(req, sel_registerName("setTimeoutInterval:"), 60.0);
}

static BOOL bc_del_should_postpone_relaunch(id s, SEL c, id u, id item, void (^install_handler)(void)) {
    (void)s; (void)c; (void)u; (void)item;
    if (install_handler == NULL) return NO;
    if (atomic_exchange_explicit(&g_upd_teardown_in_flight, 1, memory_order_acq_rel) != 0) return NO;
    atomic_store_explicit(&g_upd_teardown_done, 0, memory_order_release);
    bc_upd_enqueue("relaunch_pending");
    void (^copied_handler)(void) = Block_copy(install_handler);
    if (copied_handler == NULL) {
        atomic_store_explicit(&g_upd_teardown_in_flight, 0, memory_order_release);
        return NO;
    }

    char data_dir_copy[BC_UPD_PATH_MAX];
    pthread_mutex_lock(&g_upd_mu);
    memcpy(data_dir_copy, g_upd_data_dir, sizeof(data_dir_copy));
    pthread_mutex_unlock(&g_upd_mu);
    char *dir_heap = strdup(data_dir_copy);
    if (dir_heap == NULL) {
        bc_updater_stop_daemon_and_vmm_bounded(data_dir_copy, 12000);
        atomic_store_explicit(&g_upd_teardown_done, 1, memory_order_release);
        atomic_store_explicit(&g_upd_teardown_in_flight, 0, memory_order_release);
        bc_ensure_terminate_swizzle();
        atomic_store_explicit(&g_upd_relaunching, 1, memory_order_release);
        copied_handler();
        Block_release(copied_handler);
        return YES;
    }

    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        bc_updater_stop_daemon_and_vmm_bounded(dir_heap, 12000);
        atomic_store_explicit(&g_upd_teardown_done, 1, memory_order_release);
        atomic_store_explicit(&g_upd_teardown_in_flight, 0, memory_order_release);
        free(dir_heap);
        dispatch_async(dispatch_get_main_queue(), ^{
            bc_ensure_terminate_swizzle();
            atomic_store_explicit(&g_upd_relaunching, 1, memory_order_release);
            copied_handler();
            Block_release(copied_handler);
        });
    });
    return YES;
}

static BOOL bc_del_should_relaunch(id s, SEL c, id u) { (void)s; (void)c; (void)u; return YES; }

static void bc_upd_teardown_once_sync(int wait_ms) {
    if (atomic_load_explicit(&g_upd_teardown_done, memory_order_acquire) != 0) return;
    char data_dir_copy[BC_UPD_PATH_MAX];
    pthread_mutex_lock(&g_upd_mu);
    memcpy(data_dir_copy, g_upd_data_dir, sizeof(data_dir_copy));
    pthread_mutex_unlock(&g_upd_mu);
    bc_updater_stop_daemon_and_vmm_bounded(data_dir_copy, wait_ms);
    atomic_store_explicit(&g_upd_teardown_done, 1, memory_order_release);
}

static void bc_del_will_install(id s, SEL c, id u, id item) {
    (void)s; (void)c; (void)u; (void)item;
    bc_upd_teardown_once_sync(8000);
}

static void bc_del_will_relaunch(id s, SEL c, id u) {
    (void)s; (void)c; (void)u;
    bc_ensure_terminate_swizzle();
    atomic_store_explicit(&g_upd_relaunching, 1, memory_order_release);
    bc_upd_teardown_once_sync(8000);
}

static void bc_del_did_abort(id s, SEL c, id u, id err) {
    (void)s; (void)c; (void)u; (void)err;
    atomic_store_explicit(&g_upd_relaunching, 0, memory_order_release);
    atomic_store_explicit(&g_upd_teardown_done, 0, memory_order_release);
    atomic_store_explicit(&g_upd_teardown_in_flight, 0, memory_order_release);
    bc_upd_enqueue("relaunch_cleared");
}

static void bc_del_did_finish_cycle(id s, SEL c, id u, long ct, id err) {
    (void)s; (void)c; (void)u; (void)ct; (void)err;
    if (atomic_load_explicit(&g_upd_relaunching, memory_order_acquire) == 0) {
        atomic_store_explicit(&g_upd_teardown_done, 0, memory_order_release);
        bc_upd_enqueue("relaunch_cleared");
    } else {
        bc_upd_enqueue("state_changed");
    }
}

static void bc_upd_menu_check_imp(id s, SEL c, id sender) { (void)s; (void)c; (void)sender; bc_upd_enqueue("menu_check"); }

static id bc_ensure_upd_delegate(void) {
    if (g_upd_delegate != nil) return g_upd_delegate;
    Class cls = objc_getClass("BloodCrateSparkleDelegate");
    if (cls == Nil) {
        Class sup = objc_getClass("NSObject");
        if (sup == Nil) return nil;
        cls = objc_allocateClassPair(sup, "BloodCrateSparkleDelegate", 0);
        if (cls == Nil) return nil;
        (void)class_addMethod(cls, sel_registerName("feedURLStringForUpdater:"), (IMP)bc_del_feed_url, "@@:@");
        (void)class_addMethod(cls, sel_registerName("allowedChannelsForUpdater:"), (IMP)bc_del_allowed_channels, "@@:@");
        (void)class_addMethod(cls, sel_registerName("feedParametersForUpdater:sendingSystemProfile:"), (IMP)bc_del_feed_params, "@@:@B");
        (void)class_addMethod(cls, sel_registerName("allowedSystemProfileKeysForUpdater:"), (IMP)bc_del_allowed_profile_keys, "@@:@");
        (void)class_addMethod(cls, sel_registerName("updater:willDownloadUpdate:withRequest:"), (IMP)bc_del_will_download, "v@:@@@");
        (void)class_addMethod(cls, sel_registerName("updater:willInstallUpdate:"), (IMP)bc_del_will_install, "v@:@@");
        (void)class_addMethod(cls, sel_registerName("updater:shouldPostponeRelaunchForUpdate:untilInvokingBlock:"), (IMP)bc_del_should_postpone_relaunch, "B@:@@@");
        (void)class_addMethod(cls, sel_registerName("updaterShouldRelaunchApplication:"), (IMP)bc_del_should_relaunch, "B@:@");
        (void)class_addMethod(cls, sel_registerName("updaterWillRelaunchApplication:"), (IMP)bc_del_will_relaunch, "v@:@");
        (void)class_addMethod(cls, sel_registerName("updater:didAbortWithError:"), (IMP)bc_del_did_abort, "v@:@@");
        (void)class_addMethod(cls, sel_registerName("updater:didFinishUpdateCycleForUpdateCheck:error:"), (IMP)bc_del_did_finish_cycle, "v@:@q@");
        objc_registerClassPair(cls);
    }
    id a = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
    g_upd_delegate = ((id (*)(id, SEL))objc_msgSend)(a, sel_registerName("init"));
    return g_upd_delegate;
}

static id bc_ensure_upd_menu_target(void) {
    if (g_upd_menu_target != nil) return g_upd_menu_target;
    Class cls = objc_getClass("BloodCrateUpdaterMenuTarget");
    if (cls == Nil) {
        Class sup = objc_getClass("NSObject");
        if (sup == Nil) return nil;
        cls = objc_allocateClassPair(sup, "BloodCrateUpdaterMenuTarget", 0);
        if (cls == Nil) return nil;
        (void)class_addMethod(cls, sel_registerName("bcUpdaterMenuCheck:"), (IMP)bc_upd_menu_check_imp, "v@:@");
        objc_registerClassPair(cls);
    }
    id a = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
    g_upd_menu_target = ((id (*)(id, SEL))objc_msgSend)(a, sel_registerName("init"));
    return g_upd_menu_target;
}

int32_t bc_darwin_updater_prepare(const char *data_dir_utf8, uint8_t *build_out, size_t build_cap) {
    pthread_mutex_lock(&g_upd_mu);
    if (data_dir_utf8 != NULL) {
        size_t dlen = strlen(data_dir_utf8);
        if (dlen >= sizeof(g_upd_data_dir)) dlen = sizeof(g_upd_data_dir) - 1;
        memcpy(g_upd_data_dir, data_dir_utf8, dlen);
        g_upd_data_dir[dlen] = '\0';
    }
    if (!g_upd_prepared) {
        int fds[2] = { -1, -1 };
        if (pipe(fds) == 0) {
            bc_upd_set_fd_nb_cloexec(fds[0]);
            bc_upd_set_fd_nb_cloexec(fds[1]);
            g_upd_wake_rfd = fds[0];
            atomic_store_explicit(&g_upd_wake_wfd, fds[1], memory_order_release);
        }
        g_upd_prepared = 1;
    }
    g_upd_can_load = 0;
    g_upd_feed_url[0] = '\0';
    g_upd_fw_path[0] = '\0';
    pthread_mutex_unlock(&g_upd_mu);
    atomic_store_explicit(&g_upd_status, BC_UPD_DEV_BUILD, memory_order_release);

    Class bundle_cls = objc_getClass("NSBundle");
    if (bundle_cls == Nil) return 0;

    void *pool = objc_autoreleasePoolPush();
    int32_t written = 0;
    id main_b = ((id (*)(Class, SEL))objc_msgSend)(bundle_cls, sel_registerName("mainBundle"));
    if (main_b != nil) {
        const char *bid_s = bc_upd_utf8(((id (*)(id, SEL))objc_msgSend)(main_b, sel_registerName("bundleIdentifier")));
        const char *bpath_s = bc_upd_utf8(((id (*)(id, SEL))objc_msgSend)(main_b, sel_registerName("bundlePath")));
        id info = ((id (*)(id, SEL))objc_msgSend)(main_b, sel_registerName("infoDictionary"));
        if (info != nil && build_out != NULL && build_cap > 0) {
            const char *short_s = bc_upd_utf8(((id (*)(id, SEL, id))objc_msgSend)(info, sel_registerName("objectForKey:"), bc_upd_nsstring("CFBundleShortVersionString")));
            const char *bver_s = bc_upd_utf8(((id (*)(id, SEL, id))objc_msgSend)(info, sel_registerName("objectForKey:"), bc_upd_nsstring("CFBundleVersion")));
            if (bver_s != NULL && bver_s[0] != '\0') {
                char ver_buf[128];
                int vn = snprintf(ver_buf, sizeof(ver_buf), "%s\t%s", (short_s != NULL ? short_s : ""), bver_s);
                if (vn > 0) {
                    size_t len = (size_t)vn < build_cap ? (size_t)vn : build_cap;
                    memcpy(build_out, ver_buf, len);
                    written = (int32_t)len;
                }
            }
        }
        if (bid_s != NULL && strcmp(bid_s, "com.bloodcrate.BloodCrate") == 0 && bpath_s != NULL && info != nil) {
            size_t blen = strlen(bpath_s);
            if (blen > 4 && strcmp(bpath_s + blen - 4, ".app") == 0) {
                const char *feed_s = bc_upd_utf8(((id (*)(id, SEL, id))objc_msgSend)(info, sel_registerName("objectForKey:"), bc_upd_nsstring("SUFeedURL")));
                const char *key_s = bc_upd_utf8(((id (*)(id, SEL, id))objc_msgSend)(info, sel_registerName("objectForKey:"), bc_upd_nsstring("SUPublicEDKey")));
                char fw_buf[BC_UPD_PATH_MAX];
                int fn = snprintf(fw_buf, sizeof(fw_buf), "%s/Contents/Frameworks/Sparkle.framework", bpath_s);
                struct stat st;
                if (fn > 0 && fn < (int)sizeof(fw_buf) && lstat(fw_buf, &st) == 0 && S_ISDIR(st.st_mode) &&
                    bc_updater_valid_feed_url(feed_s) && bc_updater_valid_ed_key(key_s)) {
                    pthread_mutex_lock(&g_upd_mu);
                    memcpy(g_upd_feed_url, feed_s, strlen(feed_s) + 1);
                    memcpy(g_upd_fw_path, fw_buf, strlen(fw_buf) + 1);
                    g_upd_can_load = 1;
                    pthread_mutex_unlock(&g_upd_mu);
                }
            }
        }
    }
    objc_autoreleasePoolPop(pool);
    return written;
}

static void bc_upd_start_main(int auto_schedule) {
    bc_ensure_terminate_swizzle();
    if (g_upd_started) return;
    g_upd_started = 1;
    if (!g_upd_can_load) {
        atomic_store_explicit(&g_upd_status, BC_UPD_DEV_BUILD, memory_order_release);
        return;
    }
    void *pool = objc_autoreleasePoolPush();
    Class bcls = objc_getClass("NSBundle");
    id fw_b = bcls != Nil ? ((id (*)(Class, SEL, id))objc_msgSend)(bcls, sel_registerName("bundleWithPath:"), bc_upd_nsstring(g_upd_fw_path)) : nil;
    id load_err = nil;
    BOOL loaded = fw_b != nil && ((BOOL (*)(id, SEL, id *))objc_msgSend)(fw_b, sel_registerName("loadAndReturnError:"), &load_err);
    Class ctrl_cls = loaded ? objc_getClass("SPUStandardUpdaterController") : Nil;
    if (!loaded || ctrl_cls == Nil) {
        atomic_store_explicit(&g_upd_status, BC_UPD_LOAD_FAILED, memory_order_release);
        objc_autoreleasePoolPop(pool);
        return;
    }
    id del = bc_ensure_upd_delegate();
    id a = ((id (*)(Class, SEL))objc_msgSend)(ctrl_cls, sel_registerName("alloc"));
    id ctrl = ((id (*)(id, SEL, BOOL, id, id))objc_msgSend)(
        a, sel_registerName("initWithStartingUpdater:updaterDelegate:userDriverDelegate:"),
        auto_schedule != 0 ? YES : NO, del, nil);
    if (ctrl == nil) {
        atomic_store_explicit(&g_upd_status, BC_UPD_LOAD_FAILED, memory_order_release);
        objc_autoreleasePoolPop(pool);
        return;
    }
    g_upd_controller = ctrl;
    id u = ((id (*)(id, SEL))objc_msgSend)(g_upd_controller, sel_registerName("updater"));
    if (u != nil) ((void (*)(id, SEL, BOOL))objc_msgSend)(u, sel_registerName("setSendsSystemProfile:"), NO);
    atomic_store_explicit(&g_upd_status, BC_UPD_READY, memory_order_release);
    bc_upd_enqueue("state_changed");
    objc_autoreleasePoolPop(pool);
}

int32_t bc_darwin_updater_start(int32_t auto_schedule) {
    if (pthread_main_np() != 0) bc_upd_start_main((int)auto_schedule);
    else dispatch_sync(dispatch_get_main_queue(), ^{ bc_upd_start_main((int)auto_schedule); });
    return (int32_t)atomic_load_explicit(&g_upd_status, memory_order_acquire);
}

int32_t bc_darwin_updater_wake_fd(void) {
    pthread_mutex_lock(&g_upd_mu);
    int fd = g_upd_wake_rfd;
    pthread_mutex_unlock(&g_upd_mu);
    return (int32_t)fd;
}

static int32_t bc_upd_attach_menu_main(const char *check_title_utf8) {
    void *pool = objc_autoreleasePoolPush();
    bc_ensure_terminate_swizzle();
    Class app_cls = objc_getClass("NSApplication");
    Class item_cls = objc_getClass("NSMenuItem");
    if (app_cls == Nil || item_cls == Nil) { objc_autoreleasePoolPop(pool); return -ENOTSUP; }
    id app = ((id (*)(Class, SEL))objc_msgSend)(app_cls, sel_registerName("sharedApplication"));
    id main_menu = app != nil ? ((id (*)(id, SEL))objc_msgSend)(app, sel_registerName("mainMenu")) : nil;
    long count = main_menu != nil ? ((long (*)(id, SEL))objc_msgSend)(main_menu, sel_registerName("numberOfItems")) : 0L;
    id app_item = count > 0L ? ((id (*)(id, SEL, long))objc_msgSend)(main_menu, sel_registerName("itemAtIndex:"), 0L) : nil;
    id app_menu = app_item != nil ? ((id (*)(id, SEL))objc_msgSend)(app_item, sel_registerName("submenu")) : nil;
    if (app_menu == nil) { objc_autoreleasePoolPop(pool); return -EAGAIN; }

    id title_ns = bc_upd_nsstring(check_title_utf8 != NULL ? check_title_utf8 : "Check for Updates...");
    if (g_app_menu_check_item == nil) {
        id target = bc_ensure_upd_menu_target();
        id mi = ((id (*)(Class, SEL))objc_msgSend)(item_cls, sel_registerName("alloc"));
        mi = ((id (*)(id, SEL, id, SEL, id))objc_msgSend)(
            mi, sel_registerName("initWithTitle:action:keyEquivalent:"),
            title_ns, sel_registerName("bcUpdaterMenuCheck:"), bc_upd_nsstring(""));
        ((void (*)(id, SEL, BOOL))objc_msgSend)(mi, sel_registerName("setEnabled:"), YES);
        if (target != nil) ((void (*)(id, SEL, id))objc_msgSend)(mi, sel_registerName("setTarget:"), target);
        id sep = ((id (*)(Class, SEL))objc_msgSend)(item_cls, sel_registerName("separatorItem"));
        ((void (*)(id, SEL, id, long))objc_msgSend)(app_menu, sel_registerName("insertItem:atIndex:"), sep, 0L);
        ((void (*)(id, SEL, id, long))objc_msgSend)(app_menu, sel_registerName("insertItem:atIndex:"), mi, 0L);
        g_app_menu_check_item = mi;
    } else {
        ((void (*)(id, SEL, id))objc_msgSend)(g_app_menu_check_item, sel_registerName("setTitle:"), title_ns);
    }
    objc_autoreleasePoolPop(pool);
    return 0;
}

int32_t bc_darwin_updater_attach_app_menu(const char *check_title_utf8) {
    if (pthread_main_np() != 0) return bc_upd_attach_menu_main(check_title_utf8);
    __block int32_t rc = -EAGAIN;
    char *copy = check_title_utf8 != NULL ? strdup(check_title_utf8) : NULL;
    dispatch_sync(dispatch_get_main_queue(), ^{ rc = bc_upd_attach_menu_main(copy); });
    free(copy);
    return rc;
}

int32_t bc_darwin_updater_status(void) { return (int32_t)atomic_load_explicit(&g_upd_status, memory_order_acquire); }

static id bc_upd_current_updater(void) {
    return g_upd_controller != nil ? ((id (*)(id, SEL))objc_msgSend)(g_upd_controller, sel_registerName("updater")) : nil;
}

static int32_t bc_upd_read_bool_prop(const char *sel_name) {
    if (atomic_load_explicit(&g_upd_status, memory_order_acquire) != BC_UPD_READY) return 0;
    __block int32_t val = 0;
    void (^blk)(void) = ^{
        void *pool = objc_autoreleasePoolPush();
        id u = bc_upd_current_updater();
        if (u != nil) val = ((BOOL (*)(id, SEL))objc_msgSend)(u, sel_registerName(sel_name)) ? 1 : 0;
        objc_autoreleasePoolPop(pool);
    };
    if (pthread_main_np() != 0) blk();
    else dispatch_sync(dispatch_get_main_queue(), blk);
    return val;
}

int32_t bc_darwin_updater_get_auto_checks(void) { return bc_upd_read_bool_prop("automaticallyChecksForUpdates"); }
int32_t bc_darwin_updater_can_check(void) { return bc_upd_read_bool_prop("canCheckForUpdates"); }

int32_t bc_darwin_updater_set_auto_checks(int32_t enabled) {
    if (atomic_load_explicit(&g_upd_status, memory_order_acquire) != BC_UPD_READY) return -ENOTSUP;
    void (^blk)(void) = ^{
        void *pool = objc_autoreleasePoolPush();
        id u = bc_upd_current_updater();
        if (u != nil) ((void (*)(id, SEL, BOOL))objc_msgSend)(u, sel_registerName("setAutomaticallyChecksForUpdates:"), enabled != 0 ? YES : NO);
        objc_autoreleasePoolPop(pool);
    };
    if (pthread_main_np() != 0) blk();
    else dispatch_sync(dispatch_get_main_queue(), blk);
    return 0;
}

int32_t bc_darwin_updater_check_for_updates(void) {
    if (atomic_load_explicit(&g_upd_status, memory_order_acquire) != BC_UPD_READY) return -ENOTSUP;
    void (^blk)(void) = ^{
        void *pool = objc_autoreleasePoolPush();
        Class app_cls = objc_getClass("NSApplication");
        if (app_cls != Nil) {
            id app = ((id (*)(Class, SEL))objc_msgSend)(app_cls, sel_registerName("sharedApplication"));
            if (app != nil) ((void (*)(id, SEL, BOOL))objc_msgSend)(app, sel_registerName("activateIgnoringOtherApps:"), YES);
        }
        if (g_upd_controller != nil) ((void (*)(id, SEL, id))objc_msgSend)(g_upd_controller, sel_registerName("checkForUpdates:"), nil);
        objc_autoreleasePoolPop(pool);
    };
    if (pthread_main_np() != 0) blk();
    else dispatch_async(dispatch_get_main_queue(), blk);
    return 0;
}

int32_t bc_darwin_updater_poll_event(uint8_t *out_buf, size_t out_cap) {
    if (out_buf == NULL || out_cap == 0) return 0;
    pthread_mutex_lock(&g_upd_mu);
    if (g_upd_q_count == 0) {
        if (g_upd_wake_rfd >= 0) bc_darwin_wake_pipe_drain((int32_t)g_upd_wake_rfd);
        pthread_mutex_unlock(&g_upd_mu);
        return 0;
    }
    size_t len = strlen(g_upd_queue[g_upd_q_head]);
    if (len > out_cap) len = out_cap;
    memcpy(out_buf, g_upd_queue[g_upd_q_head], len);
    g_upd_q_head = (g_upd_q_head + 1) % BC_UPD_Q_CAP;
    g_upd_q_count--;
    if (g_upd_q_count == 0 && g_upd_wake_rfd >= 0) bc_darwin_wake_pipe_drain((int32_t)g_upd_wake_rfd);
    pthread_mutex_unlock(&g_upd_mu);
    return (int32_t)len;
}

void bc_darwin_updater_shutdown(void) {
    pthread_mutex_lock(&g_upd_mu);
    int wfd = atomic_exchange_explicit(&g_upd_wake_wfd, -1, memory_order_acq_rel);
    if (wfd >= 0) close(wfd);
    if (g_upd_wake_rfd >= 0) { close(g_upd_wake_rfd); g_upd_wake_rfd = -1; }
    g_upd_q_head = 0; g_upd_q_tail = 0; g_upd_q_count = 0; g_upd_prepared = 0;
    pthread_mutex_unlock(&g_upd_mu);
}
