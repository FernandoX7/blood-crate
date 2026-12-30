/* SPDX-License-Identifier: MIT OR Apache-2.0 */
#include <dispatch/dispatch.h>
#include <errno.h>
#include <fcntl.h>
#include <objc/message.h>
#include <objc/objc.h>
#include <objc/runtime.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

#include "sys_darwin.h"

extern void *objc_autoreleasePoolPush(void);
extern void objc_autoreleasePoolPop(void *pool);

#define BC_MB_QUEUE_CAP 32
#define BC_MB_ACTION_MAX 128

static pthread_mutex_t g_mb_mu = PTHREAD_MUTEX_INITIALIZER;
static char g_mb_queue[BC_MB_QUEUE_CAP][BC_MB_ACTION_MAX];
static size_t g_mb_q_head = 0;
static size_t g_mb_q_tail = 0;
static size_t g_mb_q_count = 0;

static int g_mb_wake_rfd = -1;
static _Atomic int g_mb_wake_wfd = -1;
static int g_mb_initialized = 0;

static id g_status_item = nil;
static id g_menu_target = nil;
static int g_menu_open = 0;
static uint8_t *g_pending_menu = NULL;
static size_t g_pending_menu_len = 0;

static void bc_apply_menu_main(const uint8_t *items_nul, size_t items_len);

static void bc_set_fd_nb_cloexec(int fd) {
    int fl = fcntl(fd, F_GETFL, 0);
    if (fl >= 0) (void)fcntl(fd, F_SETFL, fl | O_NONBLOCK);
    int fdfl = fcntl(fd, F_GETFD, 0);
    if (fdfl >= 0) (void)fcntl(fd, F_SETFD, fdfl | FD_CLOEXEC);
}

int32_t bc_darwin_wake_pipe_open(int32_t *read_fd_out, int32_t *write_fd_out) {
    if (read_fd_out != NULL) *read_fd_out = -1;
    if (write_fd_out != NULL) *write_fd_out = -1;
    int fds[2] = { -1, -1 };
    if (pipe(fds) != 0) return -errno;
    bc_set_fd_nb_cloexec(fds[0]);
    bc_set_fd_nb_cloexec(fds[1]);
    if (read_fd_out != NULL) *read_fd_out = (int32_t)fds[0];
    if (write_fd_out != NULL) *write_fd_out = (int32_t)fds[1];
    return 0;
}

int32_t bc_darwin_wake_pipe_signal(int32_t write_fd) {
    if (write_fd < 0) return -EBADF;
    uint8_t byte = 1u;
    ssize_t n = write((int)write_fd, &byte, 1);
    if (n == 1 || (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK))) return 0;
    return -errno;
}

void bc_darwin_wake_pipe_drain(int32_t read_fd) {
    if (read_fd < 0) return;
    uint8_t buf[64];
    while (read((int)read_fd, buf, sizeof(buf)) > 0) {}
}

void bc_darwin_wake_pipe_close(int32_t read_fd, int32_t write_fd) {
    if (read_fd >= 0) close((int)read_fd);
    if (write_fd >= 0) close((int)write_fd);
}

static id bc_nsstring(const char *utf8) {
    Class cls = objc_getClass("NSString");
    if (cls == Nil) return nil;
    return ((id (*)(Class, SEL, const char *))objc_msgSend)(
        cls, sel_registerName("stringWithUTF8String:"), utf8 != NULL ? utf8 : "");
}

static void bc_enqueue_action(const char *action_utf8) {
    if (action_utf8 == NULL || action_utf8[0] == '\0') return;
    pthread_mutex_lock(&g_mb_mu);
    if (g_mb_q_count < BC_MB_QUEUE_CAP) {
        size_t len = strlen(action_utf8);
        if (len >= BC_MB_ACTION_MAX) len = BC_MB_ACTION_MAX - 1;
        memcpy(g_mb_queue[g_mb_q_tail], action_utf8, len);
        g_mb_queue[g_mb_q_tail][len] = '\0';
        g_mb_q_tail = (g_mb_q_tail + 1) % BC_MB_QUEUE_CAP;
        g_mb_q_count++;
    }
    int wfd = atomic_load_explicit(&g_mb_wake_wfd, memory_order_acquire);
    if (wfd >= 0) {
        uint8_t byte = 1u;
        ssize_t unused = write(wfd, &byte, 1);
        (void)unused;
    }
    pthread_mutex_unlock(&g_mb_mu);
}

