# Portap

Español | [English](README.en.md)

Historial de portapapeles nativo para **Linux Mint Cinnamon** (X11), al estilo de
Windows + V: pulsas `Super+V`, aparece un panel flotante con lo que has copiado
(texto e imágenes), buscas, fijas, borras, eliges… y el contenido se pega
directamente en la ventana en la que estabas trabajando. Todo local, sin nube,
sin Electron y sin dependencias que no vengan ya con el escritorio.

Versión actual: **1.0.0**. Licencia MIT.

## Funciones

- **Atajo global** `Super+V` (configurable) para abrir y cerrar el panel.
- **Historial de texto e imágenes** con búsqueda incremental, vista previa y
  miniaturas; límites de tamaño y de número de elementos configurables.
- **Pegado automático**: al elegir un elemento, Portap copia, **verifica que el
  portapapeles contiene exactamente ese elemento**, restaura el foco de la
  ventana anterior e inyecta `Ctrl+V` (o `Ctrl+Shift+V` en terminales), con
  retardo configurable. `Ctrl+C` copia sin pegar.
- **Arrastrar y soltar**: arrastra una fila del panel a otra aplicación (texto,
  URL e imágenes PNG).
- **Editar texto**: con clic derecho → «Editar texto…» o `F2` se abre un editor
  en la ventana para retocar el texto de una entrada (conserva fijado, etiquetas,
  usos y origen; avisa si queda vacío o duplicado).
- **Deshacer**: tras borrar un elemento (o vaciar el historial) aparece una barra
  «Deshacer»; también con `Ctrl+Z` o `portapctl undo`.
- **Fijados** con sección propia; sobreviven a vaciar el historial y a la purga
  automática.
- **Etiquetas** (`#trabajo`) con diálogo en el menú contextual (con sugerencias)
  y búsqueda `tag:`; **enlaces** con `is:link` y «Abrir enlace».
- **Perfiles de privacidad**: perfiles con nombre con sus propias ventanas y
  patrones excluidos, que pueden activar el modo privado al seleccionarlos.
- **Modo privado** (pausa el registro) con atajo opcional, activación automática
  al bloquear la pantalla, apagado tras N minutos y «vaciar lo no fijado al
  activarlo».
- **Filtro de secretos**: descarta lo copiado si la aplicación anuncia
  `x-kde-passwordManagerHint`, y opcionalmente por expresiones regulares o por
  ventana activa.
- **Panel movible**: se arrastra desde la cabecera y recuerda la posición.
- **Apariencia configurable en vivo**: colores (acento, fondo, texto, borde),
  opacidad, esquinas, borde, sombra, tamaño de letra, densidad de filas,
  animaciones, monitor, tamaño y posición, elementos visibles.
- **Búsqueda con operadores** (`is:image`, `is:text`, `is:pinned`, `is:link`,
  `is:today`, `is:week`, `in:app`, `tag:tag`, `after:7d`, `before:2026-01-01`),
  coincidencias resaltadas, chips de filtros activos, **filtro por aplicación con
  un clic** y filtros rápidos `Ctrl+1`…`Ctrl+6`.
- **Icono en la bandeja del sistema** con menú rápido (abrir, modo privado,
  ajustes), desactivable; el icono cambia en modo privado.
- **Ventana de Ajustes** con 8 categorías, 69 ajustes, vista previa en vivo,
  estilos rápidos y buscador propio; Acerca de incluye compatibilidad y
  comprobación opcional de actualizaciones.
- **Copia de seguridad**: exportar/importar fijados, historial, una selección o
  todos los ajustes en JSON; sincronización de fijados por carpeta
  (`portap-pinned.json`).
- **Diagnóstico**: `portapctl doctor` y `portapctl stats`.
- **Sin datos fuera del equipo**: sin telemetría ni nube; la única conexión
  opcional ocurre al pulsar «Buscar actualizaciones» en Acerca de.

## Instalación

### Paquete Debian (recomendado)

```bash
sudo apt install ./portap_1.0.0_all.deb
```

El paquete instala los comandos `portap`, `portapd`, `portapctl` y
`portap-settings`, el esquema GSettings, el icono, los lanzadores, el autostart
de sesión y la documentación en `/usr/share/doc/portap`.

Detalles del paquete, instalación y desinstalación:
[docs/packaging.md](docs/packaging.md).

### Instalación de desarrollo (sin tocar el sistema)

```bash
./scripts/install-dev.sh          # escribe solo en ~/.local, ~/.config y dconf
```

## Uso

```bash
portap                 # abrir/ocultar el panel (es lo que hace Super+V)
portap settings        # ventana de Ajustes (o el botón ⚙ del panel)
portapctl status       # estado del servicio, rutas y conflictos detectados
portapctl doctor       # diagnóstico del entorno
```

