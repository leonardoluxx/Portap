# Ajustes de Portap

Español | [English](en/settings.md)

Todos los ajustes viven en **GSettings**, esquema `org.portap.clipboard`.
El servicio, el panel y la ventana de Ajustes escuchan la señal `changed`, así
que **cualquier cambio se aplica en caliente** desde la ventana
(`portap-settings`), desde el panel o con `gsettings`.

```bash
gsettings get org.portap.clipboard max-items
gsettings set org.portap.clipboard max-items 500
gsettings reset-recursively org.portap.clipboard     # valores por defecto
```

La ventana de Ajustes se abre con `portap-settings`, con el botón ⚙ del panel o
desde el lanzador del menú. Es una ventana propia (no un módulo de
`cinnamon-settings`) para no escribir nada en `/usr/share/cinnamon`.

## General

| Ajuste | Clave | Tipo | Por defecto | Notas |
|---|---|---|---|---|
| Activar el historial | `enabled` | b | `true` | Si es `false` no se registra nada. |
| Iniciar con la sesión | `autostart` | b | `true` | Escribe/oculta el autostart del usuario; si existe el del sistema (`/etc/xdg/autostart`) lo respeta. |
| Atajo para abrir el panel | `shortcut` | s | `<Super>v` | Se reconcilia con `org.cinnamon.desktop.keybindings`. |
| Atajo para el modo privado | `shortcut-private` | s | `''` | Ejecuta `portapctl toggle-private`. |
| Idioma | `language` | s | `auto` | `auto`, `es`, `en`. El panel lo aplica en caliente; la ventana de Ajustes lo muestra al reabrirla. |
| Mostrar el icono en la bandeja del sistema | `show-tray-icon` | b | `true` | Icono con menú rápido (abrir, modo privado, ajustes); clic izquierdo abre el panel. Se muestra y se oculta en caliente. Si la bandeja no está disponible, se ignora sin error. |

## Historial

| Ajuste | Clave | Tipo | Por defecto | Rango | Notas |
|---|---|---|---|---|---|
| Número máximo de elementos | `max-items` | u | `200` | 0–10000 | 0 = sin límite. Los fijados no cuentan. |
| Tamaño máximo de texto | `max-text-bytes` | u | `1048576` | 1 KiB–64 MiB (UI) | Los textos mayores se descartan. |
| Tamaño máximo de imagen | `max-image-bytes` | u | `8388608` | 1–128 MiB (UI) | Sobre el PNG recodificado. |
| Tamaño de la miniatura | `thumbnail-px` | u | `320` | 64–1024 | Lado mayor. |
| Tamaño máximo del historial | `max-db-mb` | u | `200` | 0–8192 | BD + imágenes; se borra lo no fijado más antiguo. |
| Elementos duplicados | `duplicate-mode` | s | `move-top` | `move-top`, `discard`, `allow` | — |
| Orden de la lista | `sort-order` | s | `recent` | `recent`, `usage` | `usage` = veces usado. |
| Antigüedad máxima | `max-age-days` | u | `30` | 0–3650 | Purga automática. |
| Confirmar antes de borrar | `confirm-delete` | b | `true` | — | Pide confirmación (con opción «No volver a preguntar») al eliminar un elemento o vaciar el historial. |
| Contenido del historial | visor (Ajustes → Historial) | — | — | — | Lista los elementos actuales con vista previa, metadatos, casilla de selección y botón de borrado. Resumen con total, fijados y etiquetas. Acciones en bloque: seleccionar todo, fijar, etiquetar, exportar selección y eliminar (con confirmación). Se refresca al cambiar el historial (con debounce). |

### Búsqueda con operadores

En la caja de búsqueda (y en `portapctl list`) se pueden mezclar palabras con
operadores:

