# Arquitectura de Portap

Español | [English](en/architecture.md)

## Entorno de referencia (verificado en Linux Mint 22.3)

| Dato | Valor |
|------|-------|
| Escritorio | Cinnamon 6.6.9 (`XDG_CURRENT_DESKTOP=X-Cinnamon`), tema Mint-Y-Dark |
| Sesión | X11 (`DISPLAY=:0`), 1920×1080 |
| Python | 3.12, PyGObject 3.48, GTK 3.24, sqlite3 (módulo estándar) |
| X11 | `libX11.so.6` + `libXtst.so.6` (XTEST 2.2 activo) |
| Gestor de portapapeles del escritorio | `csd-clipboard` (Cinnamon), implementa `CLIPBOARD_MANAGER` |

## Componentes

```
                  ┌──────────────── lib/portap ────────────────┐
                  │ config · paths · i18n · keybindings        │
                  │ autostart · conflicts · migration           │
                  │ x11 (ctypes libX11+libXtst) · paste_rules   │
                  │ appearance · storage · monitor              │
                  └──────┬────────────────────┬─────────────────┘
                         │                    │
Ctrl+C ──► bin/portapd ──┘                    │
           (servicio: captura, SQLite, D-Bus │
            org.portap.Daemon)                │
                  ▲                           │
              D-Bus                           │
                  │                           │
Super+V ──► bin/portap (toggle) ──► proceso del panel (GTK3) ──► panel.py
                                        │ verifica + foco + XTEST
                                        ▼
                                   ventana destino
bin/portap-settings ──► ventana de Ajustes (GTK3) ──► GSettings + D-Bus
bin/portapctl ──► CLI (status, list, copy, pin, export, setup…)
```

| Binario | Papel |
|---|---|
| `portap` | sin argumentos abre/oculta el panel (atajo `Super+V`); con subcomandos delega en `portapctl`; `portap daemon` arranca el servicio en primer plano |
| `portapd` | servicio: único dueño del portapapeles y de la base de datos |
| `portap-settings` | ventana de Ajustes (instancia única por D-Bus `org.portap.Settings`) |
| `portapctl` | herramienta de control y diagnóstico |

## Captura del portapapeles (asíncrona)

`Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)` + señal `owner-change`.
La lectura usa la **API asíncrona** (`request_targets`, `request_text`,
`request_image`) con un temporizador de 400 ms y hasta 3 reintentos.

Por qué: las funciones `wait_for_*` bloquean el bucle principal del servicio.
En pruebas reales, si el dueño del portapapeles había muerto o no respondía,
`wait_for_targets()` dejaba `portapd` colgado: no atendía D-Bus ni procesaba
SIGTERM. Con la API asíncrona el servicio nunca se bloquea; si el dueño no
contesta, la copia se descarta y se anota en el log.

Orden de comprobaciones al capturar:

1. `enabled` (ajuste general) y modo privado.
2. `TARGETS`: si incluye `x-kde-passwordManagerHint` y `exclude-secret-hint`
   está activo → se descarta sin leer el contenido.
3. Ventana activa (`_NET_ACTIVE_WINDOW`): si su clase o título coincide con
   `exclude-windows` → se descarta.
4. Texto (`request_text`) con límite `max-text-bytes` y `exclude-patterns`; si
   no hay objetivos de texto, imagen (`request_image`) con límite
   `max-image-bytes`, recodificada a PNG y con miniatura de `thumbnail-px`.
5. **Eco propio**: al recopiar desde el historial el servicio marca el hash de
   lo que acaba de poner; si la captura siguiente coincide exactamente, se
   ignora (y se marca el contenido como «nuestro», ver abajo).

## Copia fiable y pegado automático

### El bug del «contenido antiguo» y su causa

La versión 0.x llamaba a `clipboard.store()` tras cada `CopyItem`. Eso entrega
una instantánea al `CLIPBOARD_MANAGER` (`csd-clipboard`). Cuando después otra
aplicación copiaba algo y se cerraba, el gestor restauraba esa instantánea
antigua: al pegar aparecía contenido viejo. Se reprodujo con:
`set_text(A) + store()` → otra app `set_text(B)` y muere → leer el portapapeles
devuelve `A`.

Corrección en dos capas:

1. **No se llama a `store()`**: el servicio es residente y sirve la selección
   él mismo; `store()` solo está pensado para aplicaciones que van a cerrarse.
2. **Verificación activa** antes de pegar:
   - `CopyItem` escribe el contenido y comprueba que sigue siendo el dueño de
     `CLIPBOARD` (`XGetSelectionOwner`, sin bloqueo) y que lo servido coincide,
     con reintentos acotados;
   - el panel llama a `VerifyItem(uuid)` antes de ocultar el panel y otra vez
     justo antes de inyectar `Ctrl+V`. `VerifyItem` responde **sin bloquearse**
     (hash del último contenido propio + dueño actual de la selección X11). Si
     no coincide no se pega nada y se avisa de que se pulse `Ctrl+V`.