static void bc_menu_action_imp(id self, SEL _cmd, id sender) {
    (void)self;
    (void)_cmd;
    if (sender == nil) return;
    id rep = ((id (*)(id, SEL))objc_msgSend)(sender, sel_registerName("representedObject"));
    if (rep == nil) return;
    const char *utf8 = ((const char *(*)(id, SEL))objc_msgSend)(rep, sel_registerName("UTF8String"));
    bc_enqueue_action(utf8);
}

static void bc_menu_will_open_imp(id self, SEL _cmd, id menu) {
    (void)self; (void)_cmd; (void)menu;
    g_menu_open = 1;
}

static void bc_menu_did_close_imp(id self, SEL _cmd, id menu) {
    (void)self; (void)_cmd; (void)menu;
    g_menu_open = 0;
    if (g_pending_menu != NULL && g_pending_menu_len > 0) {
        uint8_t *buf = g_pending_menu;
        size_t len = g_pending_menu_len;
        g_pending_menu = NULL;
        g_pending_menu_len = 0;
        bc_apply_menu_main(buf, len);
        free(buf);
    }
}

static id bc_ensure_menu_target(void) {
    if (g_menu_target != nil) return g_menu_target;
    Class cls = objc_getClass("BloodCrateMenuTarget");
    if (cls == Nil) {
        Class super_cls = objc_getClass("NSObject");
        if (super_cls == Nil) return nil;
        cls = objc_allocateClassPair(super_cls, "BloodCrateMenuTarget", 0);
        if (cls == Nil) return nil;
        (void)class_addMethod(cls, sel_registerName("bcMenuAction:"), (IMP)bc_menu_action_imp, "v@:@");
        (void)class_addMethod(cls, sel_registerName("menuWillOpen:"), (IMP)bc_menu_will_open_imp, "v@:@");
        (void)class_addMethod(cls, sel_registerName("menuDidClose:"), (IMP)bc_menu_did_close_imp, "v@:@");
        objc_registerClassPair(cls);
    }
    id alloced = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
    g_menu_target = ((id (*)(id, SEL))objc_msgSend)(alloced, sel_registerName("init"));
    return g_menu_target;
}

typedef struct {
    double width;
    double height;
} BcSize;

static id bc_load_menubar_template_image(Class img_cls, const char *tooltip) {
    const char *a11y = (tooltip != NULL && tooltip[0] != '\0') ? tooltip : "BloodCrate";
    Class bundle_cls = objc_getClass("NSBundle");
    if (bundle_cls != Nil) {
        id main_b = ((id (*)(Class, SEL))objc_msgSend)(bundle_cls, sel_registerName("mainBundle"));
        if (main_b != nil) {
            id res_path = ((id (*)(id, SEL, id, id))objc_msgSend)(
                main_b, sel_registerName("pathForResource:ofType:"),
                bc_nsstring("MenuBarTemplate"), bc_nsstring("pdf"));
            if (res_path != nil) {
                id raw = ((id (*)(Class, SEL))objc_msgSend)(img_cls, sel_registerName("alloc"));
                id img = ((id (*)(id, SEL, id))objc_msgSend)(raw, sel_registerName("initWithContentsOfFile:"), res_path);
                if (img != nil) {
                    BcSize sz = { 18.0, 18.0 };
                    ((void (*)(id, SEL, BcSize))objc_msgSend)(img, sel_registerName("setSize:"), sz);
                    ((void (*)(id, SEL, BOOL))objc_msgSend)(img, sel_registerName("setTemplate:"), YES);
                    ((void (*)(id, SEL, id))objc_msgSend)(
                        img, sel_registerName("setAccessibilityDescription:"), bc_nsstring(a11y));
                    return ((id (*)(id, SEL))objc_msgSend)(img, sel_registerName("autorelease"));
                }
            }
        }
    }
    id sym = bc_nsstring("shippingbox.fill");
    id desc = bc_nsstring(a11y);
    SEL img_sel = sel_registerName("imageWithSystemSymbolName:accessibilityDescription:");
    if (((BOOL (*)(Class, SEL, SEL))objc_msgSend)(img_cls, sel_registerName("respondsToSelector:"), img_sel)) {
        id img = ((id (*)(Class, SEL, id, id))objc_msgSend)(img_cls, img_sel, sym, desc);
        if (img != nil) {
            ((void (*)(id, SEL, BOOL))objc_msgSend)(img, sel_registerName("setTemplate:"), YES);
            return img;
        }
    }
    return nil;
}

