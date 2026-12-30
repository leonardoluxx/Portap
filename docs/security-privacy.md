# Seguridad y privacidad

Español | [English](en/security-privacy.md)

## Principio general

Todo el historial vive en el disco del usuario y no sale del equipo: no hay
telemetría, ni cuentas, ni sincronización automática en la nube. El servicio
solo habla con el bus de sesión de D-Bus. La única conexión de red opcional es
el botón **Buscar actualizaciones** en Ajustes → Acerca de (o
`portapctl check-update`), que solo consulta GitHub Releases cuando el usuario
lo solicita explícitamente.

Rutas (permisos aplicados por `storage.py`):

| Ruta | Contenido | Permisos |
|---|---|---|
| `~/.local/share/portap/` (y `images/`, `thumbnails/`) | datos cifrados | `0700` |
| `~/.local/share/portap/clipboard.db.enc` | base de datos SQLite completa cifrada (AES-256-GCM) | `0600` |
| `~/.local/share/portap/images/*.enc`, `thumbnails/*.enc` | imágenes y miniaturas cifradas (AES-256-GCM) | `0600` |
| `~/.config/portap/` | configuración y respaldo de clave | `0700` |
| `~/.config/portap/config.json` | configuración de respaldo | `0600` |
| `~/.config/portap/storage.key` | respaldo local de clave (solo si no hay `libsecret`) | `0600` |
| `~/.cache/portap/daemon.log` | registro de diagnóstico (opcional) | `0600` |

## Secretos en el portapapeles

Tres capas configurables:

1. **`x-kde-passwordManagerHint`** (`exclude-secret-hint`, activo por defecto):
   si el dueño del portapapeles anuncia ese átomo, la copia se descarta sin leer
   el contenido. Solo funciona con aplicaciones que lo anuncian.
2. **`exclude-patterns`**: expresiones regulares de Python sobre el texto. Por
   defecto descarta bloques `-----BEGIN … PRIVATE KEY-----`.
3. **`exclude-windows`**: si el `WM_CLASS` o el título de la ventana activa
   contiene alguno de los términos, no se guarda nada.

Ninguna es infalible: la protección completa es el **modo privado** (pausa total
del registro), el auto-borrado por inactividad o desactivar el historial. La
ventana de Ajustes lo indica explícitamente.

## Modo privado

- Se activa con el botón candado del panel, el interruptor de Ajustes, un atajo
  opcional (`shortcut-private` → `portapctl toggle-private`) o
  `portapctl private on`.
- Mientras está activo no se lee ni se guarda nada.
- **No se persiste**: vive en memoria del servicio y vuelve a `off` en cada
  arranque (así un reinicio no deja el registro pausado sin avisar).
- Puede activarse automáticamente al bloquear la pantalla
  (`private-on-lock`) y desactivarse al desbloquear (`private-off-on-unlock`),
  usando la señal `ActiveChanged` de `org.cinnamon.ScreenSaver`.

## Fiabilidad del portapapeles

- Portap **no** llama a `clipboard.store()`, de modo que no deja instantáneas
  antiguas al `CLIPBOARD_MANAGER` del escritorio (causa del bug de «contenido
  antiguo» de la v0.x).
- Antes de inyectar `Ctrl+V`, el panel exige que `VerifyItem` confirme que el
  portapapeles contiene exactamente el elemento elegido y que el dueño de la
  selección sigue siendo Portap. Si no, no se pega nada y se avisa.
- La captura es asíncrona y con tiempo máximo: un dueño que no responde no
  bloquea el servicio.
- Si otro gestor de portapapeles está activo, Ajustes → Privacidad lo muestra
  (y `portapctl conflicts`). Portap no mata ni desactiva procesos ajenos.

## Cifrado en reposo (AES-256-GCM)

Todo el historial se guarda **cifrado** mediante `portap/crypto.py` (usando la
biblioteca estándar `cryptography`/OpenSSL, sin algoritmos caseros):

- **Base de datos completa**: SQLite corre **en memoria** dentro de `portapd`
  (`PRAGMA secure_delete = ON`). Al persistir se serializa y se cifra íntegra
  con **AES-256-GCM** en `clipboard.db.enc` (cabecera `PTPE1\0` + nonce
  aleatorio de 96 bits + texto cifrado + etiqueta de autenticación GCM de 128
  bits). Ni la cabecera `SQLite format 3`, ni el esquema, ni fechas, ni
  metadatos quedan legibles.
