# Blood Crate Design System (`DESIGN.md`)

Single source of truth for Blood Crate's native Apple Silicon macOS visual design system (macOS Sequoia & Tahoe Liquid Glass HIG). All color, typography, spacing, corner radius, border, layout, elevation, Liquid Glass optical, and motion tokens used by `app/gui` are generated directly from the tables below via:

```sh
python3 scripts/sync-design-tokens.py --write
python3 scripts/sync-design-tokens.py --check
```

Never hardcode raw color, spacing, corner radius, border width, or typography size literals in `app/gui/src/`. Edit tokens here and re-run `--write`.

## Design Principles

1. **Navigation vs. Content Layer Hierarchy (macOS Sequoia & Tahoe HIG):** Reserve behind-window vibrancy (`Toolbar.Unified { sidebar_w }` + `vibrancy: true` with a subtle pure-neutral `bg_sidebar_tint` depth veil) for the collapsible sidebar, borderless native translucent selection pills for sidebar navigation, sleek non-glossy borderless/capsule controls for the toolbar, and authentic matte-frosted charcoal (Dark) / porcelain (Light) surfaces (`ui.Glass.Flat`, `frost`, quiet hairline border, theme-split soft shadows) strictly for floating overlays (context menus, anchored hover tooltips, dropdown menus, toasts, delete confirmation alert sheets, and the Quick-Reference Commands sheet). Keep data lists, cards, and the right-anchored Resource Inspector drawer on calm, opaque graphite (Dark) and pure-neutral porcelain/stone (Light) planes with WCAG AA/AAA contrast.
2. **Airy 8 pt Spatial Grid:** Use generous workspace margins (`20 pt` horizontal / `16 pt` vertical), spacious `56 pt` list rows with leading `28x28 pt` squircle SF Symbol status badges, recessed `36 pt` Spotlight search fields, and comfortable `16-20 pt` card padding.
3. **Quiet Craft, Tactile Hover & Destructive Safety:** Eliminate repetitive colored-dot capsule pills in favor of native SF Symbols and tabular typography (`SF Mono` / `ui.FACE_TABULAR_MONO`). Keep row selection calm (warm-harmonious `#FAF3F4` fill + `#C8283E80` crimson hairline in Light; `#282F3F` + `#D9384EB8` in Dark), drive responsive row hover across all 5 resource lists via `v.is_hovered(row_id) || v.hover_within(row_id)`, keep row destructive actions quiet ghost at rest, and guard every destructive deletion (row buttons and context menus) behind a matte-frosted native modal alert sheet with safe `Cancel` default focus.
4. **macOS Metal Compositing Calibration (`MTLPixelFormatBGRA8Unorm_sRGB`):** When blending translucent Metal layers over behind-window `NSVisualEffectView` vibrancy, linear-to-sRGB hardware encoding produces `metal_srgb = c_srgb * a^(1/2.2)` before Quartz compositing (`final = metal_srgb + (1 - a) * vib`). Calibrate Light Mode vibrancy veils empirically (`#D0D0D1C0` sidebar veil + `#18181B18` active pill -> live `#EEEFF0` sidebar / `#E1E1E3` active pill alongside `#F7F7F9` canvas, `#EBEBEF` recessed inputs, and `#FFFFFF` crisp cards) to keep a pure-neutral porcelain/stone luminance ladder with zero blue cast and zero white blowout.
5. **Zero Render-Thread Stalls & Accessible Bilingual Copy:** All daemon polling, Unix-socket HTTP/1.1 requests, streaming logs, and interactive terminal I/O run asynchronously off the Metal UI thread. Every visible label, tooltip, accessibility description, modal alert, relative creation timestamp, and menu bar item resolves through `pkg/l10n` (`blood-i18n` `en` and `es` CLDR catalogs) with zero hardcoded strings and zero em dashes.

## Semantic Color Tokens

Hex values use `#RRGGBB` or `#RRGGBBAA` in sRGB. Primary and secondary inks maintain WCAG AA contrast on both window and elevated card surfaces in dark and light appearances.