static void bc_setup_status_item_main(const char *title, const char *tooltip) {
    void *pool = objc_autoreleasePoolPush();
    Class app_cls = objc_getClass("NSApplication");
    if (app_cls != Nil) {
        (void)((id (*)(Class, SEL))objc_msgSend)(app_cls, sel_registerName("sharedApplication"));
    }
    Class sb_cls = objc_getClass("NSStatusBar");
    if (sb_cls == Nil) {
        objc_autoreleasePoolPop(pool);
        return;
    }
    id sb = ((id (*)(Class, SEL))objc_msgSend)(sb_cls, sel_registerName("systemStatusBar"));
    if (sb == nil) {
        objc_autoreleasePoolPop(pool);
        return;
    }
    if (g_status_item == nil) {
        id item = ((id (*)(id, SEL, double))objc_msgSend)(sb, sel_registerName("statusItemWithLength:"), -1.0);
        if (item != nil) {
            g_status_item = ((id (*)(id, SEL))objc_msgSend)(item, sel_registerName("retain"));
        }
    }
    if (g_status_item != nil) {
        id btn = ((id (*)(id, SEL))objc_msgSend)(g_status_item, sel_registerName("button"));
        if (btn != nil) {
            int has_image = 0;
            Class img_cls = objc_getClass("NSImage");
            if (img_cls != Nil) {
                id img = bc_load_menubar_template_image(img_cls, tooltip);
                if (img != nil) {
                    ((void (*)(id, SEL, id))objc_msgSend)(btn, sel_registerName("setImage:"), img);
                    has_image = 1;
                }
            }
            const char *eff_title = (!has_image && (title == NULL || title[0] == '\0')) ? "BC" : title;
            if (eff_title != NULL) {
                ((void (*)(id, SEL, id))objc_msgSend)(btn, sel_registerName("setTitle:"), bc_nsstring(eff_title));
            }
            if (tooltip != NULL && tooltip[0] != '\0') {
                ((void (*)(id, SEL, id))objc_msgSend)(btn, sel_registerName("setToolTip:"), bc_nsstring(tooltip));
            }
        }
    }
    (void)bc_ensure_menu_target();
    objc_autoreleasePoolPop(pool);
}

