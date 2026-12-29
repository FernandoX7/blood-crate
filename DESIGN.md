# BloodCrate Design System (`DESIGN.md`)

Single source of truth for BloodCrate's native Apple Silicon macOS visual design system. All color, typography, spacing, corner radius, border, layout, elevation, and motion tokens used by `app/gui` are generated directly from the tables below via:

```sh
python3 scripts/sync-design-tokens.py --write
python3 scripts/sync-design-tokens.py --check
```

Never hardcode raw color, spacing, corner radius, border width, or typography size literals in `app/gui/src/`. Edit tokens here and re-run `--write`.

## Design Principles

1. **Native Apple Silicon Restraint:** Quiet graphite dark surfaces and crisp daylight light surfaces modeled on native macOS developer utilities, pairing a restrained crimson brand accent with clear semantic status indicators.
2. **High-Contrast Information Density:** Scannable container, Linux machine, storage, and telemetry rows with tabular numerals (`SF Mono` / `ui.FACE_TABULAR_MONO`) for PIDs, ports, byte sizes, and memory counts.
3. **Zero Render-Thread Stalls:** All daemon polling, Unix-socket HTTP/1.1 requests, streaming logs, and interactive terminal I/O run asynchronously off the Metal UI thread.
4. **Accessible Bilingual Copy:** Every visible label, status badge, tooltip, and menu bar item resolves through `pkg/l10n` (`blood-i18n` `en` and `es` CLDR catalogs) with zero hardcoded strings and zero em dashes.

## Semantic Color Tokens

Hex values use `#RRGGBB` or `#RRGGBBAA` in sRGB. Primary and secondary inks maintain WCAG AA contrast on both window and elevated card surfaces in dark and light appearances.

