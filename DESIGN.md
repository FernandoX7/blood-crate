# BloodCrate Design System (`DESIGN.md`)

Single source of truth for BloodCrate's native Apple Silicon macOS visual design system (macOS Sequoia & Tahoe Liquid Glass HIG). All color, typography, spacing, corner radius, border, layout, elevation, Liquid Glass optical, and motion tokens used by `app/gui` are generated directly from the tables below via:

```sh
python3 scripts/sync-design-tokens.py --write
python3 scripts/sync-design-tokens.py --check
```

Never hardcode raw color, spacing, corner radius, border width, or typography size literals in `app/gui/src/`. Edit tokens here and re-run `--write`.

## Design Principles

1. **Navigation vs. Content Layer Hierarchy (Liquid Glass HIG):** Reserve behind-window vibrancy (`Toolbar.Unified { sidebar_w }` + `vibrancy: true`) and Metal Liquid Glass (`ui.Glass`, `ui.GlassRim`, `frost`) strictly for navigation chrome, active sidebar pills, elevated toolbar controls, and floating overlays (tooltips and toasts). Keep data lists, cards, and inspector surfaces on calm, opaque graphite (Dark) and crisp porcelain (Light) planes with WCAG AA/AAA contrast.
2. **Airy 8 pt Spatial Grid:** Use generous workspace margins (`20 pt` horizontal / `16 pt` vertical), spacious `56 pt` list rows with leading `28x28 pt` squircle SF Symbol status badges, recessed `36 pt` Spotlight search fields, and comfortable `16-20 pt` card padding.
3. **Quiet Craft & Tactile Micro-Interactions:** Eliminate repetitive colored-dot capsule pills in favor of native SF Symbols and tabular typography (`SF Mono` / `ui.FACE_TABULAR_MONO`). Keep row selection calm (tinted fill + hairline accent border) and row destructive actions quiet ghost at rest, revealing soft crimson strictly on hover/press.
4. **Zero Render-Thread Stalls & Accessible Bilingual Copy:** All daemon polling, Unix-socket HTTP/1.1 requests, streaming logs, and interactive terminal I/O run asynchronously off the Metal UI thread. Every visible label, tooltip, accessibility description, and menu bar item resolves through `pkg/l10n` (`blood-i18n` `en` and `es` CLDR catalogs) with zero hardcoded strings and zero em dashes.

## Semantic Color Tokens

Hex values use `#RRGGBB` or `#RRGGBBAA` in sRGB. Primary and secondary inks maintain WCAG AA contrast on both window and elevated card surfaces in dark and light appearances.

