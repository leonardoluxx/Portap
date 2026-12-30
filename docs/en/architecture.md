# Portap architecture

[Español](../architecture.md) | English

## Reference environment (verified on Linux Mint 22.3)

| Item | Value |
|------|-------|
| Desktop | Cinnamon 6.6.9 (`XDG_CURRENT_DESKTOP=X-Cinnamon`), Mint-Y-Dark theme |
| Session | X11 (`DISPLAY=:0`), 1920×1080 |
| Python | 3.12, PyGObject 3.48, GTK 3.24, sqlite3 (standard module) |
| X11 | `libX11.so.6` + `libXtst.so.6` (XTEST 2.2 enabled) |
| Desktop clipboard manager | `csd-clipboard` (Cinnamon), implements `CLIPBOARD_MANAGER` |

## Components

```
                  ┌──────────────── lib/portap ────────────────┐
                  │ config · paths · i18n · keybindings        │
                  │ autostart · conflicts · migration           │
                  │ profiles · doctor · format · dialogs        │
                  │ x11 (ctypes libX11+libXtst) · paste_rules   │
                  │ appearance · storage · monitor              │
                  └──────┬────────────────────┬─────────────────┘
                         │                    │
Ctrl+C ──► bin/portapd ──┘                    │
           (service: capture, SQLite, D-Bus  │
            org.portap.Daemon)                │
                  ▲                           │
              D-Bus                           │
                  │                           │
Super+V ──► bin/portap (toggle) ──► panel process (GTK3) ──► panel.py
                                        │ verify + focus + XTEST
                                        ▼
                                   target window
bin/portap-settings ──► Settings window (GTK3) ──► GSettings + D-Bus
bin/portapctl ──► CLI (status, list, copy, pin, export, doctor…)
```

| Binary | Role |
|---|---|
| `portap` | with no arguments opens/closes the panel (`Super+V`); subcommands delegate to `portapctl`; `portap daemon` runs the service in the foreground |
| `portapd` | service: sole owner of the clipboard and the database |
| `portap-settings` | Settings window (single instance via D-Bus `org.portap.Settings`) |
| `portapctl` | control and diagnostics tool |

## Clipboard capture (asynchronous)

`Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)` + `owner-change` signal.
Reading uses the **asynchronous API** (`request_targets`, `request_text`,
`request_image`) with a 400 ms timer and up to 3 retries.

Why: the `wait_for_*` functions block the service's main loop. In real tests, if
the clipboard owner had died or did not answer, `wait_for_targets()` left
`portapd` hung: it stopped answering D-Bus and SIGTERM. With the asynchronous
API the service never blocks; if the owner does not answer, the copy is simply
discarded and logged.

Checks performed on every capture:

1. `enabled` (general setting) and private mode.
2. `TARGETS`: if it contains `x-kde-passwordManagerHint` and
   `exclude-secret-hint` is on → discarded without reading the content.
3. Active window (`_NET_ACTIVE_WINDOW`): if its class or title matches
   `exclude-windows` (including the active privacy profile) → discarded.
4. Text (`request_text`) with `max-text-bytes` and `exclude-patterns`; otherwise
   image (`request_image`) with `max-image-bytes`, re-encoded as PNG with a
   thumbnail of `thumbnail-px`.
5. **Own echo**: when copying from the history, the service records the hash of
   what it just put in the clipboard; if the next capture matches exactly it is
   ignored (and marked as ours, see below).

## Reliable copy and automatic paste

### The “old content” bug and its cause

Version 0.x called `clipboard.store()` after every `CopyItem`. That hands a
snapshot to the `CLIPBOARD_MANAGER` (`csd-clipboard`). If another application
later copied something and closed, the manager restored that old snapshot: the
paste produced old content. Reproduced with: `set_text(A) + store()` → another
app `set_text(B)` and exits → reading the clipboard returns `A`.

Fix in two layers:

1. **`store()` is not called**: the service is resident and serves the selection
   itself; `store()` is meant for applications that are about to exit.
2. **Active verification** before pasting:
   - `CopyItem` writes the content and checks it is still the owner of
     `CLIPBOARD` (`XGetSelectionOwner`, non-blocking) and that what is served
     matches, with bounded retries;
   - the panel calls `VerifyItem(uuid)` before hiding and again right before
     injecting `Ctrl+V`. `VerifyItem` answers **without blocking** (hash of the
     last own content + current selection owner). On mismatch nothing is pasted
     and the user is told to press `Ctrl+V`.

### Focus and injection

X11 through ctypes (the same mechanism `xdotool` uses internally, nothing
installed):