<!-- TOKENS:COLORS:BEGIN -->
| Token | Dark | Light | Role |
|---|---|---|---|
| `bg_window` | `#121418FF` | `#F4F5F7FF` | Root window canvas backdrop |
| `bg_sidebar` | `#171A20FF` | `#EAECEFFF` | Left navigation rail surface |
| `bg_surface` | `#1C2028FF` | `#FFFFFFFF` | Primary card and table row surface |
| `bg_surface_elevated` | `#232833FF` | `#F8F9FBFF` | Raised inspector and toolbar surface |
| `bg_surface_hover` | `#2B3140FF` | `#ECEFF4FF` | Pointer hover surface tint |
| `bg_surface_selected` | `#312329FF` | `#FBE9ECFF` | Active navigation and row selection fill |
| `bg_input` | `#141820FF` | `#FFFFFFFF` | Text field and search input fill |
| `bg_terminal` | `#0C0E12FF` | `#14171FFF` | High-contrast terminal and log console surface |
| `bg_badge_neutral` | `#2A303CFF` | `#E4E7EEFF` | Neutral chip and pill fill |
| `border_subtle` | `#262C38FF` | `#E1E4EBFF` | Hairline divider and list separator |
| `border_default` | `#343C4CFF` | `#CFD5E0FF` | Standard card, button, and input stroke |
| `border_strong` | `#4A5568FF` | `#A9B3C4FF` | Emphasized control and active pane outline |
| `border_focus` | `#E5485CFF` | `#C8283EFF` | Keyboard focus ring and selected indicator |
| `text_primary` | `#F2F4F8FF` | `#161922FF` | Primary headings, names, and values |
| `text_secondary` | `#B2BBC9FF` | `#475166FF` | Subtitles, metadata, and secondary labels |
| `text_muted` | `#838FA3FF` | `#5F6B82FF` | Captions, hints, and tertiary annotations |
| `text_on_accent` | `#FFFFFFFF` | `#FFFFFFFF` | Text and icons over solid accent buttons |
| `text_terminal` | `#E7ECF5FF` | `#E7ECF5FF` | Primary monospace text inside dark terminal surface |
| `text_terminal_muted` | `#8B96AAFF` | `#8B96AAFF` | Secondary timestamps and prompts inside terminal surface |
| `accent_primary` | `#D9384EFF` | `#C8283EFF` | BloodCrate brand crimson primary action fill |
| `accent_hover` | `#E84C61FF` | `#B01E33FF` | Primary action hover fill |
| `accent_pressed` | `#B8283CFF` | `#961729FF` | Primary action pressed fill |
| `accent_subtle` | `#3B1E25FF` | `#FDECEF99` | Subtle brand highlight tint |
| `status_running` | `#34D399FF` | `#0F7B55FF` | Running container, VM, or ready service ink |
| `status_running_bg` | `#123328FF` | `#E3F7EEFF` | Running status chip background |
| `status_stopped` | `#9CA6B8FF` | `#525D70FF` | Stopped resource ink |
| `status_stopped_bg` | `#252A34FF` | `#E8EBF0FF` | Stopped status chip background |
| `status_starting` | `#60A5FAFF` | `#1D5FD4FF` | Booting, connecting, or syncing ink |
| `status_starting_bg` | `#172B47FF` | `#E6F0FEFF` | Starting status chip background |
| `status_warning` | `#F5B74EFF` | `#9A5B00FF` | Elevated pressure or advisory banner ink |
| `status_warning_bg` | `#3B2C12FF` | `#FEF3DCFF` | Warning banner and chip background |
| `status_danger` | `#F87171FF` | `#C42430FF` | Destructive action or error status ink |
| `status_danger_bg` | `#3D1A1EFF` | `#FDE8EAFF` | Error banner and destructive tint background |
| `status_info` | `#38BDF8FF` | `#0B6DA3FF` | DNS, SSH, and informational badge ink |
| `status_info_bg` | `#132E3DFF` | `#E3F4FDFF` | Informational banner background |
| `term_cursor_bg` | `#E7ECF5FF` | `#E7ECF5FF` | High-contrast terminal cell cursor fill |
| `term_cursor_fg` | `#0C0E12FF` | `#14171FFF` | Text glyph ink inside active terminal cursor cell |
| `term_ansi_0` | `#2E3440FF` | `#2E3440FF` | ANSI 0 terminal black |
| `term_ansi_1` | `#F87171FF` | `#F87171FF` | ANSI 1 terminal red |
| `term_ansi_2` | `#34D399FF` | `#34D399FF` | ANSI 2 terminal green |
| `term_ansi_3` | `#FBBF24FF` | `#FBBF24FF` | ANSI 3 terminal yellow |
| `term_ansi_4` | `#60A5FAFF` | `#60A5FAFF` | ANSI 4 terminal blue |
| `term_ansi_5` | `#C084FCFF` | `#C084FCFF` | ANSI 5 terminal magenta |
| `term_ansi_6` | `#38BDF8FF` | `#38BDF8FF` | ANSI 6 terminal cyan |
| `term_ansi_7` | `#D8DEE9FF` | `#D8DEE9FF` | ANSI 7 terminal white |
| `term_ansi_8` | `#64748BFF` | `#64748BFF` | ANSI 8 terminal bright black |
| `term_ansi_9` | `#FCA5A5FF` | `#FCA5A5FF` | ANSI 9 terminal bright red |
| `term_ansi_10` | `#6EE7B7FF` | `#6EE7B7FF` | ANSI 10 terminal bright green |
| `term_ansi_11` | `#FDE68AFF` | `#FDE68AFF` | ANSI 11 terminal bright yellow |
| `term_ansi_12` | `#93C5FDFF` | `#93C5FDFF` | ANSI 12 terminal bright blue |
| `term_ansi_13` | `#D8B4FEFF` | `#D8B4FEFF` | ANSI 13 terminal bright magenta |
| `term_ansi_14` | `#7DD3FCFF` | `#7DD3FCFF` | ANSI 14 terminal bright cyan |
| `term_ansi_15` | `#F8FAFCFF` | `#F8FAFCFF` | ANSI 15 terminal bright white |
<!-- TOKENS:COLORS:END -->