<!-- TOKENS:COLORS:BEGIN -->
| Token | Dark | Light | Role |
|---|---|---|---|
| `bg_window` | `#14161BFF` | `#F5F6F8FF` | Root workspace canvas backdrop (Content Layer) |
| `bg_surface` | `#1C1F26FF` | `#FFFFFFFF` | Primary content card and list row surface |
| `bg_surface_elevated` | `#242832FF` | `#F8F9FBFF` | Raised inspector, create toolbar, and secondary button fill |
| `bg_surface_hover` | `#2B303CFF` | `#EEF1F6FF` | Tactile pointer hover tint on content surfaces |
| `bg_surface_pressed` | `#323847FF` | `#E3E7F0FF` | Tactile pointer press tint on content surfaces |
| `bg_surface_selected` | `#242935FF` | `#F4F6FAFF` | Calm selected row fill without competing with destructive cues |
| `bg_nav_hover` | `#FFFFFF12` | `#0000000D` | Translucent hover fill over vibrant macOS sidebar |
| `bg_nav_pressed` | `#FFFFFF1C` | `#00000017` | Translucent press fill over vibrant macOS sidebar |
| `bg_glass_nav_active` | `#D9384E2E` | `#C8283E1A` | Liquid Glass active sidebar navigation pill fill |
| `bg_glass_control` | `#2A2F3BB8` | `#F7F8FBE8` | Restrained Liquid Glass elevated toolbar utility button fill |
| `bg_glass_control_hover` | `#353C4BD4` | `#FFFFFFFF` | Elevated Liquid Glass toolbar control hover fill |
| `bg_glass_control_pressed` | `#232732E6` | `#ECEFF4F2` | Elevated Liquid Glass toolbar control press fill |
| `bg_glass_overlay` | `#1E222CD8` | `#F9FAFCED` | Floating Liquid Glass tooltip and toast backdrop fill |
| `glass_rim_nav` | `#FFFFFF30` | `#C8283E33` | Specular Liquid Glass rim catch-light on active sidebar pill |
| `glass_rim_overlay` | `#FFFFFF38` | `#0000001C` | Specular Liquid Glass rim definition on toolbar glass controls and overlays |
| `bg_input` | `#101217FF` | `#ECEEF2FF` | Recessed Spotlight-style search and text input well |
| `bg_input_hover` | `#151820FF` | `#E5E8EEFF` | Recessed input well hover fill |
| `bg_terminal` | `#0C0E13FF` | `#12151DFF` | High-contrast terminal and live logs console surface |
| `bg_term_btn` | `#FFFFFF12` | `#FFFFFF14` | Translucent drawer header control fill inside dark console |
| `bg_term_btn_hover` | `#FFFFFF24` | `#FFFFFF28` | Translucent drawer header control hover fill |
| `bg_term_btn_pressed` | `#FFFFFF33` | `#FFFFFF38` | Translucent drawer header control press fill |
| `bg_badge_neutral` | `#FFFFFF12` | `#0000000A` | Quiet monospace DNS chip and neutral pill fill |
| `border_subtle` | `#262B36FF` | `#E3E6EDFF` | Hairline pane divider, toolbar seam, and list separator |
| `border_default` | `#343B4AFF` | `#D2D7E2FF` | Standard card, button, and input hairline stroke |
| `border_strong` | `#475064FF` | `#B2BAC9FF` | Emphasized control and active drawer outline |
| `border_selected` | `#D9384E66` | `#C8283E52` | Calm hairline accent stroke for selected list rows |
| `border_term_subtle` | `#FFFFFF1C` | `#FFFFFF1F` | Subtle hairline outline inside dark terminal chrome |
| `icon_btn_bg` | `#00000000` | `#00000000` | Transparent quiet icon button resting fill |
| `icon_btn_hover_bg` | `#FFFFFF14` | `#0000000E` | Subtle hover pill behind row icon button |
| `icon_btn_pressed_bg` | `#FFFFFF21` | `#0000001A` | Tactile press pill behind row icon button |
| `icon_btn_border_hover` | `#FFFFFF1F` | `#00000017` | Hairline stroke revealed on row icon button hover |
| `icon_btn_ink` | `#A6B0C2FF` | `#525D70FF` | Quiet resting SF Symbol tint on row icon actions |
| `icon_btn_hover_ink` | `#F3F5F9FF` | `#151821FF` | Crisp active SF Symbol tint on row icon hover |
| `danger_rest_bg` | `#00000000` | `#00000000` | Quiet transparent fill for destructive row actions at rest |
| `danger_rest_border` | `#00000000` | `#00000000` | Borderless resting silhouette for destructive row actions |
| `danger_rest_ink` | `#8E99ADFF` | `#687388FF` | Quiet neutral icon ink for destructive row actions at rest |
| `danger_hover_bg` | `#D9384E29` | `#C8283E1A` | Soft crimson fill revealed on destructive hover |
| `danger_hover_border` | `#F8717166` | `#C8283E4D` | Soft crimson border revealed on destructive hover |
| `danger_hover_ink` | `#F87171FF` | `#C42430FF` | Crisp crimson ink revealed on destructive hover |
| `danger_pressed_bg` | `#D9384E45` | `#C8283E2E` | Deepened crimson fill on destructive press |
| `danger_pressed_ink` | `#FCA5A5FF` | `#9E1A26FF` | Deepened crimson ink on destructive press |
| `text_primary` | `#F3F5F9FF` | `#151821FF` | Primary headings, resource names, and display numerals |
| `text_secondary` | `#A8B2C2FF` | `#4A5468FF` | Subtitles, metadata, and secondary labels |
| `text_muted` | `#7D879AFF` | `#636E83FF` | Captions, section counts, hints, and tertiary annotations |
| `text_on_accent` | `#FFFFFFFF` | `#FFFFFFFF` | Text and icons over solid crimson primary actions |
| `text_terminal` | `#E7ECF5FF` | `#E7ECF5FF` | Primary monospace text inside dark terminal surface |
| `text_terminal_muted` | `#8B96AAFF` | `#8B96AAFF` | Secondary prompts and empty console hints inside terminal |
| `accent_primary` | `#D9384EFF` | `#C8283EFF` | BloodCrate brand crimson primary action fill |
| `accent_hover` | `#E84C61FF` | `#B01E33FF` | Primary action hover fill |
| `accent_pressed` | `#B8283CFF` | `#961729FF` | Primary action pressed fill |
| `status_running` | `#34D399FF` | `#0E7C56FF` | Running container, VM, or ready service ink |
| `status_running_bg` | `#34D39922` | `#0E7C5618` | Soft emerald squircle badge tint for running items |
| `status_stopped` | `#8E98AAFF` | `#5F6A7EFF` | Stopped resource ink |
| `status_stopped_bg` | `#FFFFFF10` | `#0000000C` | Quiet neutral squircle badge tint for stopped items |
| `status_starting` | `#60A5FAFF` | `#1D5FD4FF` | Booting, connecting, or syncing ink |
| `status_starting_bg` | `#60A5FA22` | `#1D5FD418` | Soft blue squircle badge tint for starting items |
| `status_warning` | `#F5B74EFF` | `#9A5B00FF` | Elevated pressure or advisory banner ink |
| `status_warning_bg` | `#F5B74E1F` | `#FEF3DCFF` | Warning banner tint background |
| `status_danger` | `#F87171FF` | `#C42430FF` | Destructive action or error status ink |
| `status_danger_bg` | `#F871711F` | `#FDE8EAFF` | Error banner tint background |
| `status_info` | `#38BDF8FF` | `#0B6DA3FF` | Bootstrap progress and informational accent ink |
| `status_info_bg` | `#38BDF81E` | `#E3F4FDFF` | Informational banner background |
| `term_cursor_bg` | `#E7ECF5FF` | `#E7ECF5FF` | High-contrast terminal cell cursor fill |
| `term_cursor_fg` | `#0C0E13FF` | `#12151DFF` | Text glyph ink inside active terminal cursor cell |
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
| `font_display_pt` | `22.0` | Semibold hero telemetry and storage numerals |
| `font_title_pt` | `17.0` | Semibold pane title |
| `font_heading_pt` | `13.5` | Semibold section and grouped card heading |
| `font_body_pt` | `13.0` | Regular body text and row labels |
| `font_callout_pt` | `12.5` | Medium button labels, nav items, and primary row names |
| `font_caption_pt` | `11.5` | Regular secondary captions, metadata, and tooltips |
| `font_micro_pt` | `10.5` | Semibold uppercase card labels and compact chips |
| `font_mono_pt` | `11.5` | Tabular monospace DNS, IP, IDs, telemetry, and commands |
| `font_terminal_pt` | `12.0` | Tabular monospace interactive terminal and log lines |
| `line_height_terminal_pt` | `16.0` | Fixed monospace row pitch inside terminal surface |
<!-- TOKENS:TYPOGRAPHY:END -->