static void bc_apply_menu_main(const uint8_t *items_nul, size_t items_len) {
    if (g_status_item == nil) return;
    if (g_menu_open) {
        uint8_t *copy = (uint8_t *)malloc(items_len);
        if (copy != NULL) {
            memcpy(copy, items_nul, items_len);
            free(g_pending_menu);
            g_pending_menu = copy;
            g_pending_menu_len = items_len;
        }
        return;
    }
    void *pool = objc_autoreleasePoolPush();
    Class menu_cls = objc_getClass("NSMenu");
    Class item_cls = objc_getClass("NSMenuItem");
    if (menu_cls == Nil || item_cls == Nil) { objc_autoreleasePoolPop(pool); return; }
    id target = bc_ensure_menu_target();
    id menu = ((id (*)(Class, SEL))objc_msgSend)(menu_cls, sel_registerName("alloc"));
    menu = ((id (*)(id, SEL, id))objc_msgSend)(menu, sel_registerName("initWithTitle:"), bc_nsstring("BloodCrate"));
    ((void (*)(id, SEL, BOOL))objc_msgSend)(menu, sel_registerName("setAutoenablesItems:"), NO);
    if (target != nil) ((void (*)(id, SEL, id))objc_msgSend)(menu, sel_registerName("setDelegate:"), target);

    size_t pos = 0;
    while (pos < items_len) {
        size_t start = pos;
        while (pos < items_len && items_nul[pos] != 0) pos++;
        size_t rec_len = pos - start;
        if (pos < items_len && items_nul[pos] == 0) pos++;
        if (rec_len == 0) continue;
        char rec[512];
        size_t copy_len = rec_len < (sizeof(rec) - 1) ? rec_len : (sizeof(rec) - 1);
        memcpy(rec, items_nul + start, copy_len);
        rec[copy_len] = '\0';

        char kind = rec[0];
        if (kind == 'S') {
            id sep = ((id (*)(Class, SEL))objc_msgSend)(item_cls, sel_registerName("separatorItem"));
            ((void (*)(id, SEL, id))objc_msgSend)(menu, sel_registerName("addItem:"), sep);
            continue;
        }
        char *t1 = strchr(rec, '\t');
        if (t1 == NULL) continue;
        char *action = t1 + 1;
        char *t2 = strchr(action, '\t');
        if (t2 == NULL) continue;
        *t2 = '\0';
        char *label = t2 + 1;

        id mi = ((id (*)(Class, SEL))objc_msgSend)(item_cls, sel_registerName("alloc"));
        SEL act_sel = (kind == 'H') ? (SEL)0 : sel_registerName("bcMenuAction:");
        mi = ((id (*)(id, SEL, id, SEL, id))objc_msgSend)(
            mi, sel_registerName("initWithTitle:action:keyEquivalent:"),
            bc_nsstring(label), act_sel, bc_nsstring(""));
        if (kind == 'H') {
            ((void (*)(id, SEL, BOOL))objc_msgSend)(mi, sel_registerName("setEnabled:"), NO);
        } else {
            ((void (*)(id, SEL, BOOL))objc_msgSend)(mi, sel_registerName("setEnabled:"), YES);
            if (target != nil) ((void (*)(id, SEL, id))objc_msgSend)(mi, sel_registerName("setTarget:"), target);
            ((void (*)(id, SEL, id))objc_msgSend)(mi, sel_registerName("setRepresentedObject:"), bc_nsstring(action));
            if (kind == 'C') ((void (*)(id, SEL, long))objc_msgSend)(mi, sel_registerName("setState:"), 1L);
        }
        ((void (*)(id, SEL, id))objc_msgSend)(menu, sel_registerName("addItem:"), mi);
        ((void (*)(id, SEL))objc_msgSend)(mi, sel_registerName("release"));
    }

    ((void (*)(id, SEL, id))objc_msgSend)(g_status_item, sel_registerName("setMenu:"), menu);
    ((void (*)(id, SEL))objc_msgSend)(menu, sel_registerName("release"));
    objc_autoreleasePoolPop(pool);
}

int32_t bc_darwin_menubar_init(const char *title_utf8, const char *tooltip_utf8) {
    if (objc_getClass("NSStatusBar") == Nil) {
        return -ENOTSUP;
    }
    pthread_mutex_lock(&g_mb_mu);
    if (!g_mb_initialized) {
        int fds[2] = { -1, -1 };
        if (pipe(fds) != 0) {
            int err = errno;
            pthread_mutex_unlock(&g_mb_mu);
            return -err;
        }
        bc_set_fd_nb_cloexec(fds[0]);
        bc_set_fd_nb_cloexec(fds[1]);
        g_mb_wake_rfd = fds[0];
        atomic_store_explicit(&g_mb_wake_wfd, fds[1], memory_order_release);
        g_mb_initialized = 1;
    }
    pthread_mutex_unlock(&g_mb_mu);

    if (pthread_main_np() != 0) {
        bc_setup_status_item_main(title_utf8, tooltip_utf8);
    } else {
        char *t_dup = title_utf8 != NULL ? strdup(title_utf8) : NULL;
        char *tip_dup = tooltip_utf8 != NULL ? strdup(tooltip_utf8) : NULL;
        dispatch_async(dispatch_get_main_queue(), ^{
            bc_setup_status_item_main(t_dup, tip_dup);
            free(t_dup);
            free(tip_dup);
        });
    }
    return 0;
}

