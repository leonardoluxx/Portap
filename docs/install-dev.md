# Instalación y pruebas en desarrollo

Español | [English](en/install-dev.md)

Todo ocurre dentro de `~/.local`, `~/.config`, `~/.cache`, el proyecto y el
`dconf` del usuario. No se toca nada del sistema. Para el paquete instalable,
ver [docs/packaging.md](packaging.md).

## Requisitos (ya presentes en Linux Mint Cinnamon)

Python 3 con PyGObject y GTK 3, `sqlite3` (módulo estándar),
`glib-compile-schemas` y `gsettings`, `libX11.so.6`, `libXtst.so.6` (XTEST) y
`dconf`. `install-dev.sh` lo comprueba y se detiene si falta algo (sin instalar
nada por su cuenta).

## Instalar en el home

```bash
./scripts/install-dev.sh
```

Efectos:

| Acción | Ruta |
|---|---|
| enlaces a ejecutables | `~/.local/bin/{portap,portapd,portapctl,portap-settings}` |
| esquema GSettings compilado | `~/.local/share/glib-2.0/schemas/org.portap.clipboard.gschema.xml` |
| icono | `~/.local/share/icons/hicolor/scalable/apps/portap.svg` |
| lanzadores | `~/.local/share/applications/{portap,portap-settings}.desktop` |
| autostart del servicio | `~/.config/autostart/portap-daemon.desktop` |
| atajos de Cinnamon | `Super+V` → `portap` |
| restos de la v0.x | se limpian (comandos `clipmint-*`, esquema antiguo, autostart, atajos) y se migran datos y ajustes |

Opciones: `--no-keybinding`, `--no-autostart`, `--start`.

## Arrancar el servicio

```bash
portapd --verbose &          # o: portap daemon --verbose
```

Resultado esperado:

```
[portapd] sin conflictos: ningún otro gestor de portapapeles detectado
[portapd] bus listo: org.portap.Daemon en /org/portap/Daemon
[portapd] demonio arrancado; datos en /home/<usuario>/.local/share/portap
```

Comprobaciones:

```bash
portapctl ping       # -> pong
portapctl status     # JSON: versión, count, db_path, xtest_available, conflicts…
portapctl conflicts  # otros gestores detectados
```

## Captura y panel

1. Copia texto con `Ctrl+C` y una imagen («Copiar al portapapeles»).
2. `portapctl list` debe mostrar las entradas, la más reciente arriba.
3. `portap` (o `Super+V`) abre el panel:
   - cabecera: búsqueda, candado, engranaje, papelera, cerrar;
   - secciones «Fijados» y «Reciente»; el pie con los atajos queda dentro de la
     tarjeta;
   - **arrastrar la cabecera** mueve el panel y recuerda la posición
     (`remember-position` pasa a `true`, `panel-x`/`panel-y` se guardan);
   - `↑`/`↓`, `Enter`, `Ctrl+P`, `Del`, `Esc`, clic fuera.

## Pegado automático

1. Abre una aplicación con un campo de texto.
2. `Super+V` y elige una entrada con clic o `Enter`.
3. El panel se oculta, la ventana recupera el foco y el texto se pega solo.

Prueba automática de extremo a extremo (mueve el foco y abre una ventana):

```bash
python3 tests/manual_e2e_paste.py     # -> OK: pegado automático verificado
```

En terminales con `paste-mode = auto` se envía `Ctrl+Shift+V`.

## Ajustes

```bash
portap-settings          # o el engranaje del panel
portap-settings --category appearance
```

Comprobaciones de que los cambios son en vivo:

```bash
gsettings set org.portap.clipboard accent-color '#5294e2'
gsettings set org.portap.clipboard corner-radius 20
gsettings set org.portap.clipboard max-items 5        # el servicio poda al instante
portapctl status | grep '"count"'
```

## Regresión del pegado fiable

Escenario del bug antiguo (otra app copia y se cierra; luego se elige una
entrada del historial):

```bash
printf 'otro-contenido' | xclip -selection clipboard -i &
sleep 0.5; pkill -x xclip       # el dueño muere
portapctl copy <UUID>           # elige una entrada
xclip -o -selection clipboard   # debe devolver el contenido elegido, no el viejo
```

## Pruebas automáticas

```bash
python3 -m unittest discover -s tests -v
```

Cubren: persistencia, fijados, reglas del pegado, XTEST real, fiabilidad del
portapapeles, migración, apariencia, geometría, cobertura de ajustes, i18n y
empaquetado. Las que usan el portapapeles requieren `$DISPLAY` y que no haya
otro `portapd` en marcha.

## Desinstalar

```bash
./scripts/uninstall-dev.sh            # conserva el historial
./scripts/uninstall-dev.sh --purge    # borra también los datos
```
