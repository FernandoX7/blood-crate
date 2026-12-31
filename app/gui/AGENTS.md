# app/gui: Native Apple Silicon Metal Desktop App & Menu Bar Switcher

Native macOS desktop UI (`bloodcrate_gui.main`) built with Blood `pkg/ui` (Metal backend), `pkg/ui.app`, `pkg/vt`, `pkg/l10n` (`en`/`es`), and a quarantined `NSStatusItem` menu bar companion in `pkg/sys_darwin`.

## Hard Rules

1. **Single-Source-of-Truth Tokens (`DESIGN.md`):** Never hand-edit `src/tokens.blood` and never hardcode raw color, spacing, radius, border, or typography size literals in `app/gui/src/`. Edit root `DESIGN.md` and run `python3 scripts/sync-design-tokens.py --write`.
2. **Zero Render-Thread Blocking I/O:** All daemon Unix-socket HTTP/1.1 requests, container log streams (`follow=1`), interactive terminal sessions (`101 Upgrade`), and APFS compaction calls execute on background worker tasks (`backend_actor.blood`), waking the UI via a non-blocking pipe registered on `ui.app.Shell.fd`.
3. **Zero Hardcoded User-Facing Strings:** Every label, button, badge, modal, relative age, empty state, toast, tooltip, accessibility label, and menu bar item must route through `bloodcrate_l10n` (`scripts/audit-l10n.py --check` enforces `en`/`es` parity).
4. **Native macOS Overlays, Resizable Sidebar, CJK/Emoji Terminal Alignment & Destructive Safety:** Keep floating overlays matte-frosted (`ui.Glass.Flat` + `frost` + theme-split drop shadows), propagate active `sidebar_w` (`[196, 320]` pt, double-click reset to `228` pt) consistently across `Toolbar.Unified`, `vib_hole`, tooltips, toasts, and `TermResize`, preserve `84 pt` traffic-light clearance when collapsed, keep pure-ASCII terminal runs single-call batched while snapping `pinned` CJK/emoji/grapheme cells to exact `col * cell_w` positions with zero per-frame `measure_text`, and route every destructive delete action through `GuiMsg.RequestDelete` and `confirm_dialog.blood`.
5. **Quarantined Native FFI:** Do not add C/ObjC sources or `extern service` declarations inside `app/gui`. macOS `NSStatusItem`, runtime-loaded Sparkle `2.10.1` updater (`libobjc` + `NSBundle`), and wake-pipe helpers live strictly in `pkg/sys_darwin`.
6. **File Budgets & Clean Lint:** Keep every source file `<= 500` lines soft / `<= 650` hard, zero em dashes (`U+2014`), and zero `blood lint --dead` findings.
