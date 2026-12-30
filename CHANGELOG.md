# Changelog

## 1.0.0 — 2026-12-30

Primera versión pública de **Portap**, historial de portapapeles nativo para
Linux Mint Cinnamon (X11).

### Seguridad y privacidad
- **Cifrado autenticado en reposo (`AES-256-GCM`)**: la base de datos SQLite
  corre en memoria dentro de `portapd` (`PRAGMA secure_delete = ON`) y se
  persiste cifrada íntegramente en `clipboard.db.enc` (sin cabecera SQLite
  legible ni ficheros `-wal`/`-shm` en texto plano).
- **Imágenes y miniaturas cifradas**: `images/*.enc` y `thumbnails/*.enc` con
  AAD ligada al UUID; el panel obtiene los bytes descifrados en memoria por
  D-Bus (`GetThumb` / `GetImage`).
- **Jerarquía de claves y hashes**: clave maestra de 256 bits almacenada en
  `libsecret` (llavero del sistema, con respaldo local `0600`), subclaves
  derivadas con **HKDF-SHA256** y hashes de deduplicación con **HMAC-SHA256**.
- **Exportaciones cifradas opcionales**: protección con contraseña mediante
  **Scrypt** (`N=2^15, r=8, p=1`) + **AES-256-GCM** desde Ajustes o CLI
  (`portapctl export --encrypt`), con detección automática al importar.
- **Rotación atómica de clave**: `portapctl rotate-key` y botón en Ajustes →
  Avanzado.
- **Migración automática segura** desde bases antiguas en texto plano (incluidas
  bases en modo WAL).
- **Endurecimiento general**: permisos `0700`/`0600`, escritura atómica con
  rechazo de enlaces simbólicos, validación estricta de UUID en D-Bus,
  validación de URLs (`http`/`https`), validación de cabecera PNG al importar y
  limpieza de la pila de deshacer al activar `clear-on-private`.
- **Modo privado y perfiles**: pausa total del registro, perfiles con ventanas
  y patrones excluidos propios, `x-kde-passwordManagerHint`, bloqueo de
  pantalla, auto-apagado y auto-borrado por inactividad.

### Interfaz, apariencia y usabilidad
- **Ventana de Ajustes rediseñada**: distribución compacta en tarjetas de 2
  columnas, listas en chips horizontales (`paste-terminal-apps`, ventanas y
  patrones excluidos), buscador en vivo y tabla visual de atajos con teclas
  estilizadas.
- **Vista previa en vivo y 5 estilos rápidos**: *Sistema*, *Tarjetas Mint*,
  *Cristal azul*, *Claro minimal* y *Compacto*.
- **Nuevas opciones**: espacio entre filas (`row-spacing`), radio de las filas
  (`row-radius`), números `1–9` con pegado rápido **`Alt+1`…`Alt+9`**, formato
  de fecha/hora (`timestamp-format`) y pegado con clic simple o doble clic
  (`single-click-paste`).
- **Panel flotante completo**: búsqueda incremental con operadores y chips,
  resaltado seguro en Pango, filtro por aplicación en un clic, etiquetas
  (`#etiqueta`), enlaces (`is:link`), edición de texto (`F2`), menú contextual,
  deshacer (`Ctrl+Z`), icono de bandeja (`Gtk.StatusIcon`) y errores claros al
  usuario.
- **Arrastrar y soltar pulido**: texto completo, imágenes PNG (con miniatura
  como icono de arrastre) y enlaces (`text/uri-list`), protegido frente a
  pérdida de foco durante el arrastre.
- **Acerca de**: tarjeta de compatibilidad (X11 / Wayland / limitaciones) con
  estado en vivo de la sesión y botón opcional **Buscar actualizaciones**
  (solo consulta GitHub Releases cuando el usuario lo pulsa).
- **Idiomas**: español e inglés completos.

### Fiabilidad y herramientas
- Captura asíncrona sin bloqueos y verificación activa antes de inyectar
  `Ctrl+V` / `Ctrl+Shift+V` (sin `clipboard.store()` para evitar contenido viejo).
- Detección de otros gestores de portapapeles (`portapctl conflicts`).
- Diagnóstico completo con `portapctl doctor` (incluye estado del cifrado).
- Empaquetado Debian (`.deb`) con esquema GSettings, autostart, lanzadores e
  instalación/desinstalación limpia.
