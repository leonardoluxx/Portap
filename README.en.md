# Portap

Spanish | [English](README.en.md)

*English version of [README.md](README.md).*

Native clipboard history for **Linux Mint Cinnamon** (X11), in the style of
Windows + V: press `Super+V`, a floating panel shows what you copied (text and
images), search, pin, delete, pick… and the content is pasted straight into the
window you were working in. Fully local, no cloud, no Electron, no dependencies
beyond what the desktop already ships.

Current version: **1.0.0**. MIT licence.

## Features

- **Global shortcut** `Super+V` (configurable) to open and close the panel.
- **Text and image history** with incremental search, previews and thumbnails;
  configurable size and item limits.
- **Automatic paste**: when you pick an item, Portap copies it, **verifies the
  clipboard holds exactly that item**, restores focus to the previous window and
  injects `Ctrl+V` (or `Ctrl+Shift+V` in terminals), with a configurable delay.
  `Ctrl+C` copies without pasting.
- **Drag an item out** of the panel and drop it into another application (text,
  URLs and PNG images).
- **Edit text**: right-click → “Edit text…” or `F2` opens an editor in the
  window to tweak a text item (keeps pin, tags, uses and source; warns if it is
  empty or duplicated).
- **Undo**: after deleting an item (or clearing the history) an “Undo” bar
  appears; also `Ctrl+Z` or `portapctl undo`.
- **Pinned items** in their own section; they survive clearing and pruning.
- **Tags** (`#work`) with a dialog in the context menu (with suggestions) and
  `tag:` search; **links** with `is:link` and “Open link”.
- **Privacy profiles**: named profiles with their own excluded windows and
  patterns that can switch on private mode when activated.
- **Private mode** (pauses recording) with optional shortcut, automatic
  activation on screen lock, automatic turn-off after N minutes and “clear
  unpinned items when turning it on”.
- **Secret filtering**: discards what was copied if the app announces
  `x-kde-passwordManagerHint`, plus configurable regular expressions, excluded
  windows and app names.
- **Movable panel**: drag it from the header; it remembers the position.
- **Appearance configurable live**: colours (accent, background, text, border),
  opacity, corner radius, border width, shadow, font size, row density,
  animation type/duration, monitor, size and position, visible elements.
- **Search**: operators (`is:image`, `is:text`, `is:pinned`, `is:link`,
  `is:today`, `is:week`, `in:app`, `tag:tag`, `after:7d`, `before:2026-01-01`),
  highlighted matches, clickable filter chips, one-click filter by source app,
  quick filters `Ctrl+1`…`Ctrl+6` and a settings search box in Preferences.
- **System tray icon** with a quick menu (open, private mode, settings),
  toggleable; the icon changes in private mode.
- **Settings window** with 8 categories, 69 settings, live preview, quick
  styles and its own search box; About includes compatibility details and an
  opt-in update checker.
- **Backup**: export/import pinned items, history, a selection, or all settings
  as JSON; pinned items can sync through a folder (`portap-pinned.json`).
- **Diagnostics**: `portapctl doctor`.
- **Data stays local**: no telemetry or cloud; the only optional network
  request happens when you click “Check for updates” in About.

## Installation

### Debian package (recommended)

```bash
sudo apt install ./portap_1.0.0_all.deb
```

The package installs the commands `portap`, `portapd`, `portapctl` and
`portap-settings`, the GSettings schema, the icon, the launchers, the session
autostart and documentation under `/usr/share/doc/portap`.

Package details, install and removal: [docs/en/packaging.md](docs/en/packaging.md).

### Development install (does not touch the system)

```bash
./scripts/install-dev.sh          # writes only to ~/.local, ~/.config and dconf
```

## Usage

```bash
portap                 # open/close the panel (what Super+V does)
portap settings        # Settings window (or the ⚙ button in the panel)
portapctl status       # service status, paths and detected conflicts
portapctl doctor       # environment diagnostics
```

| Key / button | Action |
|---|---|
| type | incremental search |
| `↑` / `↓` | move selection |
| `Enter` or click | copy and paste into the previous window |
| `Ctrl+C` | copy without pasting (closes the panel) |
| `Ctrl+Z` or “Undo” | undo the last delete |
| `Ctrl+P` or star | pin / unpin |
| `Del` | delete the selected item |
| `Ctrl+1`…`Ctrl+6` | filter text / images / pinned / links / today / week |
| `Home` / `End` / `PgUp` / `PgDn` | first/last, jump 5 rows |
| `Esc` | clear the search; if empty, close the panel |
| `F2` or right-click → “Edit text…” | edit the text of an item in the window |
| right-click | menu: edit text, pin, tags, open link, copy, delete |
| drag a row | drop the content into another app |
| click the source app | filter by that application (`in:app`) |

Full reference: [docs/en/settings.md](docs/en/settings.md).

## Architecture (one paragraph)

A resident **service** (`portapd`) owns the clipboard and an SQLite database; a
GTK3 **panel** only talks D-Bus and reads GSettings; a Cinnamon **shortcut**
runs `portap`, which shows or hides the panel. Pasting uses XTEST through
`ctypes` on `libX11`/`libXtst` (no extra packages).

Details: [docs/en/architecture.md](docs/en/architecture.md) ·
[Spanish version](../docs/architecture.md).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

216 tests cover persistence, pinned items, paste rules, real XTEST, clipboard
reliability, migration, profiles, appearance, panel geometry, settings
coverage and translations, drag & drop, Debian packaging and branding.

## Repository layout

```
portap/
├── bin/                  portap, portapd, portapctl, portap-settings
├── lib/portap/           Python package (service, panel, settings, X11, i18n)
├── data/                 GSettings schema, .desktop files, icons
├── debian/               control, rules, changelog, copyright, maintainer scripts
├── docs/                 Spanish docs + docs/en/ (English)
├── scripts/              install-dev.sh, uninstall-dev.sh, build-deb.sh
├── tests/                216 tests + manual_e2e_paste.py
├── README.md · README.en.md · LICENSE · CHANGELOG.md · .gitignore
```

## Known limitations

- **X11 only**: capture, active window and XTEST injection do not work the same
  on Wayland; there, automatic paste disables itself and copying still works.
- **Local AES-256-GCM encryption**: the database and images are encrypted at
  rest with HKDF-SHA256 derived keys stored in `libsecret` (system keyring);
  exports can optionally be encrypted with Scrypt + AES-256-GCM.
- **`x-kde-passwordManagerHint`** only works with applications that announce
  it; private mode is the complete protection.
- **Private mode is not kept across sessions** (by design).
- The GUI is in Spanish and English; documentation is in Spanish and English.

## Licence

MIT — see [LICENSE](LICENSE).
