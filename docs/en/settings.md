# Portap settings

[Español](../settings.md) | English

All settings live in **GSettings**, schema `org.portap.clipboard`. The service,
the panel and the Settings window listen to `changed`, so **any change applies
live** from the window (`portap-settings`), from the panel or with `gsettings`.

```bash
gsettings get org.portap.clipboard max-items
gsettings set org.portap.clipboard max-items 500
gsettings reset-recursively org.portap.clipboard     # defaults
```

The Settings window opens with `portap-settings`, the ⚙ button in the panel or
the menu launcher. It is a window of its own (not a `cinnamon-settings`
module) so nothing is written to `/usr/share/cinnamon`.

## General

| Setting | Key | Type | Default | Notes |
|---|---|---|---|---|
| Enable history | `enabled` | b | `true` | When `false` nothing is recorded. |
| Start with the session | `autostart` | b | `true` | Writes/hides the user autostart; respects the system one (`/etc/xdg/autostart`). |
| Shortcut to open the panel | `shortcut` | s | `<Super>v` | Reconciled with `org.cinnamon.desktop.keybindings`. |
| Shortcut for private mode | `shortcut-private` | s | `''` | Runs `portapctl toggle-private`. |
| Language | `language` | s | `auto` | `auto`, `es`, `en`. The panel applies it live; the Settings window shows it after reopening. |
| Show the system tray icon | `show-tray-icon` | b | `true` | Icon with quick menu (open, private mode, settings); left click opens the panel. Shown and hidden live. Ignored quietly if no tray is available. |

## History