## Spacing, Radius, Borders & Layout Metrics

All spatial dimensions follow an airy 8 pt base grid with 4 pt micro-steps in logical points (`pt`).

<!-- TOKENS:METRICS:BEGIN -->
| Token | Value (pt) | Role |
|---|---|---|
| `space_none` | `0.0` | Zero inset or gap |
| `space_xxs` | `2.0` | Micro vertical stack separation |
| `space_xs` | `4.0` | Tight badge and inline action cluster gap |
| `space_sm` | `8.0` | Standard control and toolbar gap |
| `space_md` | `12.0` | Compact card inset and section gap |
| `space_lg` | `16.0` | Vertical workspace margin, card padding, and grid gutter |
| `space_workspace_x` | `20.0` | Horizontal workspace margin and spacious grouped card padding |
| `space_xl` | `24.0` | Major section separation |
| `space_xxl` | `32.0` | Empty state breathing room |
| `radius_none` | `0.0` | Sharp divider or hairline separator |
| `radius_xs` | `5.0` | Compact DNS chip and keyboard cue |
| `radius_sm` | `8.0` | Standard buttons, icon pills, inputs, and sidebar rows |
| `radius_md` | `10.0` | Content cards, list rows, and search well |
| `radius_lg` | `14.0` | Terminal and live log drawer containers |
| `radius_xl` | `16.0` | Elevated inspector and floating toast cards |
| `radius_pill` | `999.0` | Full capsule grabber pill and floating tooltip capsule |
| `border_hairline` | `1.0` | Standard hairline border and divider thickness |
| `sidebar_width` | `228.0` | Native behind-window vibrancy sidebar width (`Toolbar.Unified`) |
| `sidebar_top_inset` | `44.0` | Top safe-area inset below unified macOS traffic lights in sidebar |
| `topbar_height` | `52.0` | Unified macOS toolbar header height |
| `nav_item_height` | `34.0` | Comfortable sidebar navigation row height |
| `row_height` | `56.0` | Airy container and Linux machine list row height |
| `row_badge_size` | `28.0` | Leading squircle SF Symbol status badge size on rows |
| `input_height` | `36.0` | Recessed macOS Spotlight search bar and form field height |
| `button_height_sm` | `28.0` | Compact row action and square icon button size |
| `button_height_md` | `34.0` | Standard toolbar and primary form button height |
| `icon_size_xs` | `12.0` | Compact inline SF Symbol size inside drawer and chip controls |
| `icon_size_sm` | `14.0` | Standard inline button and row badge SF Symbol size |
| `icon_size_md` | `16.0` | Sidebar navigation and empty-state SF Symbol size |
| `window_default_w` | `1180.0` | Initial desktop window width |
| `window_default_h` | `760.0` | Initial desktop window height |
| `window_min_w` | `880.0` | Minimum desktop window width |
| `window_min_h` | `580.0` | Minimum desktop window height |
| `detail_panel_h` | `284.0` | Split log viewer and terminal drawer height |
| `detail_min_h` | `160.0` | Minimum draggable height of split terminal and logs drawers |
| `detail_max_chrome_pt` | `224.0` | Minimum vertical workspace chrome preserved above split drawers |
| `splitter_hit_h` | `14.0` | Interactive vertical hit target height of drawer top resize splitter |
| `splitter_pill_w` | `36.0` | Centered resize grabber pill width on drawer splitter |
| `splitter_pill_h` | `4.0` | Centered resize grabber pill height on drawer splitter |
| `meter_width` | `160.0` | Telemetry progress meter width |
| `field_width_sm` | `132.0` | Compact inline inspector field width |
| `field_width_md` | `200.0` | Standard machine creation name input field width |
| `field_width_lg` | `280.0` | Segmented distro selector width |
| `segment_width_3way` | `240.0` | Width of 3-way Appearance picker and paired Language dropdown |
| `col_w_size` | `104.0` | Storage size column width |
| `metric_card_min_h` | `104.0` | Uniform minimum height for Storage summary metric cards |
| `scroll_fade_top_pt` | `14.0` | Subtle top-edge scroll fade height on scrollable content lists |
| `tooltip_max_w` | `300.0` | Maximum width of floating Liquid Glass hover tooltip pill |
| `tooltip_enter_dy` | `3.0` | Subtle vertical entrance offset for floating hover tooltip |
| `toast_max_w` | `420.0` | Maximum width of floating Liquid Glass toast notification |
| `term_char_advance_pt` | `7.2` | Monospace terminal glyph advance width at 12 pt (`SF Mono`) |
| `term_chrome_overhead_pt` | `84.0` | Combined terminal drawer splitter, header, padding, and gaps |
| `term_height_ratio` | `0.38` | Responsive terminal drawer fraction of desktop window height |
| `term_underline_h` | `1.0` | Underline and strikethrough stroke height inside terminal grid |
| `term_cursor_bar_w` | `2.0` | Bar and underline cursor stroke thickness inside terminal grid |
| `snap_list_max_h` | `156.0` | Maximum vertical height of inline machine snapshot list before scrolling |
<!-- TOKENS:METRICS:END -->

