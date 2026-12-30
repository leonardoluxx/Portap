# Paquete Debian de Portap

Español | [English](en/packaging.md)

## Construcción

```bash
./scripts/build-deb.sh
# resultado: dist/portap_1.0.0_all.deb
```

El script no necesita `debhelper`: lee `debian/control`, `debian/install`
(manifiesto «origen destino»), monta el árbol en `build/portap_<versión>_all/`,
copia los scripts de mantenimiento (`debian/postinst`, `prerm`, `postrm`),
genera `md5sums` y empaqueta con `dpkg-deb --root-owner-group`.

`debian/rules` ofrece los mismos objetivos (`binary`, `clean`) para quien
espere la interfaz de Debian.

## Contenido del paquete

| Ruta | Qué es |
|---|---|
| `/usr/bin/portap` | abrir/ocultar el panel y CLI de usuario |
| `/usr/bin/portapd` | servicio |
| `/usr/bin/portapctl` | herramienta de control |
| `/usr/bin/portap-settings` | ventana de Ajustes |
| `/usr/lib/portap/portap/` | paquete Python |
| `/usr/share/glib-2.0/schemas/org.portap.clipboard.gschema.xml` | esquema GSettings |
| `/usr/share/applications/portap.desktop`, `portap-settings.desktop` | lanzadores |
| `/usr/share/icons/hicolor/scalable/apps/portap.svg` | icono |
| `/etc/xdg/autostart/portap-daemon.desktop` | arranque del servicio al iniciar sesión |
| `/usr/share/doc/portap/` | README, docs, copyright, changelog |

Dependencias: `python3`, `python3-gi`, `gir1.2-gtk-3.0`, `libglib2.0-bin`,
`libx11-6`, `libxtst6`, `dconf-gsettings-backend | gsettings-backend`,
`librsvg2-common`. Recomienda `cinnamon`.

## Scripts de mantenimiento

- **postinst**: compila los esquemas GSettings, refresca cachés de iconos y
  lanzadores y avisa si detecta una instalación de desarrollo en algún home
  (para evitar dos servicios o dos autostart).
- **prerm**: detiene los procesos de Portap (solo los suyos) y, al desinstalar,
  elimina los atajos de Cinnamon de cada usuario con sesión activa
  (`portapctl remove-shortcuts` con el bus de sesión de ese usuario).
- **postrm**: al purgar, elimina `/usr/lib/portap` y avisa de que los datos del
  usuario se conservan según la política Debian; indica cómo borrarlos
  (`portapctl purge-user-data --yes`).

### Sobre el atajo Super+V

El atajo de Cinnamon vive en el `dconf` de cada usuario y no puede crearse
desde `postinst`, que se ejecuta como root. Lo registra el propio servicio la
primera vez que arranca en la sesión de cada usuario (el autostart
`/etc/xdg/autostart/portap-daemon.desktop`), y también se puede forzar con:

```bash
portapctl setup
```

## Instalación

```bash
sudo apt install ./dist/portap_1.0.0_all.deb
```

> **Antes de instalar el paquete**, si tenías la instalación de desarrollo,
> retírala para no dejar dos servicios ni dos autostart:
>
> ```bash
> ./scripts/uninstall-dev.sh --purge
> ```
>
> La migración de datos de la versión 0.x (`clipmint`) se hace sola al
> arrancar el servicio por primera vez: mueve `~/.local/share/clipboard-native-mint`
> a `~/.local/share/portap`, traduce las claves antiguas de GSettings
> (`opacity` → `bg-opacity`, `animation` → `animation-type`,
> `shadow` → `shadow-intensity`), elimina el autostart antiguo y quita los
> atajos viejos de Cinnamon antes de crear los nuevos.

## Desinstalación

```bash
sudo apt remove portap      # quita el programa; conserva el historial del usuario
sudo apt purge portap       # además limpia /usr/lib/portap
```

Los datos del usuario (`~/.local/share/portap`, `~/.config/portap`,
`~/.cache/portap`) **no** se borran desde el paquete (política Debian). Para
eliminarlos:

```bash
portapctl purge-user-data --yes
```

Si se quitó el paquete antes de borrar los datos, basta con borrar esas tres
carpetas del home.

## Verificación del paquete

```bash
dpkg-deb --info dist/portap_1.0.0_all.deb
dpkg-deb --contents dist/portap_1.0.0_all.deb
lintian dist/portap_1.0.0_all.deb        # si lintian está instalado
```

`tests/test_deb_packaging.py` comprueba de forma automática la estructura del
árbol `debian/`, la sintaxis de los scripts de mantenimiento y, si el `.deb`
está construido, su `control`, su contenido y que no incluye `__pycache__` ni
rutas personales.