### Foco e inyección

`core` X11 con ctypes (mismo mecanismo interno que `xdotool`, sin instalar
nada):

| Paso | Llamada X11 |
|---|---|
| Recordar ventana activa | `XGetWindowProperty(_NET_ACTIVE_WINDOW)` sobre la raíz + `WM_CLASS`, `_NET_WM_NAME`/`WM_NAME`, `_NET_WM_PID` (antes de mapear el panel) |
| Restaurar foco | `ClientMessage` EWMH `_NET_ACTIVE_WINDOW` a la raíz (source=1); si el WM no lo acepta, `XRaiseWindow` + `XSetInputFocus` |
| Inyectar pegado | `XTestFakeKeyEvent` (Control_L, Shift_L si toca, `v`) con `XFlush`/`XSync` |

`paste_rules.plan_paste()` decide (función pura, probada sin X11) y devuelve
`enabled`, `modifier` y `reason`: `desactivado`, `sin-XTEST`,
`sin-ventana-destino`, `ventana-propia`, `ventana-excluida` u `ok`.
`resolve_modifier()` elige `Ctrl+V` o `Ctrl+Shift+V` (en modo `auto`, terminales
conocidos usan `Ctrl+Shift+V`).

### Conflictos con otros gestores de portapapeles

`conflicts.py` detecta (solo lectura; nunca mata procesos) gestores conocidos
por nombre de proceso (`/proc`) y por lanzadores de autostart (`~/.config/autostart`
y `/etc/xdg/autostart`): CopyQ, GPaste, clipman, Parcellite, ClipIt, Diodon,
Clipman (Xfce), Clipcat, greenclip, Klipper, ClipQ.

- Al arrancar, el servicio lo escribe en el log.
- `GetStatus().conflicts` lo expone; Ajustes → Privacidad lo muestra.
- Portap no depende de que no haya otros gestores: gracias a la verificación,
  si otro gestor roba la selección momento antes de pegar, Portap no pega
  contenido ajeno y avisa.

## Deshacer, origen y búsqueda con operadores

- **Deshacer**: al borrar una entrada (o vaciar el historial) el servicio guarda
  una instantánea en memoria (fila + PNG/miniatura si es imagen) en una pila de
  hasta 10 operaciones y 128 elementos cada una. `UndoDelete` restaura la última;
  el panel muestra una barra «Deshacer» (9 s) y admite `Ctrl+Z`; el CLI tiene
  `portapctl undo`.
- **Aplicación de origen**: al capturar se lee `WM_CLASS` de la ventana activa y
  se guarda la parte de clase en minúsculas (`source`) en la fila. Se muestra en
  los metadatos y es filtrable.
- **Operadores de búsqueda** (`storage.parse_query`): `is:image`, `is:text`,
  `is:pinned`, `is:link`, `in:<app>`, `tag:<etiqueta>` / `etiqueta:`,
  `after:`/`desde:`, `before:`/`hasta:`, `is:today`, `is:week`; el resto es
  texto libre sobre contenido, MIME y origen.
- **Etiquetas**: columna `tags` (lista separada por comas, normalizada a
  minúsculas, máx. 12 de 40 caracteres). `SetTags` las cambia, `GetItem`
  devuelve la entrada completa (para «Abrir enlace» y otras acciones), y se
  incluyen en `to_public`, exportación/importación y deshacer. El filtro SQL usa
  `(',' || tags || ',') LIKE '%,etiqueta,%'` para que sea coincidencia exacta.
- **Estadísticas**: `Stats` devuelve totales por tipo, tamaño de la BD, fechas
  extremas y los orígenes más frecuentes (`portapctl stats`).

## Privacidad activa, sincronización y rendimiento

- **Modo privado con autocierre**: `private-auto-off-minutes` se revisa en el
  tick de 30 s (`_private_auto_off_check`). `clear-on-private` vacía lo no
  fijado justo al activarlo (los fijados se conservan si
  `pinned-survive-clear`).
- **Sincronización de fijados**: con `pinned-sync-dir`, el servicio escribe
  `portap-pinned.json` (escritura atómica) tras cada cambio de fijados y lo
  vigila con `Gio.FileMonitor`; si el archivo cambia desde fuera (otra máquina
  con la carpeta sincronizada) se importa con `import_data(replace=False)`. Se
  guarda el hash de lo último escrito para ignorar el eco de nuestras propias
  escrituras.