| Step | X11 call |
|---|---|
| Remember the active window | `XGetWindowProperty(_NET_ACTIVE_WINDOW)` on root + `WM_CLASS`, `_NET_WM_NAME`/`WM_NAME`, `_NET_WM_PID` (before mapping the panel) |
| Restore focus | EWMH `ClientMessage` `_NET_ACTIVE_WINDOW` to root (source=1); fallback `XRaiseWindow` + `XSetInputFocus` |
| Inject paste | `XTestFakeKeyEvent` (Control_L, Shift_L if needed, `v`) with `XFlush`/`XSync` |

`paste_rules.plan_paste()` decides (pure function, tested without X11) and
returns `enabled`, `modifier` and `reason`: `desactivado`, `sin-XTEST`,
`sin-ventana-destino`, `ventana-propia`, `ventana-excluida` or `ok`.
`resolve_modifier()` chooses `Ctrl+V` or `Ctrl+Shift+V` (in `auto` mode, apps in
`paste-terminal-apps` get `Ctrl+Shift+V`).

### Conflicts with other clipboard managers

`conflicts.py` detects (read-only; never kills anything) known managers by
process name (`/proc`) and by autostart entries (`~/.config/autostart` and
`/etc/xdg/autostart`): CopyQ, GPaste, clipman, Parcellite, ClipIt, Diodon,
Clipman (Xfce), Clipcat, greenclip, Klipper, ClipQ.

- Logged at startup; exposed in `GetStatus().conflicts` and in Settings →
  Privacy; `portapctl conflicts` prints it.
- Portap does not depend on other managers being absent: thanks to the
  verification, if another manager steals the selection just before pasting,
  Portap refuses to paste foreign content and warns.

## Privacy profiles

`lib/portap/profiles.py` stores profiles in `privacy-profiles` (JSON) and the
active one in `active-profile`. A profile has `name`, `exclude-windows`,
`exclude-patterns` and `private-mode`.

- `Config.exclude_windows()` / `exclude_patterns()` merge the active profile's
  lists with the global ones (deduplicated), so the monitor applies them with no
  changes.
- When `active-profile` changes the service calls `_apply_active_profile()`:
  private mode is turned on if the profile asks for it, remembering whether the
  profile turned it on (`_profile_private_applied`) to turn it off when the
  profile is cleared; a manually enabled private mode is never turned off.
  Editing profiles (`privacy-profiles`) reapplies it only if the active profile
  changed its private mode.
- `GetStatus()` includes `active_profile`; the panel footer shows it
  (`perfil: Work`).

## Drag and drop of rows

Each row wraps its content in a `Gtk.EventBox` (needs its own window to be a
drag source in GTK3) with `drag_source_set` and `drag-data-get` (GTK signature including the `time`
argument: widget, context, selection_data, info, time, data): text →
`text/plain` + `UTF8_STRING`, links additionally `text/uri-list`, images →
`image/png` (via `GetItem().image_path`). After a successful drop the panel
hides itself. End-to-end real test in `tests/test_drag_drop.py` using XTEST and
a destination window (text, image and `text/uri-list`).

## Data model

```sql
CREATE TABLE items (
    uuid TEXT PRIMARY KEY, kind TEXT, content TEXT, hash TEXT UNIQUE,
    bytes INTEGER, width INTEGER, height INTEGER, mime TEXT,
    created_at REAL, updated_at REAL, pinned INTEGER, uses INTEGER,
    source TEXT, tags TEXT
);
```

- Deduplication by `hash`; modes `move-top`, `discard`, `allow`.
- Pruning by age, count and total size (DB + images + thumbnails); pinned items
  are protected when `pinned-survive-clear` is on. SQLite runs in WAL mode with
  `synchronous=NORMAL`.
- `source` holds the detecting app's `WM_CLASS` class (lowercase) and `tags` a
  comma-separated list (max 12 tags, 40 chars each).