<!-- TOKENS:COLORS:BEGIN -->
| Token | Dark | Light | Role |
|---|---|---|---|
| `bg_window` | `#14161BFF` | `#F7F7F9FF` | Root workspace canvas backdrop (Content Layer) |
| `bg_surface` | `#1C1F26FF` | `#FFFFFFFF` | Primary content card and list row surface |
| `bg_surface_elevated` | `#242832FF` | `#FAFAFBFF` | Raised inspector, create toolbar, and secondary button fill |
| `bg_surface_hover` | `#2B303CFF` | `#F2F2F5FF` | Tactile pointer hover tint on content surfaces and resource rows |
| `bg_surface_pressed` | `#323847FF` | `#E8E8EDFF` | Tactile pointer press tint on content surfaces |
| `bg_surface_selected` | `#282F3FFF` | `#FAF3F4FF` | Harmonious selected Container and Machine row fill with warm Light cohesion |
| `bg_sidebar_tint` | `#0B0D1245` | `#D0D0D1C0` | Pure-neutral translucent depth veil blended over live behind-window macOS sidebar vibrancy |
| `bg_nav_hover` | `#3F47561A` | `#18181B0C` | Translucent neutral hover fill over vibrant macOS sidebar |
| `bg_nav_pressed` | `#4B546638` | `#18181B22` | Translucent neutral press fill over vibrant macOS sidebar |
| `bg_nav_active` | `#3F47562E` | `#18181B18` | Borderless native translucent neutral selection pill for active sidebar item |
| `bg_glass_overlay` | `#23262EE8` | `#FCFCFEF0` | Matte-frosted charcoal (Dark) and porcelain (Light) overlay fill for menus, tooltips, dropdowns, toasts, and modals |
| `glass_rim_overlay` | `#FFFFFF1A` | `#00000018` | Quiet hairline border on matte-frosted floating overlays |
| `bg_modal_scrim` | `#0000007A` | `#00000042` | Translucent full-viewport backdrop scrim behind modal confirmation alert sheets |
| `bg_menu_hover` | `#FFFFFF14` | `#0000000E` | Calmer neutral hovered or keyboard-highlighted floating menu item fill |
| `bg_menu_pressed` | `#FFFFFF20` | `#00000017` | Pressed floating context and dropdown menu item fill |
| `bg_menu_danger_hover` | `#D9384E29` | `#C8283E1A` | Soft crimson hover and highlight fill for destructive context menu item |
| `bg_segment_track` | `#111319FF` | `#EBEBEFFF` | Recessed pure-neutral track for segmented pickers, Storage pill tabs, and progress meter |
| `bg_segment_thumb` | `#2D3342FF` | `#FFFFFFFF` | Elevated sliding thumb inside segmented pickers and Storage pill tabs |
| `border_segment_thumb` | `#FFFFFF24` | `#00000012` | Crisp subtle hairline outline on elevated segmented control thumb |
| `bg_switch_off` | `#394050FF` | `#D4D4DAFF` | Recessed neutral track for unchecked toggle switches |
| `bg_switch_thumb` | `#F8FAFCFF` | `#FFFFFFFF` | High-contrast capsule knob inside toggle switches |
| `bg_input` | `#101217FF` | `#EBEBEFFF` | Recessed Spotlight-style search and text input well |
| `bg_input_hover` | `#151820FF` | `#E3E3E8FF` | Recessed input well hover fill |
| `bg_terminal` | `#0C0E13FF` | `#12151DFF` | High-contrast terminal and live logs console surface |
| `bg_term_btn` | `#00000000` | `#00000000` | Transparent borderless-at-rest drawer header icon control fill inside dark console |
| `bg_term_btn_hover` | `#FFFFFF1C` | `#FFFFFF22` | Translucent drawer header control hover fill |
| `bg_term_btn_pressed` | `#FFFFFF2E` | `#FFFFFF34` | Translucent drawer header control press fill |
| `bg_badge_neutral` | `#FFFFFF12` | `#0000000A` | Quiet monospace DNS chip and neutral pill fill |
| `border_subtle` | `#262B36FF` | `#00000012` | Delicate neutral hairline pane divider, toolbar seam, and list separator |
| `border_default` | `#343B4AFF` | `#0000001C` | Standard neutral card, button, hovered row, and input hairline stroke |
| `border_strong` | `#475064FF` | `#0000002B` | Emphasized control and active drawer outline |
| `border_selected` | `#D9384EB8` | `#C8283E80` | Refined Blood Crimson hairline selection border for selected list rows |
| `border_term_subtle` | `#FFFFFF1C` | `#FFFFFF1F` | Subtle hairline divider inside dark terminal chrome |
| `border_term_hover` | `#FFFFFF24` | `#FFFFFF28` | Subtle hairline stroke revealed on dark console header icon button hover |
| `icon_btn_bg` | `#00000000` | `#00000000` | Transparent quiet icon button resting fill |
| `icon_btn_hover_bg` | `#FFFFFF14` | `#0000000E` | Subtle hover pill behind row icon button |
| `icon_btn_pressed_bg` | `#FFFFFF21` | `#0000001A` | Tactile press pill behind row icon button |
| `icon_btn_border_hover` | `#FFFFFF1F` | `#00000017` | Hairline stroke revealed on row icon button hover |
| `icon_btn_ink` | `#A6B0C2FF` | `#52525BFF` | Quiet resting SF Symbol tint on row icon actions |
| `icon_btn_hover_ink` | `#F3F5F9FF` | `#18181BFF` | Crisp active SF Symbol tint on row icon hover |
| `danger_rest_bg` | `#00000000` | `#00000000` | Quiet transparent fill for destructive row actions at rest |
| `danger_rest_border` | `#00000000` | `#00000000` | Borderless resting silhouette for destructive row actions |
| `danger_rest_ink` | `#8E99ADFF` | `#71717AFF` | Quiet neutral icon ink for destructive row actions at rest |
| `danger_hover_bg` | `#D9384E29` | `#C8283E1A` | Soft crimson fill revealed on destructive hover |
| `danger_hover_border` | `#F8717166` | `#C8283E4D` | Soft crimson border revealed on destructive hover |
| `danger_hover_ink` | `#F87171FF` | `#C42430FF` | Crisp crimson ink revealed on destructive hover |
| `danger_pressed_bg` | `#D9384E45` | `#C8283E2E` | Deepened crimson fill on destructive press |
| `danger_pressed_ink` | `#FCA5A5FF` | `#9E1A26FF` | Deepened crimson ink on destructive press |
| `text_primary` | `#F3F5F9FF` | `#18181BFF` | Primary headings, resource names, and display numerals |
| `text_secondary` | `#A8B2C2FF` | `#52525BFF` | Subtitles, metadata, and secondary labels |
| `text_muted` | `#7D879AFF` | `#71717AFF` | Captions, section counts, hints, and tertiary annotations |
| `text_on_accent` | `#FFFFFFFF` | `#FFFFFFFF` | Text and icons over solid crimson primary actions |
| `text_terminal` | `#E7ECF5FF` | `#E7ECF5FF` | Primary monospace text inside dark terminal surface |
| `text_terminal_muted` | `#8B96AAFF` | `#8B96AAFF` | Secondary prompts and empty console hints inside terminal |
| `accent_primary` | `#D9384EFF` | `#C8283EFF` | Blood Crate brand crimson primary action fill |
| `accent_hover` | `#E84C61FF` | `#B01E33FF` | Primary action hover fill |
| `accent_pressed` | `#B8283CFF` | `#961729FF` | Primary action pressed fill |
| `status_running` | `#34D399FF` | `#0E7C56FF` | Running container, VM, or ready service ink |
| `status_running_bg` | `#34D39922` | `#0E7C5618` | Soft emerald squircle badge tint for running items |
| `status_stopped` | `#8E98AAFF` | `#686872FF` | Stopped resource ink |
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
| `term_selection_bg` | `#38BDF842` | `#38BDF84A` | Translucent cyan-blue cell selection highlight inside terminal grid |
| `term_match_bg` | `#FBBF2438` | `#FBBF2442` | Subtle amber highlight for non-active in-terminal search matches |
| `term_match_active_bg` | `#F59E0BE6` | `#F59E0BF0` | High-contrast amber highlight for active focused in-terminal search match |
| `term_match_active_fg` | `#0C0E13FF` | `#0C0E13FF` | High-contrast dark ink over active focused in-terminal search match |
| `term_bell_bg` | `#FFFFFF16` | `#FFFFFF1C` | Subtle transient visual bell flash tint inside terminal grid |
| `term_link_accent` | `#60A5FAFF` | `#60A5FAFF` | Subtle sky-blue underline accent for clickable OSC 8 terminal hyperlinks |
| `term_search_bg` | `#151922FF` | `#1B202BFF` | Compact recessed search well fill inside dark terminal drawer |
| `spark_cpu_stroke` | `#D9384EFF` | `#C8283EFF` | Native Metal sparkline stroke for Total CPU summary card |
| `spark_cpu_fill_top` | `#D9384E44` | `#C8283E30` | Native Metal sparkline gradient top fill for Total CPU card |
| `spark_cpu_fill_bot` | `#D9384E04` | `#C8283E04` | Native Metal sparkline gradient bottom fill for Total CPU card |
| `spark_mem_stroke` | `#34D399FF` | `#0E7C56FF` | Native Metal sparkline stroke for Memory summary card |
| `spark_mem_fill_top` | `#34D39940` | `#0E7C562C` | Native Metal sparkline gradient top fill for Memory card |
| `spark_mem_fill_bot` | `#34D39904` | `#0E7C5604` | Native Metal sparkline gradient bottom fill for Memory card |
| `spark_net_stroke` | `#38BDF8FF` | `#0B6DA3FF` | Native Metal sparkline stroke for Network I/O summary card |
| `spark_net_fill_top` | `#38BDF840` | `#0B6DA32C` | Native Metal sparkline gradient top fill for Network I/O card |
| `spark_net_fill_bot` | `#38BDF804` | `#0B6DA304` | Native Metal sparkline gradient bottom fill for Network I/O card |
| `spark_disk_stroke` | `#F5B74EFF` | `#9A5B00FF` | Native Metal sparkline stroke for Disk I/O summary card |
| `spark_disk_fill_top` | `#F5B74E40` | `#9A5B002C` | Native Metal sparkline gradient top fill for Disk I/O card |
| `spark_disk_fill_bot` | `#F5B74E04` | `#9A5B0004` | Native Metal sparkline gradient bottom fill for Disk I/O card |
| `spark_grid_line` | `#FFFFFF16` | `#00000012` | Subtle horizontal baseline and guide stroke inside native Metal sparklines |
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
| `sidebar_width` | `228.0` | Default native behind-window vibrancy sidebar width (`Toolbar.Unified`) |
| `sidebar_min_w` | `196.0` | Minimum draggable width of left navigation sidebar |
| `sidebar_max_w` | `320.0` | Maximum draggable width of left navigation sidebar |
| `sidebar_splitter_w` | `6.0` | Interactive horizontal hit target width of sidebar resize seam |
| `sidebar_top_inset` | `44.0` | Top safe-area inset below unified macOS traffic lights in sidebar |
| `sidebar_footer_h` | `44.0` | Symmetric vertically centered sidebar footer band height below hairline divider |
| `traffic_light_clearance` | `84.0` | Leading topbar inset when left sidebar is collapsed so macOS traffic lights never overlap |
| `brand_mark_size` | `16.0` | Inline Blood Crate squircle brand mark size shown beside sidebar toggle when collapsed |
| `brand_mark_radius` | `4.0` | Corner radius of inline collapsed-sidebar Blood Crate brand mark |
| `brand_mark_icon_pt` | `10.0` | SF Symbol glyph size inside inline 16 pt collapsed-sidebar brand mark |
| `topbar_sep_h` | `14.0` | Subtle vertical hairline separator height between inline brand title and runtime telemetry |
| `confirm_dialog_w` | `396.0` | Centered native macOS delete confirmation alert sheet width |
| `confirm_icon_box` | `36.0` | Leading squircle warning badge size inside delete confirmation alert sheet |
| `topbar_height` | `52.0` | Unified macOS toolbar header height |
| `nav_item_height` | `34.0` | Comfortable sidebar navigation row height |
| `row_height` | `56.0` | Airy container and Linux machine list row height |
| `row_badge_size` | `28.0` | Leading squircle SF Symbol status badge size on rows |
| `input_height` | `36.0` | Recessed macOS Spotlight search bar and form field height |
| `button_height_sm` | `28.0` | Compact row action and square icon button size |
| `button_height_md` | `34.0` | Standard toolbar and primary form button height |
| `segment_height` | `32.0` | Height of recessed segmented pickers and Storage pill tab track |
| `segment_pad` | `3.0` | Inner track inset around elevated sliding segmented control thumb |
| `radius_segment_track` | `9.0` | Corner radius of recessed segmented picker track |
| `radius_segment_thumb` | `6.5` | Concentric corner radius of elevated sliding segmented control thumb |
| `switch_row_h` | `42.0` | Grouped Settings toggle switch row height |
| `switch_w` | `42.0` | Toggle switch track width |
| `switch_h` | `22.0` | Toggle switch track height |
| `switch_thumb_w` | `24.0` | Toggle switch capsule thumb width |
| `switch_thumb_inset` | `2.0` | Toggle switch concentric thumb inset |
| `meter_height` | `6.0` | Telemetry progress meter track height |
| `select_option_h` | `28.0` | Row height inside floating Language dropdown menu |
| `ctx_menu_w` | `228.0` | Width of floating frosted Liquid Glass context menu |
| `ctx_menu_row_h` | `28.0` | Row height of each action item inside floating context menu |
| `ctx_menu_sep_h` | `9.0` | Total vertical slot height of hairline separator inside floating context menu |
| `overlay_margin` | `8.0` | Viewport edge safety margin for anchored tooltips and context menus |
| `tooltip_gap` | `6.0` | Vertical gap between hovered icon button and anchored hover tooltip |
| `tooltip_min_w` | `64.0` | Minimum width estimate for anchored hover tooltip viewport clamping |
| `tooltip_est_h` | `26.0` | Estimated single-line height of anchored hover tooltip for vertical flip |
| `tooltip_char_pt` | `6.4` | Fallback average caption character advance width for tooltip placement |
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
| `field_width_md` | `200.0` | Segmented distro selector width in Machines creation bar |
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
| `term_underline_dot_w` | `1.5` | Dotted underline dot segment width inside terminal grid |
| `term_underline_dot_step` | `3.5` | Dotted underline horizontal pitch inside terminal grid |
| `term_underline_dash_w` | `4.0` | Dashed underline dash segment width inside terminal grid |
| `term_underline_dash_step` | `6.5` | Dashed underline horizontal pitch inside terminal grid |
| `term_underline_curl_step` | `2.0` | Curly underline wave step width inside terminal grid |
| `term_underline_curl_amp` | `1.5` | Curly underline vertical wave amplitude inside terminal grid |
| `term_search_w` | `216.0` | Compact in-terminal Cmd+F search input width |
| `paste_preview_max_h` | `120.0` | Scrollable preview box max height inside safe multi-line paste sheet |
| `term_cursor_bar_w` | `2.0` | Bar and underline cursor stroke thickness inside terminal grid |
| `snap_list_max_h` | `156.0` | Maximum vertical height of inline machine snapshot list before scrolling |
| `inspector_drawer_w` | `520.0` | Right-anchored Resource Inspector drawer width on standard desktop window |
| `inspector_min_w` | `420.0` | Minimum responsive width of right-anchored Resource Inspector drawer |
| `inspector_key_col_w` | `132.0` | Metadata key label column width inside Resource Inspector cards |
| `inspector_clone_field_w` | `188.0` | Inline target volume name input width inside Volumes Inspector clone action |
| `commands_sheet_w` | `640.0` | Centered matte-frosted Quick-Reference Commands modal sheet width |
| `commands_sheet_max_h` | `540.0` | Scrollable body max height inside Quick-Reference Commands modal sheet |
| `sparkline_h` | `42.0` | Native Metal sparkline canvas height inside Activity Monitor summary cards |
| `sparkline_min_w` | `80.0` | Minimum responsive native Metal sparkline canvas width |
| `sparkline_max_w` | `240.0` | Maximum responsive native Metal sparkline canvas width |
| `sparkline_stroke_w` | `1.75` | Polyline stroke width for native Metal Activity Monitor sparklines |
| `sparkline_grid_w` | `1.0` | Subtle horizontal guide hairline stroke width inside sparkline canvas |
| `sparkline_dot_r` | `2.5` | Endpoint marker radius for live Activity Monitor sparklines |
| `sparkline_pad_y` | `4.0` | Top and bottom vertical padding inset inside sparkline canvas |
| `activity_card_min_h` | `120.0` | Uniform minimum height of Activity Monitor summary sparkline cards |
| `activity_col_cpu_w` | `72.0` | Sortable CPU percent column width in Activity Monitor table |
| `activity_col_mem_w` | `104.0` | Sortable Memory column width in Activity Monitor table |
| `activity_col_net_w` | `106.0` | Sortable Network I/O column width in Activity Monitor table |
| `activity_col_disk_w` | `106.0` | Sortable Disk I/O column width in Activity Monitor table |
| `activity_row_h` | `44.0` | Compact tabular telemetry row height in Activity Monitor table |
| `activity_hdr_h` | `32.0` | Sortable table header bar height in Activity Monitor |
| `build_log_max_h` | `260.0` | Scrollable max height for expanded BuildKit step logs viewer |
<!-- TOKENS:METRICS:END -->