| Operador | Ejemplo | Efecto |
|---|---|---|
| `is:image` | `is:image captura` | solo imágenes |
| `is:text` | `is:text contraseña` | solo texto |
| `is:pinned` | `is:pinned` | solo fijados |
| `in:<app>` | `in:firefox` | copiado desde una aplicación cuyo nombre de clase contiene ese texto |
| `after:` / `desde:` | `after:7d`, `after:2026-12-01` | entradas posteriores (fecha `YYYY-MM-DD` o `Nd`/`Nh` relativos) |
| `before:` / `hasta:` / `antes:` | `before:24h` | entradas anteriores |
| `is:today` / `is:week` | — | de hoy / de los últimos 7 días (`Ctrl+5` y `Ctrl+6` en el panel) |
| `tag:<etiqueta>` / `etiqueta:<etiqueta>` | `tag:trabajo` | entradas con esa etiqueta (coincidencia exacta) |
| `is:link` | `is:link` | textos que son una URL http(s) |

El texto libre busca en el contenido, el tipo MIME, el origen y las etiquetas.
En el panel, las palabras libres se resaltan en negrita y cada operador
reconocido aparece como un chip bajo la caja de búsqueda; al pulsar el chip se
quita ese filtro. La **aplicación de origen** de cada fila es un botón: al
pulsarla se filtra por ella (`in:app`). Atajos rápidos: `Ctrl+1` texto,
`Ctrl+2` imágenes, `Ctrl+3` fijados, `Ctrl+4` enlaces, `Ctrl+5` hoy y `Ctrl+6`
última semana.
Cada entrada muestra su aplicación de origen en los metadatos (p. ej.
`texto · 1.2 KiB · 3 líneas · firefox`).

## Fijados

| Ajuste | Clave | Tipo | Por defecto | Notas |
|---|---|---|---|---|
| Conservar los fijados al vaciar el historial | `pinned-survive-clear` | b | `true` | Con `true`, los fijados no los toca «vaciar» ni la purga. |
| Número máximo de fijados | `pinned-max` | u | `0` | 0 = ilimitado. |
| Carpeta de sincronización de fijados | `pinned-sync-dir` | s | `''` | Si se elige una carpeta, escribe `portap-pinned.json` con los fijados y lo vigila: si otra máquina lo cambia, importa los nuevos sin duplicar. Los desfijados no se propagan. |
| Exportar / Importar fijados | acciones | — | — | JSON con texto e imágenes; importar no duplica. |

## Privacidad y seguridad

| Ajuste | Clave | Tipo | Por defecto | Notas |
|---|---|---|---|---|
| Modo privado | estado en memoria | — | `false` | Por D-Bus (`SetPrivate`/`TogglePrivate`). No se persiste. |
| Perfiles de privacidad | `privacy-profiles`, `active-profile` | s (JSON) / s | `''` | Perfiles con nombre: ventanas excluidas, patrones excluidos y modo privado propios. El perfil activo **suma** sus exclusiones a las globales y activa el modo privado si el perfil lo pide (al quitarlo se apaga solo si lo había activado el perfil; nunca apaga el modo privado activado a mano). Se gestionan en Ajustes → Privacidad o con `portapctl profiles` / `profile-*`. |
| Desactivar el modo privado automáticamente | `private-auto-off-minutes` | u | `0` | 0–600 min. Al llegar, el modo privado se apaga solo. |
| Vaciar lo no fijado al activar el modo privado | `clear-on-private` | b | `false` | Borra el historial reciente al activarlo; los fijados se conservan. |
| Modo privado al bloquear la pantalla | `private-on-lock` | b | `false` | Señal `ActiveChanged` de `org.cinnamon.ScreenSaver`. |
| Desactivar al desbloquear | `private-off-on-unlock` | b | `false` | Solo si lo activó el bloqueo. |
| Descartar secretos anunciados | `exclude-secret-hint` | b | `true` | Respeta `x-kde-passwordManagerHint`. Capa imperfecta. |
| Patrones de texto excluidos | `exclude-patterns` | as | `['-----BEGIN [A-Z ]*PRIVATE KEY-----']` | Regex de Python. |
| Ventanas excluidas | `exclude-windows` | as | `[]` | Parte del `WM_CLASS` o del título de la ventana activa. |
| Vaciar tras inactividad | `auto-clear-minutes` | u | `0` | 0 = nunca; vacía lo no fijado. |
| Vaciar el historial | acción | — | — | Confirmación con casilla para incluir fijados (y en el panel, diálogo con `confirm-delete`). |
| Cifrado del almacenamiento | — | — | **no disponible** | Requeriría GnuPG o libsecret; permisos `0700`/`0600` como mitigación. |
| Otros gestores de portapapeles | informativo | — | — | Muestra gestores detectados (procesos y autostart). No mata nada. |