- Searching: `LIKE` with escaping for `%`, `_` and `\`; operators are parsed by
  `storage.parse_query()` (`is:image|text|pinned|link|today|week`,
  `in:<app>`, `tag:<tag>`, `after:`/`before:`).

## Undo, source and operator search

- **Undo**: deleting an item (or clearing the history) keeps a snapshot in
  memory (row + PNG/thumbnail for images) in a stack of up to 10 operations and
  128 items each. `UndoDelete` restores the last one; the panel shows an “Undo”
  bar (9 s) and accepts `Ctrl+Z`; the CLI has `portapctl undo`.
- **Source app**: capture reads the active window's `WM_CLASS`, keeps the class
  part in lowercase (`source`). It is shown in the metadata (as a clickable chip
  that toggles `in:<app>`) and is searchable.
- **Search operators** (`storage.parse_query`): `is:image`, `is:text`,
  `is:pinned`, `is:link`, `in:<app>`, `tag:<tag>` / `etiqueta:`,
  `after:`/`desde:`, `before:`/`hasta:`, `is:today`, `is:week`; the rest is free
  text over content, MIME, source and tags.
- **Statistics**: `Stats` returns totals per kind, DB size, date bounds and top
  sources/tags (`portapctl stats`).

## Tray icon and startup

- `tray.py` creates a tray icon with `Gtk.StatusIcon` (the classic X11 tray that
  Cinnamon uses) with menu: Open history, Private mode (checkable), Settings;
  left click opens the panel. No destructive actions. Toggled live with
  `show-tray-icon` (`set_visible(True/False)`), so the icon really disappears
  when disabled. The **icon changes** (`portap` / `portap-private` with a
  padlock) and the tooltip too when private mode is on. If `Gtk.StatusIcon` were
  missing, `AyatanaAppIndicator3` is used as a fallback (its indicator cannot be
  hidden live: it stays in the tray until the panel restarts).
- `portap` (no arguments) starts `portapd` if it is not on the session bus,
  waits until it answers and opens the panel, so the first `Super+V` after login
  always works.

## D-Bus

### `org.portap.Daemon` — `/org/portap/Daemon`

`List`, `CopyItem`, `VerifyItem`, `SetPinned`, `SetTags`, `GetItem`, `Delete`,
`ClearAll`, `UndoDelete`, `SetPrivate`, `TogglePrivate`, `Export`, `Import`,
`Stats`, `Optimize`, `GetStatus`, `Ping` and the `Changed` signal.

### `org.portap.Panel` — `/org/portap/Panel`
`Toggle`, `Show`, `Hide`, `Present`, `IsVisible`.

### `org.portap.Settings` — `/org/portap/Settings`
`Present` (single instance).

## Cinnamon shortcuts

- `org.cinnamon.desktop.keybindings` → `custom-list` with `customN` entries.
- `org.cinnamon.desktop.keybindings.custom-keybinding` (relocatable) at
  `/org/cinnamon/desktop/keybindings/custom-keybindings/<entry>/`.
- `keybindings.js` only reloads when `custom-list` changes: the list is written
  with `__dummy__` and then without it, with `Gio.Settings.sync()` (dconf writes
  asynchronously).
- GSettings is the source of truth (`shortcut`, `shortcut-private`); the service
  reconciles on startup and when they change. Foreign shortcuts are never
  overwritten: a free `customN` is chosen and only entries whose command is
  Portap's are touched.

## Panel and appearance

- Borderless GTK3 window, RGBA; the background is painted by the root box
  `.portap-surface` (with `app_paintable` GTK does not paint the window
  background).
- The whole CSS is regenerated whenever any Appearance setting changes
  (`appearance.build_panel_css`) and reloaded into the `CssProvider`.
- Dragged from the header (via a drag handle); it stores `panel-x`/`panel-y`
  (enabling `remember-position`); the position is clamped to the chosen monitor
  (`clamp_position`).
- “Pinned” and “Recent” sections; the shortcut footer lives inside the card with
  its own separator; the row selected with the keyboard is scrolled into view.
- **Context menu (right-click)** does not hide the panel. While the menu is open
  `focus-out` is ignored (`_menu_open`); when it closes, the panel hides if the
  pointer ended outside it, and stays open when the chosen action opens a dialog
  (“Edit text…”, “Tags…”, delete confirmation) through `_modal_open`. The menu
  is destroyed deferred so the clicked item's `activate` signal is not lost.
- **Text editor**: “Edit text…” or `F2` opens a modal dialog with a
  `Gtk.TextView` holding the full text (`GetItem`); saves with the button or
  `Ctrl+Enter`, cancels with `Esc`; on save it calls `UpdateText` and refreshes
  the list keeping the selection.

## Settings backup and maintenance

- `Config.export_settings()` / `import_settings()` (type validation with
  `_coerce`); actions in Settings → Advanced.
- Export selection: the Settings viewer trims a full `Export` to the selected
  uuids; the CLI has `export --query`.
- Viewer refresh: `Changed` notifications are coalesced with a 250 ms debounce.
- Maintenance: `Storage.cleanup_orphans()` (deletes PNG/thumbnails without a DB
  row; runs at startup) and `Storage.vacuum()`; D-Bus `Optimize` →
  `portapctl optimize`.
- `portap.format.human_size()` is the single implementation of readable sizes.

## Migration from 0.x

See [settings.md](settings.md#migration-from-version-0x-clipmint). It runs once
and covers data, JSON, GSettings (renamed keys), autostart and shortcuts.

## Limitations (real)

- X11 only: Wayland has no XTEST and no global `_NET_ACTIVE_WINDOW`.
- Applications that ignore focus may receive `Ctrl+V` elsewhere.
- Storage encryption is not available.
- `x-kde-passwordManagerHint` depends on each application.