| Tecla / botón | Acción |
|---------------|--------|
| escribir | búsqueda incremental |
| `↑` / `↓` | mover la selección |
| `Enter` o clic | copiar y pegar en la ventana anterior |
| `Ctrl+C` | copiar sin pegar (cierra el panel) |
| `Ctrl+Z` o botón «Deshacer» | deshacer el último borrado |
| `Ctrl+1`…`Ctrl+6` | filtrar texto / imágenes / fijados / enlaces / hoy / semana |
| `Inicio` / `Fin` / `Re Pág` / `Av Pág` | primero/último, saltar 5 filas |
| `Ctrl+P` o estrella | fijar / desfijar |
| `Del` | borrar la entrada seleccionada |
| `Esc` | limpia la búsqueda; si está vacía, cierra el panel |
| `F2` o clic derecho → «Editar texto…» | editar el texto de la entrada en la ventana |
| clic derecho | menú: editar texto, fijar, etiquetas, abrir enlace, copiar, eliminar |
| arrastrar una fila | soltarla en otra aplicación (texto, URL, PNG) |
| clic en la app de origen | filtra por esa aplicación (`in:app`) |
| candado / engranaje / papelera | modo privado, Ajustes, vaciar historial |
| arrastrar la cabecera | mover el panel (se recuerda la posición) |

Guía detallada: [docs/install-dev.md](docs/install-dev.md) ·
Todos los ajustes: [docs/settings.md](docs/settings.md).

## Herramientas de consola

```bash
portapctl status
portapctl list [consulta] [--json]
portapctl copy UUID
portapctl pin UUID | unpin UUID | delete UUID
portapctl tag UUID etiqueta[,etiqueta…] | tags
portapctl clear [--pinned]
portapctl undo
portapctl stats
portapctl optimize
portapctl doctor
portapctl private on|off | toggle-private
portapctl profiles | profile-use NOMBRE|ID|off
portapctl profile-add NOMBRE [--private] [--windows a,b] [--patterns p1,p2]
portapctl profile-edit NOMBRE [--name N] [--private on|off] [--windows a,b] [--patterns p1,p2]
portapctl profile-rm NOMBRE|ID
portapctl export FICHERO [--pinned] [--query CONSULTA]
portapctl import FICHERO [--replace]
portapctl conflicts
portapctl setup                 # atajos + autostart + migración
portapctl shortcuts | remove-shortcuts
portapctl purge-user-data --yes
```

## Arquitectura

```
Ctrl+C ──► portapd (servicio) ──► SQLite + imágenes/miniaturas
                 ▲  │
             D-Bus  │ org.portap.Daemon
                 │  ▼
Super+V ──► portap (atajo) ──► panel (GTK3, residente)
                                 │ verifica + restaura foco + XTEST
                                 ▼
                            ventana destino
```

- `portapd`: único dueño del portapapeles y de la base de datos. Captura con la
  API asíncrona de `Gtk.Clipboard` (nunca bloquea), aplica los ajustes en
  caliente, resuelve los perfiles de privacidad y expone el historial por D-Bus.
- `portap`: interfaz de usuario de línea de órdenes; sin argumentos alterna el
  panel. `portap-settings` abre Ajustes; `portapctl` es la herramienta de
  control.
- `lib/portap/`: paquete Python con el núcleo, el servicio, el panel, la ventana
  de Ajustes, los perfiles, la capa X11 (ctypes sobre libX11/libXtst) y las
  traducciones (es/en).

Detalles: [docs/architecture.md](docs/architecture.md) ·
[English version](docs/en/architecture.md).

## Pruebas

```bash
python3 -m unittest discover -s tests -v
```

216 pruebas cubren persistencia, fijados, reglas del pegado automático, XTEST
real, fiabilidad del portapapeles (sin contenido viejo), migración desde la
versión 0.x, perfiles de privacidad, apariencia, geometría del panel, cobertura
de ajustes y traducciones, arrastrar y soltar, documentación bilingüe y el
empaquetado Debian. Requieren sesión X11 (las que usan el portapapeles).

## Estructura del repositorio

```
portap/
├── bin/                  portap, portapd, portapctl, portap-settings
├── lib/portap/           paquete Python (servicio, panel, ajustes, X11, i18n)
├── data/                 esquema GSettings, .desktop, icono
├── debian/               control, rules, changelog, copyright, maint scripts
├── docs/                 arquitectura, ajustes, seguridad, instalación, empaquetado
│   └── en/               English documentation
├── scripts/              install-dev.sh, uninstall-dev.sh, build-deb.sh
├── tests/                216 pruebas + manual_e2e_paste.py
├── README.md · README.en.md · LICENSE · CHANGELOG.md · .gitignore
```

## Limitaciones conocidas

- **Solo X11**: la captura, la ventana activa y la inyección XTEST no existen
  igual en Wayland; allí el pegado automático se desactiva y queda el copiado.
- **Cifrado local AES-256-GCM**: la base de datos y las imágenes se cifran en
  reposo con claves derivadas con HKDF-SHA256 guardadas en `libsecret`
  (llavero del sistema); exportaciones opcionalmente cifradas con Scrypt +
  AES-256-GCM.
- **`x-kde-passwordManagerHint`** solo funciona con aplicaciones que lo
  anuncian; el modo privado es la protección completa.
- **El modo privado no se conserva entre sesiones** (por diseño).
- La interfaz está en español e inglés; la documentación también.

Ver [docs/security-privacy.md](docs/security-privacy.md).

## Licencia

MIT — ver [LICENSE](LICENSE).
