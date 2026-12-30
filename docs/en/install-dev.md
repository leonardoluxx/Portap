# Development install and testing

[Español](../install-dev.md) | English

Everything happens inside `~/.local`, `~/.config`, `~/.cache`, the project and
the user's `dconf`. Nothing on the system is touched. For the installable
package see [packaging.md](packaging.md).

## Requirements (already present on Linux Mint Cinnamon)

Python 3 with PyGObject and GTK 3, `sqlite3` (standard module),
`glib-compile-schemas` and `gsettings`, `libX11.so.6`, `libXtst.so.6` (XTEST) and
`dconf`. `install-dev.sh` checks them and stops if anything is missing (it never
installs anything by itself).

## Install into the home directory

```bash
./scripts/install-dev.sh
```

Effects:

| Action | Path |
|---|---|
| executable links | `~/.local/bin/{portap,portapd,portapctl,portap-settings}` |
| compiled GSettings schema | `~/.local/share/glib-2.0/schemas/org.portap.clipboard.gschema.xml` |
| icon | `~/.local/share/icons/hicolor/scalable/apps/portap.svg` |
| launchers | `~/.local/share/applications/{portap,portap-settings}.desktop` |
| service autostart | `~/.config/autostart/portap-daemon.desktop` |
| Cinnamon shortcuts | `Super+V` → `portap` |
| 0.x leftovers | cleaned (`clipmint-*` commands, old schema, autostart, shortcuts) and data/settings migrated |

Options: `--no-keybinding`, `--no-autostart`, `--start`.

## Start the service

```bash
portapd --verbose &          # or: portap daemon --verbose
```

Expected output:

```
[portapd] sin conflictos: ningún otro gestor de portapapeles detectado
[portapd] bus listo: org.portap.Daemon en /org/portap/Daemon
[portapd] demonio arrancado; datos en /home/<usuario>/.local/share/portap
```

Checks:

```bash
portapctl ping       # -> pong
portapctl status     # JSON: version, count, db_path, xtest_available, conflicts…
portapctl conflicts  # other detected managers
```

## Capture and panel

1. Copy text with `Ctrl+C` and an image (“Copy to clipboard”).
2. `portapctl list` should show the entries, newest first.
3. `portap` (or `Super+V`) opens the panel:
   - header: search, padlock, gear, trash, close;
   - “Pinned” and “Recent” sections; the shortcut footer stays inside the card;
   - **dragging the header** moves the panel and remembers the position
     (`remember-position` becomes `true`, `panel-x`/`panel-y` are stored);
   - `↑`/`↓`, `Enter`, `Ctrl+P`, `Del`, `Esc`, click outside.
   - drag a row to another application, or click the source app to filter by it.

## Automatic paste

1. Open an application with a text field.
2. `Super+V` and pick an entry with a click or `Enter`.
3. The panel hides, the window regains focus and the text is pasted by itself.

End-to-end automatic test (moves focus and opens a window):

```bash
python3 tests/manual_e2e_paste.py     # -> OK: pegado automático verificado
```

In terminals with `paste-mode = auto`, `Ctrl+Shift+V` is sent.

## Settings

```bash
portap-settings          # or the gear button in the panel
portap-settings --category appearance
```

Checks that changes are live:

```bash
gsettings set org.portap.clipboard accent-color '#5294e2'
gsettings set org.portap.clipboard corner-radius 20
gsettings set org.portap.clipboard max-items 5        # the service prunes at once
portapctl status | grep '"count"'
```

## Reliable paste regression

Scenario of the old bug (another app copies and exits; then an entry from the
history is chosen):

```bash
printf 'otro-contenido' | xclip -selection clipboard -i &
sleep 0.5; pkill -x xclip       # the owner dies
portapctl copy <UUID>           # choose an entry
xclip -o -selection clipboard   # must return the chosen content, not the old one
```

## Automated tests

```bash
python3 -m unittest discover -s tests -v
```

They cover: persistence, pinned items, paste rules, real XTEST, clipboard
reliability, migration, profiles, appearance, geometry, settings coverage, i18n,
drag and drop and packaging. Those using the clipboard require `$DISPLAY` and no
other `portapd` running.

## Uninstall

```bash
./scripts/uninstall-dev.sh            # keeps the history
./scripts/uninstall-dev.sh --purge    # also removes the data
```