int32_t bc_darwin_menubar_wake_fd(void) {
    pthread_mutex_lock(&g_mb_mu);
    int fd = g_mb_wake_rfd;
    pthread_mutex_unlock(&g_mb_mu);
    return (int32_t)fd;
}

int32_t bc_darwin_menubar_set_menu(const uint8_t *items_nul, size_t items_len) {
    if (objc_getClass("NSStatusBar") == Nil) return -ENOTSUP;
    if (items_nul == NULL || items_len == 0) return 0;
    if (pthread_main_np() != 0) {
        bc_apply_menu_main(items_nul, items_len);
    } else {
        uint8_t *copy = (uint8_t *)malloc(items_len);
        if (copy == NULL) return -ENOMEM;
        memcpy(copy, items_nul, items_len);
        dispatch_async(dispatch_get_main_queue(), ^{ bc_apply_menu_main(copy, items_len); free(copy); });
    }
    return 0;
}

int32_t bc_darwin_menubar_poll_action(uint8_t *out_buf, size_t out_cap) {
    if (out_buf == NULL || out_cap == 0) return 0;
    pthread_mutex_lock(&g_mb_mu);
    if (g_mb_q_count == 0) {
        if (g_mb_wake_rfd >= 0) bc_darwin_wake_pipe_drain((int32_t)g_mb_wake_rfd);
        pthread_mutex_unlock(&g_mb_mu);
        return 0;
    }
    size_t len = strlen(g_mb_queue[g_mb_q_head]);
    if (len > out_cap) len = out_cap;
    memcpy(out_buf, g_mb_queue[g_mb_q_head], len);
    g_mb_q_head = (g_mb_q_head + 1) % BC_MB_QUEUE_CAP;
    g_mb_q_count--;
    if (g_mb_q_count == 0 && g_mb_wake_rfd >= 0) bc_darwin_wake_pipe_drain((int32_t)g_mb_wake_rfd);
    pthread_mutex_unlock(&g_mb_mu);
    return (int32_t)len;
}

int32_t bc_darwin_menubar_activate_app(void) {
    Class app_cls = objc_getClass("NSApplication");
    if (app_cls == Nil) {
        return -ENOTSUP;
    }
    void (^act)(void) = ^{
        void *pool = objc_autoreleasePoolPush();
        id app = ((id (*)(Class, SEL))objc_msgSend)(app_cls, sel_registerName("sharedApplication"));
        if (app != nil) {
            ((void (*)(id, SEL, BOOL))objc_msgSend)(app, sel_registerName("activateIgnoringOtherApps:"), YES);
        }
        objc_autoreleasePoolPop(pool);
    };
    if (pthread_main_np() != 0) {
        act();
    } else {
        dispatch_async(dispatch_get_main_queue(), act);
    }
    return 0;
}

static void bc_teardown_status_item_main(void) {
    void *pool = objc_autoreleasePoolPush();
    g_menu_open = 0;
    free(g_pending_menu);
    g_pending_menu = NULL;
    g_pending_menu_len = 0;
    if (g_status_item != nil) {
        Class sb_cls = objc_getClass("NSStatusBar");
        if (sb_cls != Nil) {
            id sb = ((id (*)(Class, SEL))objc_msgSend)(sb_cls, sel_registerName("systemStatusBar"));
            if (sb != nil) {
                ((void (*)(id, SEL, id))objc_msgSend)(sb, sel_registerName("removeStatusItem:"), g_status_item);
            }
        }
        ((void (*)(id, SEL))objc_msgSend)(g_status_item, sel_registerName("release"));
        g_status_item = nil;
    }
    objc_autoreleasePoolPop(pool);
}