## Elevation, Liquid Glass Optics, Opacity & Meter Thresholds

<!-- TOKENS:ELEVATION:BEGIN -->
| Token | Value | Role |
|---|---|---|
| `shadow_card_blur` | `10.0` | Subtle elevated card drop shadow blur radius (pt) |
| `shadow_card_dy` | `2.0` | Subtle elevated card vertical shadow offset (pt) |
| `shadow_card_alpha` | `0.14` | Subtle elevated card shadow opacity (0..1) |
| `shadow_popover_blur` | `18.0` | Elevated inspector panel shadow blur radius (pt) |
| `shadow_popover_dy` | `5.0` | Elevated inspector panel vertical shadow offset (pt) |
| `shadow_popover_alpha` | `0.24` | Elevated inspector panel shadow opacity (0..1) |
| `glass_frost_overlay` | `0.65` | Backdrop blur opacity (0..1) for floating Liquid Glass overlays |
| `glass_rim_w` | `1.0` | Liquid Glass inner specular rim width (pt) |
| `glass_glow_spread` | `6.0` | Liquid Glass Fresnel inner edge glow reach (pt) |
| `glass_glow_dark` | `0.035` | Restrained Liquid Glass Fresnel glow strength in Dark mode |
| `glass_glow_light` | `0.008` | Restrained Liquid Glass Fresnel glow strength in Light mode |
| `glass_sheen` | `0.16` | Liquid Glass top specular rim catch-light strength |
| `glass_corner` | `0.12` | Liquid Glass diagonal corner specular catch-light strength |
| `glass_wash_dark` | `0.022` | Restrained Liquid Glass top-down surface wash in Dark mode |
| `glass_wash_light` | `0.008` | Restrained Liquid Glass top-down surface wash in Light mode |
| `opacity_full` | `1.0` | Fully opaque active element |
| `opacity_hover` | `0.94` | Subtle hover feedback opacity |
| `opacity_disabled` | `0.58` | Disabled control opacity |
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
| `motion_fast_ms` | `110` | Button press, hover tint, and icon state transitions |
| `motion_normal_ms` | `180` | Tab switch, drawer expand, and floating toast entrance |
| `poll_active_ms` | `1500` | Background daemon refresh cadence while window is visible |
| `poll_idle_ms` | `4000` | Background daemon refresh cadence when minimized to menu bar |
| `toast_ttl_ms` | `4000` | Auto-dismiss duration for transient action confirmations |
<!-- TOKENS:MOTION:END -->