## Typography Scale

Sizes are expressed in logical points (`pt`). Monospace metrics and terminal rows use `ui.FACE_TABULAR_MONO` (`SF Mono`) for column alignment.

<!-- TOKENS:TYPOGRAPHY:BEGIN -->
| Token | Value (pt) | Weight / Role |
|---|---|---|
| `font_display_pt` | `20.0` | Semibold hero telemetry numerals |
| `font_title_pt` | `16.0` | Semibold pane title |
| `font_heading_pt` | `13.5` | Semibold section and card heading |
| `font_body_pt` | `13.0` | Regular body text and row labels |
| `font_callout_pt` | `12.0` | Medium button labels and metadata |
| `font_caption_pt` | `11.0` | Regular secondary captions and chips |
| `font_micro_pt` | `10.0` | Medium uppercase table headers and badges |
| `font_mono_pt` | `12.0` | Tabular monospace DNS, IP, IDs, and commands |
| `font_terminal_pt` | `12.0` | Tabular monospace interactive terminal and log lines |
| `line_height_terminal_pt` | `16.0` | Fixed monospace row pitch inside terminal surface |
<!-- TOKENS:TYPOGRAPHY:END -->

## Spacing, Radius, Borders & Layout Metrics

All spatial dimensions follow a 4 pt base grid in logical points (`pt`).

<!-- TOKENS:METRICS:BEGIN -->
| Token | Value (pt) | Role |
|---|---|---|
| `space_none` | `0.0` | Zero inset or gap |
| `space_xxs` | `2.0` | Micro vertical stack separation |
| `space_xs` | `4.0` | Tight badge and inline control gap |
| `space_sm` | `8.0` | Standard control and toolbar gap |
| `space_md` | `12.0` | Card padding and section item gap |
| `space_lg` | `16.0` | Workspace pane padding and card grid gutter |
| `space_xl` | `24.0` | Major section separation |
| `space_xxl` | `32.0` | Empty state breathing room |
| `radius_none` | `0.0` | Sharp divider or terminal frame |
| `radius_xs` | `4.0` | Compact badge and keyboard shortcut chip |
| `radius_sm` | `6.0` | Standard buttons, inputs, and sidebar rows |
| `radius_md` | `8.0` | Content cards and alert banners |
| `radius_lg` | `12.0` | Terminal container and modal panels |
| `radius_xl` | `16.0` | Feature cards and elevated containers |
| `radius_pill` | `999.0` | Full capsule status badges and pills |
| `border_hairline` | `1.0` | Standard hairline border and divider thickness |
| `border_focus_w` | `2.0` | Focused control outline thickness |
| `sidebar_width` | `220.0` | Fixed left navigation sidebar width |
| `sidebar_top_inset` | `28.0` | Top safe-area inset below macOS window traffic lights in sidebar |
| `topbar_height` | `48.0` | Top workspace header height |
| `row_height` | `44.0` | Standard container/machine list row height |
| `input_height` | `32.0` | Single-line input field height |
| `button_height_sm` | `26.0` | Compact inline row action button height |
| `button_height_md` | `32.0` | Primary toolbar and form button height |
| `status_dot_size` | `8.0` | Circular live status indicator diameter |
| `icon_size_xs` | `12.0` | Compact inline SF Symbol size inside drawer header buttons |
| `icon_size_sm` | `14.0` | Inline SF Symbol icon size |
| `icon_size_md` | `16.0` | Sidebar and header SF Symbol icon size |
| `window_default_w` | `1160.0` | Initial desktop window width |
| `window_default_h` | `740.0` | Initial desktop window height |
| `window_min_w` | `880.0` | Minimum desktop window width |
| `window_min_h` | `580.0` | Minimum desktop window height |
| `detail_panel_h` | `276.0` | Split log viewer and terminal drawer height |
| `detail_min_h` | `160.0` | Minimum draggable height of split terminal and logs drawers |
| `detail_max_chrome_pt` | `220.0` | Minimum vertical workspace chrome preserved above split drawers |
| `splitter_hit_h` | `14.0` | Interactive vertical hit target height of drawer top resize splitter |
| `splitter_pill_w` | `36.0` | Centered resize grabber pill width on drawer splitter |
| `splitter_pill_h` | `4.0` | Centered resize grabber pill height on drawer splitter |
| `meter_width` | `150.0` | Telemetry progress meter width |
| `field_width_sm` | `120.0` | Compact form field width |
| `field_width_md` | `190.0` | Standard name/snapshot input field width |
| `field_width_lg` | `280.0` | Wide command/filter input field width |
| `segment_width_3way` | `240.0` | Width of 3-way segmented control and paired dropdown in Settings |
| `col_w_size` | `110.0` | Storage size column width |
| `metric_card_min_h` | `96.0` | Uniform minimum height for Storage summary metric cards |
| `term_char_advance_pt` | `7.2` | Monospace terminal glyph advance width at 12 pt (`SF Mono`) |
| `term_chrome_overhead_pt` | `80.0` | Combined terminal drawer splitter, header, padding, and gaps |
| `term_height_ratio` | `0.38` | Responsive terminal drawer fraction of desktop window height |
| `term_underline_h` | `1.0` | Underline and strikethrough stroke height inside terminal grid |
| `term_cursor_bar_w` | `2.0` | Bar and underline cursor stroke thickness inside terminal grid |
| `snap_list_max_h` | `148.0` | Maximum vertical height of inline machine snapshot list before scrolling |
<!-- TOKENS:METRICS:END -->