void bc_darwin_menubar_shutdown(void) {
    if (pthread_main_np() != 0) {
        bc_teardown_status_item_main();
    } else if (objc_getClass("NSStatusBar") != Nil) {
        dispatch_async(dispatch_get_main_queue(), ^{
            bc_teardown_status_item_main();
        });
    }
    pthread_mutex_lock(&g_mb_mu);
    int wfd = atomic_exchange_explicit(&g_mb_wake_wfd, -1, memory_order_acq_rel);
    if (wfd >= 0) close(wfd);
    if (g_mb_wake_rfd >= 0) { close(g_mb_wake_rfd); g_mb_wake_rfd = -1; }
    g_mb_q_head = 0; g_mb_q_tail = 0; g_mb_q_count = 0; g_mb_initialized = 0;
    pthread_mutex_unlock(&g_mb_mu);
}

int32_t bc_darwin_system_is_dark(void) {
    Class ud_cls = objc_getClass("NSUserDefaults");
    if (ud_cls == Nil) return 1;
    void *pool = objc_autoreleasePoolPush();
    int32_t dark = 0;
    id ud = ((id (*)(Class, SEL))objc_msgSend)(ud_cls, sel_registerName("standardUserDefaults"));
    if (ud != nil) {
        id key = bc_nsstring("AppleInterfaceStyle");
        id val = key != nil ? ((id (*)(id, SEL, id))objc_msgSend)(ud, sel_registerName("stringForKey:"), key) : nil;
        if (val != nil) {
            const char *s = ((const char *(*)(id, SEL))objc_msgSend)(val, sel_registerName("UTF8String"));
            if (s != NULL && strcasecmp(s, "Dark") == 0) dark = 1;
        }
    }
    objc_autoreleasePoolPop(pool);
    return dark;
}

int32_t bc_darwin_prefers_reduced_motion(void) {
    Class ws_cls = objc_getClass("NSWorkspace");
    if (ws_cls == Nil) return 0;
    void *pool = objc_autoreleasePoolPush();
    int32_t reduced = 0;
    id ws = ((id (*)(Class, SEL))objc_msgSend)(ws_cls, sel_registerName("sharedWorkspace"));
    SEL sel = sel_registerName("accessibilityDisplayShouldReduceMotion");
    if (ws != nil && ((BOOL (*)(id, SEL, SEL))objc_msgSend)(ws, sel_registerName("respondsToSelector:"), sel)) {
        reduced = ((BOOL (*)(id, SEL))objc_msgSend)(ws, sel) ? 1 : 0;
    }
    objc_autoreleasePoolPop(pool);
    return reduced;
}

int32_t bc_darwin_preferred_language(uint8_t *out_buf, size_t out_cap) {
    if (out_buf == NULL || out_cap == 0) return 0;
    Class loc_cls = objc_getClass("NSLocale");
    if (loc_cls == Nil) return 0;
    void *pool = objc_autoreleasePoolPush();
    int32_t written = 0;
    SEL langs_sel = sel_registerName("preferredLanguages");
    if (((BOOL (*)(Class, SEL, SEL))objc_msgSend)(loc_cls, sel_registerName("respondsToSelector:"), langs_sel)) {
        id langs = ((id (*)(Class, SEL))objc_msgSend)(loc_cls, langs_sel);
        SEL first_sel = sel_registerName("firstObject");
        if (langs != nil && ((BOOL (*)(id, SEL, SEL))objc_msgSend)(langs, sel_registerName("respondsToSelector:"), first_sel)) {
            id first = ((id (*)(id, SEL))objc_msgSend)(langs, first_sel);
            if (first != nil) {
                const char *utf8 = ((const char *(*)(id, SEL))objc_msgSend)(first, sel_registerName("UTF8String"));
                if (utf8 != NULL && utf8[0] != '\0') {
                    size_t len = strlen(utf8);
                    if (len > out_cap) len = out_cap;
                    memcpy(out_buf, utf8, len);
                    written = (int32_t)len;
                }
            }
        }
    }
    objc_autoreleasePoolPop(pool);
    return written;
}