- **Rendimiento**: SQLite en `journal_mode=WAL` con `synchronous=NORMAL`; el
  panel agrupa los avisos `Changed` con un debounce de 60 ms y cachea los
  `GdkPixbuf` de las miniaturas por ruta (con tope de 300 entradas).
- **Búsqueda por fecha**: `parse_query` admite `after:`/`desde:`,
  `before:`/`hasta:`/`antes:` (fecha `YYYY-MM-DD` o relativa `7d`/`24h`) e
  `is:today`/`is:week`, resueltos a `updated_at >= ? / <= ?`.
- **Menú contextual** en las filas (clic derecho): fijar/desfijar, etiquetas
  (con sugerencias de las ya usadas), abrir enlace, copiar sin pegar, copiar y
  pegar, eliminar (con la confirmación habitual).
- **Búsqueda en el panel**: `highlight_markup()` resalta las palabras libres en
  la vista previa (con escape de markup) y `query_chips()` describe los
  operadores activos como chips que se quitan con un clic. Si la búsqueda no
  devuelve nada se muestra un mensaje específico.
- **Mantenimiento**: `Storage.cleanup_orphans()` (elimina PNG/miniaturas sin
  fila en la base de datos; se ejecuta al arrancar) y `Storage.vacuum()`;
  método D-Bus `Optimize` → `portapctl optimize`.
- **Terminales configurables**: `resolve_modifier()` acepta la lista
  `paste-terminal-apps` (por defecto `TERMINAL_CLASSES`).
- **Exportar selección**: el visor de Ajustes recorta un `Export` completo a los
  uuid marcados (`_export_selection_to`) y lo guarda con el mismo formato; el
  CLI tiene `export --query`.
- **Refresco del visor**: los avisos `Changed` se agrupan con 250 ms de debounce
  antes de reconstruir la lista.
- **Copia de ajustes**: `Config.export_settings()` / `import_settings()`
  (validación de tipos con `_coerce`); acciones en Ajustes → Avanzado.
- **Formato**: `portap.format.human_size()` es la única implementación de
  tamaños legibles (la usan panel, Ajustes y CLI).
- **`portapctl doctor`**: `doctor.run_checks()` devuelve el estado de sesión,
  X11/XTEST, esquema, servicio, conflictos, atajo, autostart, bandeja y versión
  con nivel `ok`/`warn`/`fail`; sirve también como `--json`.

## Perfiles de privacidad

`lib/portap/profiles.py` guarda perfiles en la clave `privacy-profiles` (JSON)
y el activo en `active-profile`. Un perfil tiene `name`, `exclude-windows`,
`exclude-patterns` y `private-mode`.

- `Config.exclude_windows()` / `exclude_patterns()` suman las listas del perfil
  activo a las globales (sin duplicados), así que el monitor las aplica sin
  cambios.
- Al cambiar `active-profile`, el servicio llama a `_apply_active_profile()`:
  activa el modo privado si el perfil lo pide y recuerda si lo activó él
  (`_profile_private_applied`) para apagarlo al quitar el perfil; nunca apaga el
  modo privado activado a mano. Al editar los perfiles (`privacy-profiles`) se
  reaplica solo si el perfil activo cambió su modo privado.
- `GetStatus()` incluye `active_profile`; el pie del panel lo muestra
  (`perfil: Trabajo`).

## Arrastrar filas (DnD)

Cada fila envuelve su contenido en un `Gtk.EventBox` (necesita ventana propia
para ser origen de arrastre en GTK3) con `drag_source_set` y
`drag-data-get` (firma de GTK con el argumento `time`: widget, contexto,
`selection_data`, info, time, datos): texto → `text/plain` + `UTF8_STRING`,
enlaces además `text/uri-list`, imágenes → `image/png` (vía
`GetItem().image_path`). Si el arrastre termina con éxito el panel se oculta.
Prueba real de extremo a extremo en `tests/test_drag_drop.py` con XTEST y una
ventana destino (texto, imagen y `text/uri-list`).

## Bandeja del sistema y arranque

- `tray.py` crea un icono de bandeja con `Gtk.StatusIcon` (la bandeja clásica de
  X11 que usa Cinnamon), con menú: Abrir el historial, Modo privado (marcable),
  Ajustes; clic izquierdo abre el panel. No incluye acciones destructivas. Se
  activa o desactiva con `show-tray-icon` en caliente (`set_visible(True/False)`):
  el icono desaparece de verdad al desactivarlo. El **icono cambia**
  (`portap` / `portap-private` con candado) y el tooltip también cuando el modo
  privado está activo. Si `Gtk.StatusIcon` no existiera, se usa
  `AyatanaAppIndicator3` como respaldo (su indicador no se puede ocultar en
  caliente: queda en la bandeja hasta reiniciar el panel).