## Elevation, Liquid Glass Optics, Opacity & Meter Thresholds

<!-- TOKENS:ELEVATION:BEGIN -->
| Token | Value | Role |
|---|---|---|
| `shadow_card_blur` | `10.0` | Subtle elevated card drop shadow blur radius (pt) |
| `shadow_card_dy` | `2.0` | Subtle elevated card vertical shadow offset (pt) |
| `shadow_card_alpha_dark` | `0.18` | Elevated card shadow opacity in Dark mode (0..1) |
| `shadow_card_alpha_light` | `0.05` | Delicate elevated card shadow opacity in Light mode (0..1) |
| `shadow_popover_blur` | `20.0` | Elevated floating overlay shadow blur radius (pt) |
| `shadow_popover_dy` | `6.0` | Elevated floating overlay vertical shadow offset (pt) |
| `shadow_popover_alpha_dark` | `0.34` | Deep floating overlay shadow opacity in Dark mode (0..1) |
| `shadow_popover_alpha_light` | `0.12` | Clean airy floating overlay shadow opacity in Light mode (0..1) |
| `shadow_thumb_blur` | `4.0` | Delicate elevation shadow blur under segmented control and switch thumbs (pt) |
| `shadow_thumb_dy` | `1.0` | Delicate elevation shadow vertical offset under segmented control and switch thumbs (pt) |
| `shadow_thumb_alpha_dark` | `0.22` | Control thumb shadow opacity in Dark mode (0..1) |
| `shadow_thumb_alpha_light` | `0.09` | Delicate control thumb shadow opacity in Light mode (0..1) |
| `glass_frost_overlay` | `0.65` | Matte backdrop blur opacity (0..1) for floating overlays |
| `opacity_full` | `1.0` | Fully opaque active element |
| `opacity_zero` | `0.0` | Hidden switch accent layer opacity when unchecked |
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
| `tooltip_open_delay_ms` | `450` | Native macOS cold hover delay before showing icon-only hover tooltip |
| `tooltip_cooldown_ms` | `300` | Warm sweep window across adjacent icon-only controls |
| `term_bell_ms` | `140` | Brief terminal visual bell flash duration (suppressed under Reduce Motion) |
| `activity_tick_ms` | `1000` | Active-tab-gated Activity Monitor telemetry and sparkline cadence |
<!-- TOKENS:MOTION:END -->