- **Sin fugas en WAL/SHM**: no se generan ficheros `clipboard.db-wal` ni
  `clipboard.db-shm` en texto plano en disco.
- **Imágenes y miniaturas**: `images/<uuid>.enc` y `thumbnails/<uuid>.enc` se
  cifran con AES-256-GCM y **AAD ligada al UUID** (impide intercambiar
  ficheros entre filas). El panel nunca lee el disco: obtiene las miniaturas
  descifradas en memoria por D-Bus (`GetThumb` / `GetImage`).
- **Hashes con clave**: la columna `hash` usa **HMAC-SHA256** con una subclave
  secreta derivada por **HKDF-SHA256**, evitando ataques de diccionario.
- **Gestión de la clave maestra (256 bits)**:
  - Por defecto se guarda en **`libsecret`** (llavero de sesión de Cinnamon /
    GNOME Keyring): si alguien copia `~/.local/share/portap/` no tiene la clave.
  - Si `libsecret` no está disponible (o con `PORTAP_DATA_DIR`), se usa el
    respaldo `~/.config/portap/storage.key` con permisos `0600`.
- **Migración y rotación**: una base antigua `clipboard.db` se migra
  automáticamente (solo tras verificar el descifrado se sobrescriben y borran
  los originales en texto plano). Se puede rotar la clave con
  `portapctl rotate-key` o desde **Ajustes → Privacidad y seguridad**.
- **Escritura atómica y symlinks**: todos los ficheros sensibles se escriben
  con temporal exclusivo (`O_EXCL`), `fsync`, permisos `0600` y rechazo de
  enlaces simbólicos.

## Ficheros de exportación y sincronización

- «Exportar» permite **cifrar** el archivo con contraseña mediante **Scrypt**
  (N=2^15, r=8, p=1) + **AES-256-GCM** (tanto en Ajustes como con
  `portapctl export --encrypt`). Al importar se detecta automáticamente si el
  archivo está cifrado.
- Si eliges exportar **sin cifrar**, se escribe JSON en texto plano con permisos
  `0600` y debe tratarse con el mismo cuidado que el historial.
- La carpeta de sincronización opcional de fijados (`portap-pinned.json`) se
  escribe atómicamente con permisos `0600` y rechaza enlaces simbólicos, pero
  contiene texto plano para interoperar entre equipos.

## Superficie de ataque

| Vector | Evaluación |
|---|---|
| Robo de `~/.local/share/portap/` | Solo texto cifrado AES-256-GCM; la clave reside en `libsecret` (llavero del sistema). |
| Bus de sesión | cualquier proceso del usuario puede llamar a `List` / `GetThumb` mientras la sesión está abierta (mismo modelo que otros gestores de escritorio). |
| Enlaces y UUID | Los UUID se validan (`^[0-9a-f]{32}$`) en D-Bus y almacenamiento; al abrir enlaces solo se aceptan `http://` y `https://`. |
| Contenido copiado | nunca se ejecuta: el texto se muestra en `Gtk.Label` con escape Pango y las imágenes se decodifican en memoria con `GdkPixbufLoader` bajo límite de tamaño. |
| Inyección XTEST | solo hacia la ventana que estaba activa antes de abrir el panel; nunca al propio panel (`ventana-propia`) ni a ventanas de `exclude-windows`. Requiere X11. |
| Dependencias | Python 3, PyGObject, GTK 3, `python3-cryptography`, `libX11.so.6`, `libXtst.so.6`, `sqlite3`, y `gir1.2-secret-1` (recomendado para el llavero). |
| Paquete `.deb` | instala en `/usr`, `/etc/xdg/autostart` y registra el esquema GSettings; el `postinst` no crea configuraciones de usuario. |

## Datos del usuario y desinstalación

Política Debian: al desinstalar o purgar el paquete **no** se borran los datos
del usuario. Para eliminarlos:

```bash
portapctl purge-user-data --yes
```

(o borrar `~/.local/share/portap`, `~/.config/portap` y `~/.cache/portap`).
