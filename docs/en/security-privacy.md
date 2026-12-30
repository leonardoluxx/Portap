# Security and privacy

[Español](../security-privacy.md) | English

## General principle

The whole history lives on the user's disk and never leaves the machine: there
is no telemetry, no accounts, and no automatic cloud sync. The service only
talks to the D-Bus session bus. The only optional network request is the
**Check for updates** button in Settings → About (or
`portapctl check-update`), which only contacts GitHub Releases when explicitly
triggered by the user.

Paths (permissions applied by `storage.py`):

| Path | Content | Permissions |
|---|---|---|
| `~/.local/share/portap/` (and `images/`, `thumbnails/`) | encrypted data | `0700` |
| `~/.local/share/portap/clipboard.db.enc` | full encrypted SQLite database (AES-256-GCM) | `0600` |
| `~/.local/share/portap/images/*.enc`, `thumbnails/*.enc` | encrypted images and thumbnails (AES-256-GCM) | `0600` |
| `~/.config/portap/` | config and key fallback | `0700` |
| `~/.config/portap/config.json` | backup configuration | `0600` |
| `~/.config/portap/storage.key` | local key fallback (only when `libsecret` is unavailable) | `0600` |
| `~/.cache/portap/daemon.log` | diagnostic log (optional) | `0600` |

## Secrets on the clipboard

Three configurable layers:

1. **`x-kde-passwordManagerHint`** (`exclude-secret-hint`, on by default): if the
   clipboard owner announces that atom, the copy is discarded without reading
   the content. Only works with applications announcing it.
2. **`exclude-patterns`**: Python regular expressions over the text. Defaults to
   discarding `-----BEGIN … PRIVATE KEY-----` blocks.
3. **`exclude-windows`**: if the active window's `WM_CLASS` or title contains
   any term, nothing is stored. **Privacy profiles** add their own windows and
   patterns while active and can switch private mode on.

None of them is infallible: full protection is **private mode** (recording
paused entirely), auto-clear on inactivity or disabling history. The Settings
window says so explicitly.

## Private mode

- Turned on from the panel padlock button, the Settings switch, an optional
  shortcut (`shortcut-private` → `portapctl toggle-private`) or
  `portapctl private on`.
- While active nothing is read or stored.
- **Not persisted**: it lives in the service memory and returns to `off` on
  every start (so a restart does not leave recording paused unnoticed).
- Can be enabled automatically on screen lock (`private-on-lock`) and disabled on
  unlock (`private-off-on-unlock`), using the `ActiveChanged` signal from
  `org.cinnamon.ScreenSaver`.

## Clipboard reliability

- Portap **never** calls `clipboard.store()`, so it does not leave old snapshots
  to the desktop's `CLIPBOARD_MANAGER` (the cause of the 0.x “old content” bug).
- Before injecting `Ctrl+V`, the panel requires `VerifyItem` to confirm that the
  clipboard holds exactly the chosen item and that the selection owner is still
  Portap. Otherwise nothing is pasted and the user is warned.
- Capture is asynchronous with a timeout: an owner that does not answer never
  blocks the service.
- If another clipboard manager is active, Settings → Privacy shows it (and
  `portapctl conflicts`). Portap never kills or disables foreign processes.

## Encryption at rest (AES-256-GCM)

The entire history is stored **encrypted** via `portap/crypto.py` (backed by
`cryptography`/OpenSSL — no home-grown crypto):

- **Full database encryption**: SQLite runs **in memory** inside `portapd`
  (`PRAGMA secure_delete = ON`). On persist it is serialized and encrypted in
  full with **AES-256-GCM** into `clipboard.db.enc` (magic `PTPE1\0` + random
  96-bit nonce + ciphertext + 128-bit GCM authentication tag). Not even the
  `SQLite format 3` header, schema, timestamps, or metadata are readable.
- **No WAL/SHM leaks**: no plaintext `clipboard.db-wal` or `clipboard.db-shm`
  files are ever written to disk.
- **Images and thumbnails**: `images/<uuid>.enc` and `thumbnails/<uuid>.enc`
  are encrypted with AES-256-GCM and **per-UUID AAD** (prevents swapping files
  between rows). The panel never reads the disk: it fetches decrypted images
  and thumbnails in memory over D-Bus (`GetThumb` / `GetImage`).
- **Keyed hashes**: the `hash` column uses **HMAC-SHA256** with a secret
  subkey derived via **HKDF-SHA256**, preventing offline dictionary guesses.
- **Master key management (256-bit)**:
  - Stored by default in **`libsecret`** (Cinnamon session keyring / GNOME
    Keyring): copying `~/.local/share/portap/` yields zero key material.
  - When `libsecret` is unavailable (or `PORTAP_DATA_DIR` is set), falls back
    to a `0600` local key file (`~/.config/portap/storage.key`).
- **Migration and rotation**: legacy plaintext `clipboard.db` files migrate
  automatically (plaintext files are overwritten and removed only after
  decrypt verification). Keys can be rotated atomically with
  `portapctl rotate-key` or from **Settings → Privacy and security**.
- **Atomic writes and symlink rejection**: sensitive files are written via
  exclusive temporary files (`O_EXCL`), `fsync`, `0600` mode, and symlink
  checks.

## Export files and sync folder

- “Export” supports **passphrase encryption** using **Scrypt**
  (N=2^15, r=8, p=1) + **AES-256-GCM** (both in Settings and via
  `portapctl export --encrypt`). Importing auto-detects encrypted backups.
- Unencrypted exports are written as JSON with `0600` permissions and must be
  treated with the same care as the history itself.
- The optional pinned sync file (`portap-pinned.json`) is written atomically
  with `0600` permissions and rejects symlinks, though it stores plaintext JSON
  for cross-machine compatibility.

## Attack surface

| Vector | Assessment |
|---|---|
| Theft of `~/.local/share/portap/` | Pure AES-256-GCM ciphertext; master key lives in `libsecret` (system keyring). |
| Session bus | any process of the user can call `List` / `GetThumb` while unlocked (same model as other desktop clipboard managers). |
| Links and UUIDs | UUIDs are strictly validated (`^[0-9a-f]{32}$`) across D-Bus and storage; opening links allows only `http://` and `https://`. |
| Copied content | never executed: text is shown in `Gtk.Label` with Pango escaping and images are decoded in memory with `GdkPixbufLoader` under a size limit. |
| XTEST injection | only to the window that was active before opening the panel; never to the panel itself (`ventana-propia`) nor to `exclude-windows`. Requires X11. |
| Dependencies | Python 3, PyGObject, GTK 3, `python3-cryptography`, `libX11.so.6`, `libXtst.so.6`, `sqlite3`, and `gir1.2-secret-1` (recommended for keyring). |
| `.deb` package | installs into `/usr`, `/etc/xdg/autostart` and registers the GSettings schema; `postinst` creates no user configuration. |

## User data and uninstallation

Debian policy: removing or purging the package does **not** delete user data.
To remove it:

```bash
portapctl purge-user-data --yes
```

(or delete `~/.local/share/portap`, `~/.config/portap` and `~/.cache/portap`).