## Apariencia

Los valores vacíos (`''`) significan «usar el color del tema» (Mint-Y).

| Ajuste | Clave | Tipo | Por defecto | Rango / valores | Notas |
|---|---|---|---|---|---|
| Tema | `theme` | s | `system` | `system`, `light`, `dark` | Fuerza claro/oscuro en el panel. |
| Anchura del panel | `panel-width` | u | `660` | 360–1400 px | — |
| Altura del panel | `panel-height` | u | `540` | 220–1100 px | — |
| Posición en pantalla | `panel-position` | s | `center` | `center`, `cursor`, `top-left`, `top-right`, `bottom-center` | Se ignora si está activado «recordar posición». |
| Monitor | `panel-monitor` | s | `auto` | `auto`, `primary`, `0`, `1`, `2` | `auto` = monitor del cursor. |
| Recordar la última posición | `remember-position` | b | `false` | — | Se activa solo al arrastrar el panel. |
| Posición X / Y | `panel-x`, `panel-y` | i | `0` | — | Internas; se guardan al arrastrar. |
| Color de acento | `accent-color` | s | `''` | `''` o `#rrggbb` | Paleta Mint/teal/azul/… o color personalizado. |
| Color de fondo | `bg-color` | s | `''` | `''` o `#rrggbb` | — |
| Opacidad del fondo | `bg-opacity` | u | `100` | 0–100 % | — |
| Color del texto | `fg-color` | s | `''` | `''` o `#rrggbb` | — |
| Color del borde | `border-color` | s | `''` | `''` o `#rrggbb` | — |
| Grosor del borde | `border-width` | u | `1` | 0–4 px | 0 = sin borde. |
| Radio de las esquinas | `corner-radius` | u | `12` | 0–28 px | — |
| Intensidad de la sombra | `shadow-intensity` | u | `60` | 0–100 % | 0 = sin sombra. |
| Tamaño de letra | `font-scale` | u | `100` | 80–140 % | Panel y ventana de Ajustes. |
| Densidad de las filas | `row-density` | s | `normal` | `compact`, `normal`, `comfortable` | — |
| Líneas de vista previa | `preview-lines` | u | `2` | 1–5 | — |
| Animación | `animation-type` | s | `fade` | `none`, `fade`, `scale` | — |
| Duración de la animación | `animation-duration` | u | `105` | 0–400 ms | — |
| Mostrar la cabecera | `show-header` | b | `true` | — | Búsqueda y botones. |
| Mostrar el pie con los atajos | `show-footer` | b | `true` | — | Barra inferior. |
| Mostrar botones de fijar y borrar | `show-row-buttons` | b | `true` | — | — |
| Mostrar miniaturas de imagen | `show-thumbnails` | b | `true` | — | — |
| Mostrar los metadatos | `show-metadata` | b | `true` | — | Tipo, tamaño, líneas y fecha. |
| Mostrar la aplicación de origen | `show-source` | b | `true` | — | Nombre de la app desde la que se copió. |

### Arrastrar y soltar

Cualquier fila se puede **arrastrar** a otra aplicación: se ofrece `text/plain`
y `UTF8_STRING` para textos, `text/uri-list` además si es un enlace, e
`image/png` para imágenes. Al soltar con éxito el panel se oculta. Funciona en
X11 con destinos que acepten esos formatos (editores GTK, navegadores,
terminales…).

## Comportamiento