| Setting | Key | Type | Default | Range | Notes |
|---|---|---|---|---|---|
| Maximum number of items | `max-items` | u | `200` | 0–10000 | 0 = unlimited. Pinned items are not counted. |
| Maximum text size | `max-text-bytes` | u | `1048576` | 1 KiB–64 MiB (UI) | Larger texts are discarded. |
| Maximum image size | `max-image-bytes` | u | `8388608` | 1–128 MiB (UI) | On the re-encoded PNG. |
| Thumbnail size | `thumbnail-px` | u | `320` | 64–1024 | Longest side. |
| Maximum history size | `max-db-mb` | u | `200` | 0–8192 | DB + images; oldest unpinned items are removed. |
| Duplicate items | `duplicate-mode` | s | `move-top` | `move-top`, `discard`, `allow` | — |
| List order | `sort-order` | s | `recent` | `recent`, `usage` | `usage` = times pasted. |
| Maximum age | `max-age-days` | u | `30` | 0–3650 | Automatic pruning. |
| Confirm before deleting | `confirm-delete` | b | `true` | — | Asks for confirmation (with a “Don't ask again” box) when deleting an item or clearing the history. |
| History contents | viewer (Settings → History) | — | — | — | Lists current items with preview, metadata, selection checkbox and delete button. Summary with total, pinned and tags. Bulk actions: select all, pin, tag, export selection and delete (with confirmation). Refreshes with a debounce when the history changes. |

### Search with operators

The search box (and `portapctl list`) accepts plain words mixed with operators:

| Operator | Example | Effect |
|---|---|---|
| `is:image` | `is:image screenshot` | images only |
| `is:text` | `is:text password` | text only |
| `is:pinned` | `is:pinned` | pinned items only |
| `in:<app>` | `in:firefox` | copied from an application whose class name contains that text |
| `after:` / `desde:` | `after:7d`, `after:2026-12-01` | newer items (`YYYY-MM-DD` or relative `Nd`/`Nh`) |
| `before:` / `hasta:` / `antes:` | `before:24h` | older items |
| `is:today` / `is:week` | — | today / last 7 days (`Ctrl+5` and `Ctrl+6` in the panel) |
| `tag:<tag>` / `etiqueta:<tag>` | `tag:work` | items with that tag (exact match) |
| `is:link` | `is:link` | texts that are an http(s) URL |

Free text searches content, MIME type, source and tags. In the panel, free words
are shown in bold and every recognised operator appears as a chip under the
search box; clicking the chip removes that filter. The **source application** of
each row is a button: clicking it filters by it (`in:app`). Quick filters:
`Ctrl+1` text, `Ctrl+2` images, `Ctrl+3` pinned, `Ctrl+4` links, `Ctrl+5` today
and `Ctrl+6` last week. Each entry shows its source application in the metadata
(e.g. `texto · 1.2 KiB · 3 líneas · firefox`).

## Pinned items

| Setting | Key | Type | Default | Notes |
|---|---|---|---|---|
| Keep pinned items when clearing | `pinned-survive-clear` | b | `true` | With `true`, neither “clear” nor pruning touches pinned items. |
| Maximum pinned items | `pinned-max` | u | `0` | 0 = unlimited. |
| Pinned items sync folder | `pinned-sync-dir` | s | `''` | If a folder is chosen, `portap-pinned.json` is written there and watched: changes from another machine are imported without duplicates. Unpinning is not propagated. |
| Export / Import pinned items | actions | — | — | JSON with text and images; importing never duplicates. |

## Privacy and security

| Setting | Key | Type | Default | Notes |
|---|---|---|---|---|
| Private mode | in-memory state | — | `false` | Over D-Bus (`SetPrivate`/`TogglePrivate`). Not persisted. |
| Privacy profiles | `privacy-profiles`, `active-profile` | s (JSON) / s | `''` | Named profiles: own excluded windows, excluded patterns and private-mode state. The active profile **adds** its exclusions to the global ones and turns private mode on if the profile asks for it (clearing the profile turns it off only if the profile had enabled it; a manually enabled private mode is never turned off). Managed in Settings → Privacy or with `portapctl profiles` / `profile-*`. |
| Turn private mode off automatically | `private-auto-off-minutes` | u | `0` | 0–600 min. When reached, private mode turns itself off. |
| Clear unpinned items when turning private mode on | `clear-on-private` | b | `false` | Deletes recent history when enabled; pinned items are kept. |
| Private mode on screen lock | `private-on-lock` | b | `false` | `ActiveChanged` signal from `org.cinnamon.ScreenSaver`. |
| Turn off when unlocked | `private-off-on-unlock` | b | `false` | Only if the lock enabled it. |
| Discard announced secrets | `exclude-secret-hint` | b | `true` | Honours `x-kde-passwordManagerHint`. Imperfect layer. |
| Excluded text patterns | `exclude-patterns` | as | `['-----BEGIN [A-Z ]*PRIVATE KEY-----']` | Python regexes. |
| Excluded windows | `exclude-windows` | as | `[]` | Part of the active window's `WM_CLASS` or title. |
| Clear after inactivity | `auto-clear-minutes` | u | `0` | 0 = never; clears unpinned items. |
| Clear history | action | — | — | Confirmation with a box to include pinned items (and in the panel a dialog honouring `confirm-delete`). |
| Storage encryption | — | — | **not available** | Would require GnuPG or libsecret; `0700`/`0600` permissions as mitigation. |
| Other clipboard managers | informational | — | — | Shows detected managers (processes and autostart). Kills nothing. |

## Appearance

Empty values (`''`) mean “use the theme colour” (Mint-Y).

| Setting | Key | Type | Default | Range / values | Notes |
|---|---|---|---|---|---|
| Theme | `theme` | s | `system` | `system`, `light`, `dark` | Forces light/dark in the panel. |
| Panel width | `panel-width` | u | `660` | 360–1400 px | — |
| Panel height | `panel-height` | u | `540` | 220–1100 px | — |
| Screen position | `panel-position` | s | `center` | `center`, `cursor`, `top-left`, `top-right`, `bottom-center` | Ignored when “remember position” is on. |
| Monitor | `panel-monitor` | s | `auto` | `auto`, `primary`, `0`, `1`, `2` | `auto` = monitor under the pointer. |
| Remember last position | `remember-position` | b | `false` | — | Turned on automatically when the panel is dragged. |
| X / Y position | `panel-x`, `panel-y` | i | `0` | — | Internal; saved while dragging. |
| Accent colour | `accent-color` | s | `''` | `''` or `#rrggbb` | Mint/teal/blue/… palette or a custom colour. |
| Background colour | `bg-color` | s | `''` | `''` or `#rrggbb` | — |
| Background opacity | `bg-opacity` | u | `100` | 0–100 % | — |
| Text colour | `fg-color` | s | `''` | `''` or `#rrggbb` | — |
| Border colour | `border-color` | s | `''` | `''` or `#rrggbb` | — |
| Border width | `border-width` | u | `1` | 0–4 px | 0 = no border. |
| Corner radius | `corner-radius` | u | `12` | 0–28 px | — |
| Shadow intensity | `shadow-intensity` | u | `60` | 0–100 % | 0 = no shadow. |
| Font size | `font-scale` | u | `100` | 80–140 % | Panel and Settings window. |
| Row density | `row-density` | s | `normal` | `compact`, `normal`, `comfortable` | — |
| Preview lines | `preview-lines` | u | `2` | 1–5 | — |
| Animation | `animation-type` | s | `fade` | `none`, `fade`, `scale` | — |
| Animation duration | `animation-duration` | u | `105` | 0–400 ms | — |
| Show the header | `show-header` | b | `true` | — | Search box and buttons. |
| Show the shortcut footer | `show-footer` | b | `true` | — | Bottom bar. |
| Show pin and delete buttons | `show-row-buttons` | b | `true` | — | — |
| Show image thumbnails | `show-thumbnails` | b | `true` | — | — |
| Show metadata | `show-metadata` | b | `true` | — | Type, size, lines and date. |
| Show the source application | `show-source` | b | `true` | — | Name of the application the item was copied from. |

### Drag and drop

Any row can be **dragged** to another application: `text/plain` and
`UTF8_STRING` are offered for texts, `text/uri-list` as well for links, and
`image/png` for images. After a successful drop the panel hides. It works on X11
with destinations accepting those formats (GTK editors, browsers, terminals…).

## Behaviour

| Setting | Key | Type | Default | Values | Notes |
|---|---|---|---|---|---|
| Paste automatically on selection | `paste-auto` | b | `true` | — | Copy → verify → restore focus → XTEST. |
| Paste combination | `paste-mode` | s | `auto` | `auto`, `ctrl-v`, `ctrl-shift-v` | `auto`: Ctrl+Shift+V in the applications listed below. |
| Terminal applications | `paste-terminal-apps` | as | list of known terminals | — | Window classes (`WM_CLASS`) where automatic mode uses Ctrl+Shift+V. Editable. |
| Automatic paste delay | `paste-delay-ms` | u | `110` | 0–500 ms | Wait between activating the window and sending the combination. |
| Close the panel on selection | `close-on-select` | b | `true` | — | — |
| Close the panel when it loses focus | `close-on-focus-out` | b | `true` | — | — |
| Remember the last search | `remember-search` | b | `false` | — | In the panel process memory. |
| Focus when opening the panel | `focus-on-open` | s | `search` | `search`, `first-row`, `list` | — |

## Advanced

| Item | Source | Notes |
|---|---|---|
| Database | `GetStatus().db_path` | Read only: `~/.local/share/portap/clipboard.db`. |
| Current size | `GetStatus().db_size_bytes` | DB + images + thumbnails. |
| Export / Import history | D-Bus `Export`/`Import` | Import adds and updates; never deletes. |
| Diagnostic log | `diagnostics-log` (b, `false`) | Writes `~/.cache/portap/daemon.log`. |
| Log file | `GetStatus().log_path` | — |
| Panel shortcuts | informational | Summary of shortcuts (↑↓, Enter, Ctrl+C, Del, Ctrl+Z, Ctrl+P, Ctrl+1..6, Esc, right-click, drag…). |
| Export settings | action | Saves all settings to a JSON file (`portap-settings`). |
| Import settings | action | Applies an exported JSON after confirming; validates types and skips unknown keys. |
| Open data folder | action | Opens `~/.local/share/portap` in the file manager. |
| Reset settings | action | `Config.reset_all()`. |

## Settings search

The Settings window sidebar has a **“Search settings…”** box: it filters rows on
every page by their text (title, help, options) and jumps to the first category
with matches. Clearing it shows everything again.

## About

Name **Portap**, version **1.0.0**, MIT licence, a short description, the author
(“Developed by leonardoluxx”) and a link to the GitHub repository
(`https://github.com/leonardoluxx/Portap`). No local paths, no defensive notes.

## Migration from version 0.x

On first start, `portapd` (or `portapctl setup`) runs the migration once (marker
in `~/.config/portap/.migrated-from-v0`):

1. Moves `~/.local/share/clipboard-native-mint` → `~/.local/share/portap`.
2. Copies `~/.config/clipboard-native-mint/config.json` →
   `~/.config/portap/config.json` if missing.
3. Copies keys from `org.clipmint.clipboard` to `org.portap.clipboard` (reading
   the old schema if still installed or `dconf dump` otherwise), renaming:
   - `opacity` → `bg-opacity`
   - `animation` (bool) → `animation-type` (`fade` / `none`)
   - `shadow` (bool) → `shadow-intensity` (`60` / `0`)
4. Removes the old user autostart and the `clipmint-*` Cinnamon shortcuts (new
   ones are created from the migrated settings).

Values already set in the new schema are never overwritten.

## Limitations

- Everything is **X11**: capture, active window, focus and XTEST. On Wayland
  automatic paste disables itself (`xtest_available = false`).
- `x-kde-passwordManagerHint` is only announced by some applications.
- **Encryption**: not implemented (see above).
- `remember-search` lives in the panel process memory.
- `font-scale` affects the panel and the Settings window, not the rest of GTK.