## Elevation, Opacity & Meter Thresholds

<!-- TOKENS:ELEVATION:BEGIN -->
| Token | Value | Role |
|---|---|---|
| `shadow_card_blur` | `10.0` | Subtle elevated card drop shadow blur radius (pt) |
| `shadow_card_dy` | `2.0` | Subtle elevated card vertical shadow offset (pt) |
| `shadow_card_alpha` | `0.16` | Subtle elevated card shadow opacity (0..1) |
| `shadow_popover_blur` | `20.0` | Floating overlay shadow blur radius (pt) |
| `shadow_popover_dy` | `6.0` | Floating overlay vertical shadow offset (pt) |
| `shadow_popover_alpha` | `0.30` | Floating overlay shadow opacity (0..1) |
| `opacity_full` | `1.0` | Fully opaque active element |
| `opacity_hover` | `0.92` | Subtle hover feedback opacity |
| `opacity_disabled` | `0.62` | Disabled control opacity |
| `opacity_term_dim` | `0.58` | SGR dim attribute text opacity inside terminal grid |
| `meter_warn_ratio` | `0.70` | Telemetry progress meter warning threshold ratio (0..1) |
| `meter_danger_ratio` | `0.90` | Telemetry progress meter danger threshold ratio (0..1) |
<!-- TOKENS:ELEVATION:END -->

## Motion & Polling Timings

Timings are expressed in milliseconds (`ms`). Motion respects macOS Reduce Motion (`ui.MotionPref.Reduced` / `.Instant`).

<!-- TOKENS:MOTION:BEGIN -->
| Token | Value (ms) | Role |
|---|---|---|
| `motion_instant_ms` | `0` | Reduced-motion immediate snap |
| `motion_fast_ms` | `120` | Button press, hover tint, and badge transitions |
| `motion_normal_ms` | `200` | Tab switch, drawer expand, and toast entrance |
| `motion_slow_ms` | `320` | Window visibility and sheet transitions |
| `poll_active_ms` | `1500` | Background daemon refresh cadence while window is visible |
| `poll_idle_ms` | `4000` | Background daemon refresh cadence when minimized to menu bar |
| `toast_ttl_ms` | `4000` | Auto-dismiss duration for transient action confirmations |
<!-- TOKENS:MOTION:END -->