| Ajuste | Clave | Tipo | Por defecto | Valores | Notas |
|---|---|---|---|---|---|
| Pegar automáticamente al seleccionar | `paste-auto` | b | `true` | — | Copia → verifica → restaura foco → XTEST. |
| Combinación de pegado | `paste-mode` | s | `auto` | `auto`, `ctrl-v`, `ctrl-shift-v` | `auto`: Ctrl+Shift+V en las aplicaciones de la lista siguiente. |
| Aplicaciones de terminal | `paste-terminal-apps` | as | lista de terminales conocidos | — | Clases de ventana (`WM_CLASS`) donde el modo automático usa Ctrl+Shift+V. Editable. |
| Retardo del pegado automático | `paste-delay-ms` | u | `110` | 0–500 ms | Espera entre activar la ventana e inyectar la combinación. |
| Cerrar el panel al seleccionar | `close-on-select` | b | `true` | — | — |
| Cerrar el panel al perder el foco | `close-on-focus-out` | b | `true` | — | — |
| Recordar la última búsqueda | `remember-search` | b | `false` | — | En memoria del panel. |
| Foco al abrir el panel | `focus-on-open` | s | `search` | `search`, `first-row`, `list` | — |

## Avanzado

| Elemento | Origen | Notas |
|---|---|---|
| Base de datos | `GetStatus().db_path` | Solo lectura: `~/.local/share/portap/clipboard.db`. |
| Tamaño actual | `GetStatus().db_size_bytes` | BD + imágenes + miniaturas. |
| Exportar / Importar historial | D-Bus `Export`/`Import` | Importar añade y actualiza; no borra. |
| Registro de diagnóstico | `diagnostics-log` (b, `false`) | Escribe `~/.cache/portap/daemon.log`. |
| Archivo de registro | `GetStatus().log_path` | — |
| Atajos del panel | informativo | Resumen de los atajos (↑↓, Enter, Ctrl+C, Del, Ctrl+Z, Ctrl+P, Ctrl+1..6, Esc, clic derecho, arrastrar…). |
| Exportar ajustes | acción | Guarda todos los ajustes en un JSON (`portap-settings`). |
| Importar ajustes | acción | Aplica un JSON exportado tras confirmar; valida tipos y omite claves desconocidas. |
| Abrir la carpeta de datos | acción | Abre `~/.local/share/portap` en el gestor de archivos. |
| Restablecer los ajustes | acción | `Config.reset_all()`. |

## Buscador de ajustes

La barra lateral de la ventana de Ajustes tiene una caja **«Buscar ajustes…»**:
filtra las filas de todas las páginas por su texto (título, ayuda, opciones) y
salta automáticamente a la primera categoría con coincidencias. Al vaciarla se
vuelven a mostrar todas.

## Acerca de

Nombre **Portap**, versión **1.0.0**, licencia MIT, una descripción breve, el
autor («Desarrollado por leonardoluxx») y un enlace al repositorio de GitHub
(`https://github.com/leonardoluxx/Portap`). Sin rutas locales ni avisos
defensivos.

## Migración desde la versión 0.x (`clipmint`)

Al arrancar por primera vez, `portapd` (o `portapctl setup`) ejecuta la
migración una sola vez (marca en `~/.config/portap/.migrated-from-v0`):

1. Mueve `~/.local/share/clipboard-native-mint` → `~/.local/share/portap`.
2. Copia `~/.config/clipboard-native-mint/config.json` →
   `~/.config/portap/config.json` si no existe.
3. Copia las claves de `org.clipmint.clipboard` a `org.portap.clipboard`
   (leyendo el esquema antiguo si sigue instalado o `dconf dump` si no),
   traduciendo:
   - `opacity` → `bg-opacity`
   - `animation` (booleano) → `animation-type` (`fade` / `none`)
   - `shadow` (booleano) → `shadow-intensity` (`60` / `0`)
4. Borra el autostart antiguo del usuario y los atajos `clipmint-*` de Cinnamon
   (los nuevos se crean a partir de los ajustes migrados).

Los valores ya fijados en el esquema nuevo nunca se sobrescriben.

## Limitaciones

- Todo es **X11**: captura, ventana activa, foco y XTEST. En Wayland el pegado
  automático se desactiva solo (`xtest_available = false`).
- `x-kde-passwordManagerHint` solo lo anuncian algunas aplicaciones.
- **Cifrado**: no implementado (ver arriba).
- `remember-search` vive en memoria del proceso del panel.
- `font-scale` afecta al panel y a la ventana de Ajustes, no al resto de GTK.