- `portap` (sin argumentos) arranca `portapd` si no está en el bus de sesión,
  espera a que responda y abre el panel, de modo que el primer `Super+V` tras el
  login siempre funciona.

## Modelo de datos

```sql
CREATE TABLE items (
    uuid TEXT PRIMARY KEY, kind TEXT, content TEXT, hash TEXT UNIQUE,
    bytes INTEGER, width INTEGER, height INTEGER, mime TEXT,
    created_at REAL, updated_at REAL, pinned INTEGER, uses INTEGER
);
```

- Deduplicación por `hash`; modos `move-top`, `discard` y `allow`.
- Poda por antigüedad, número y tamaño total (BD + imágenes + miniaturas); los
  fijados no se tocan si `pinned-survive-clear` está activo.
- Búsqueda `LIKE` con escapado de `%`, `_` y `\`.

## D-Bus

### `org.portap.Daemon` — `/org/portap/Daemon`

`List`, `CopyItem`, `VerifyItem`, `SetPinned`, `SetTags`, `GetItem`,
`UpdateText`, `Delete`, `ClearAll`, `UndoDelete`, `SetPrivate`, `TogglePrivate`,
`Export`, `Import`, `Stats`, `GetStatus`, `Ping` y la señal `Changed`.
`UpdateText` sustituye el contenido de una entrada de texto (contenido, hash,
tamaño y fecha de uso) conservando uuid, fijado, etiquetas, usos y origen;
responde `{ok, reason}` (`ok`, `vacio`, `duplicado`, `demasiado-grande`,
`no-existe`, `no-texto`).

### `org.portap.Panel` — `/org/portap/Panel`
`Toggle`, `Show`, `Hide`, `Present`, `IsVisible`.

### `org.portap.Settings` — `/org/portap/Settings`
`Present` (instancia única).

## Atajos de Cinnamon

- `org.cinnamon.desktop.keybindings` → `custom-list` con entradas `customN`.
- `org.cinnamon.desktop.keybindings.custom-keybinding` (relocalizable) en
  `/org/cinnamon/desktop/keybindings/custom-keybindings/<entrada>/`.
- `keybindings.js` solo recarga si cambia `custom-list`: se escribe la lista con
  `__dummy__` y luego sin él, con `Gio.Settings.sync()` (dconf escribe de forma
  diferida).
- GSettings es la fuente de verdad (`shortcut`, `shortcut-private`); el servicio
  reconcilia al arrancar y cuando cambian. Nunca se pisa un atajo ajeno: se elige
  un `customN` libre y solo se modifica la entrada cuyo comando es de Portap.

## Panel y apariencia

- Ventana GTK3 sin bordes, RGBA; el fondo se pinta en la caja `.portap-surface`
  (con `app_paintable` GTK no pinta el fondo de la ventana).
- El CSS completo se regenera al cambiar cualquier ajuste de Apariencia
  (`appearance.build_panel_css`) y se recarga en el `CssProvider`.
- Se arrastra desde la cabecera (`begin_move_drag`) y guarda `panel-x/panel-y`
  (activando `remember-position`); la posición se limita al monitor elegido
  (`clamp_position`).
- Secciones «Fijados» y «Reciente»; el pie con los atajos vive dentro de la
  tarjeta (separador propio).
- **Menú contextual (clic derecho)**: no oculta el panel. Mientras el menú está
  abierto se ignora el `focus-out` (`_menu_open`); al cerrarse, si el puntero
  quedó fuera del panel se oculta, y si se eligió una acción con diálogo
  («Editar texto…», «Etiquetas…», confirmar borrado) el panel se mantiene con
  `_modal_open`. El menú se destruye en diferido para no perder la señal
  `activate` del elemento pulsado.
- **Editor de texto**: «Editar texto…» o `F2` abre un diálogo modal con un
  `Gtk.TextView` y el texto íntegro (`GetItem`); guarda con el botón o
  `Ctrl+Intro`, cancela con `Esc`; al guardar llama a `UpdateText` y refresca
  la lista conservando la selección.

## Migración desde la versión 0.x

Ver [docs/settings.md](settings.md#migración-desde-la-versión-0x-clipmint). Se
ejecuta una vez y cubre datos, JSON, GSettings (con claves renombradas),
autostart y atajos.

## Limitaciones (reales)

- Solo X11: en Wayland no hay XTEST ni `_NET_ACTIVE_WINDOW` global.
- Aplicaciones que ignoran el foco pueden recibir el `Ctrl+V` en otro sitio.
- El cifrado del almacenamiento no está disponible.
- `x-kde-passwordManagerHint` depende de cada aplicación.
