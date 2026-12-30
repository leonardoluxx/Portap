# Portap Debian package

[Español](../packaging.md) | English

## Building

```bash
./scripts/build-deb.sh
# result: dist/portap_1.0.0_all.deb
```

The script does not need `debhelper`: it reads `debian/control`,
`debian/install` (a “source destination” manifest), assembles the tree in
`build/portap_<version>_all/`, copies the maintainer scripts (`debian/postinst`,
`prerm`, `postrm`), generates `md5sums` and packs with
`dpkg-deb --root-owner-group`.

`debian/rules` offers the same targets (`binary`, `clean`) for those expecting
the Debian interface.

## Package contents

| Path | What it is |
|---|---|
| `/usr/bin/portap` | open/hide the panel and user CLI |
| `/usr/bin/portapd` | service |
| `/usr/bin/portapctl` | control tool |
| `/usr/bin/portap-settings` | Settings window |
| `/usr/lib/portap/portap/` | Python package |
| `/usr/share/glib-2.0/schemas/org.portap.clipboard.gschema.xml` | GSettings schema |
| `/usr/share/applications/portap.desktop`, `portap-settings.desktop` | launchers |
| `/usr/share/icons/hicolor/scalable/apps/portap.svg` | icon |
| `/etc/xdg/autostart/portap-daemon.desktop` | service startup at login |
| `/usr/share/doc/portap/` | README, docs, copyright, changelog |

Dependencies: `python3`, `python3-gi`, `gir1.2-gtk-3.0`, `libglib2.0-bin`,
`libx11-6`, `libxtst6`, `dconf-gsettings-backend | gsettings-backend`,
`librsvg2-common`. Recommends `cinnamon`.

## Maintainer scripts

- **postinst**: compiles the GSettings schemas, refreshes icon and launcher
  caches and warns if a development install is found in some home directory (to
  avoid two services or two autostarts).
- **prerm**: stops Portap processes (only its own) and, on removal, deletes the
  Cinnamon shortcuts of every logged-in user (`portapctl remove-shortcuts` with
  that user's session bus).
- **postrm**: on purge, removes `/usr/lib/portap` and warns that user data is
  kept according to Debian policy; explains how to delete it
  (`portapctl purge-user-data --yes`).

### About the Super+V shortcut

The Cinnamon shortcut lives in each user's `dconf` and cannot be created from
`postinst`, which runs as root. The service itself registers it the first time
it starts in each user's session (the autostart
`/etc/xdg/autostart/portap-daemon.desktop`), and it can also be forced with:

```bash
portapctl setup
```

## Installing

```bash
sudo apt install ./dist/portap_1.0.0_all.deb
```

> **Before installing the package**, if you had the development install, remove
> it so you are not left with two services or two autostarts:
>
> ```bash
> ./scripts/uninstall-dev.sh --purge
> ```
>
> Migration of 0.x (`clipmint`) data happens by itself the first time the
> service starts: it moves `~/.local/share/clipboard-native-mint` to
> `~/.local/share/portap`, translates the old GSettings keys
> (`opacity` → `bg-opacity`, `animation` → `animation-type`, `shadow` →
> `shadow-intensity`), removes the old autostart and deletes the old Cinnamon
> shortcuts before creating the new ones.

## Uninstalling

```bash
sudo apt remove portap      # removes the program; keeps the user's history
sudo apt purge portap       # also cleans /usr/lib/portap
```

User data (`~/.local/share/portap`, `~/.config/portap`, `~/.cache/portap`) is
**not** deleted by the package (Debian policy). To delete it:

```bash
portapctl purge-user-data --yes
```

If the package was removed before deleting the data, just delete those three
folders from the home directory.

## Verifying the package

```bash
dpkg-deb --info dist/portap_1.0.0_all.deb
dpkg-deb --contents dist/portap_1.0.0_all.deb
lintian dist/portap_1.0.0_all.deb        # if lintian is installed
```

`tests/test_deb_packaging.py` automatically checks the structure of the
`debian/` tree, the syntax of the maintainer scripts and, if the `.deb` has been
built, its `control`, its contents, and that it includes no `__pycache__` nor
personal paths.
