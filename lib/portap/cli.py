"""Interfaz de línea de órdenes de Portap (portapctl / portap <subcomando>).

Uso:
    portapctl status
    portapctl ping
    portapctl list [consulta] [--limit N] [--json]
    portapctl copy UUID
    portapctl pin UUID | unpin UUID | delete UUID
    portapctl tag UUID etiqueta[,etiqueta…]
    portapctl tags
    portapctl clear [--pinned]
    portapctl undo
    portapctl stats
    portapctl optimize           (compactar la base de datos y limpiar huérfanas)
    portapctl private on|off | toggle-private
    portapctl export FICHERO [--pinned] [--query CONSULTA]
    portapctl import FICHERO [--replace]
    portapctl conflicts
    portapctl profiles | profile-use NOMBRE|ID|off
    portapctl profile-add NOMBRE [--private] [--windows a,b] [--patterns p1,p2]
    portapctl profile-edit NOMBRE [--name N] [--private on|off] [--windows a,b] [--patterns p1,p2]
    portapctl profile-rm NOMBRE|ID
    portapctl doctor             (diagnóstico del entorno)
    portapctl setup              (atajos + autostart + migración)
    portapctl shortcuts          (estado de los atajos en Cinnamon)
    portapctl remove-shortcuts
    portapctl purge-user-data --yes
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import sys
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import GLib  # noqa: E402

from . import (
    __version__,
    autostart,
    conflicts,
    crypto,
    doctor,
    keybindings,
    migration,
    paths,
    profiles,
    updater,
)
from .client import DaemonClient, DaemonError, DaemonUnavailable
from .config import Config
from .format import human_size



def filter_export_payload(payload: dict, uuids, scope: str) -> dict:
    """Recorta un volcado de exportación a las entradas indicadas."""
    wanted = set(uuids)
    return {
        "format": payload.get("format", "portap"),
        "version": payload.get("version", 1),
        "exported_at": payload.get("exported_at"),
        "scope": scope,
        "items": [i for i in payload.get("items", []) if i.get("uuid") in wanted],
    }


def cmd_list(args) -> int:
    client = DaemonClient()
    items = client.list_items(args.query or "", args.limit)
    if args.json:
        print(json.dumps(items, indent=2, ensure_ascii=False))
        return 0
    if not items:
        print("(historial vacío)")
        return 0
    for item in items:
        mark = "*" if item["pinned"] else " "
        kind = "img" if item["kind"] == "image" else "txt"
        preview = item["preview"].replace("\n", " ⏎ ")[:60]
        if item["kind"] == "image":
            preview = f"{item['width']}x{item['height']} px"
        print(
            f"{mark} {item['uuid'][:8]}  {kind}  {human_size(item['bytes']):>9}  {preview}"
        )
    return 0


def cmd_status(args) -> int:
    client = DaemonClient()
    status = client.status()
    print(json.dumps(status, indent=2, ensure_ascii=False))
    return 0


def cmd_conflicts(args) -> int:
    client = DaemonClient()
    try:
        info = client.status().get("conflicts") or {}
    except DaemonUnavailable:
        info = conflicts.detect()
    if not info.get("any"):
        print("Sin conflictos: no se han detectado otros gestores de portapapeles.")
        return 0
    for item in info.get("processes", []):
        print(
            f"proceso: {item['name']} ({item['id']}), pids: "
            f"{', '.join(str(p) for p in item['pids'])}"
        )
    for item in info.get("autostart", []):
        print(
            f"autostart ({item['scope']}): {item['name']} → {item['file']}"
        )
    print("Recomendación: desactiva el otro gestor si aparecen pegados inesperados.")
    return 0


def cmd_doctor(args) -> int:
    client = DaemonClient()
    results = doctor.run_checks(config=Config(), client=client)
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        print(doctor.format_report(results))
    return 0 if all(item["level"] != "fail" for item in results) else 1


def _split_list(value: str) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _report(ok: bool, ok_text: str, fail_text: str = "falló") -> int:
    """Imprime el resultado y devuelve 0 si fue bien, 1 si falló."""
    print(ok_text if ok else fail_text)
    return 0 if ok else 1


def cmd_profiles(args) -> int:
    config = Config()
    loaded = profiles.load_profiles(config)
    active = profiles.active_profile(config, loaded)
    print(f"perfil activo: {active['name'] if active else '(ninguno)'}")
    if not loaded:
        print("(sin perfiles)")
        return 0
    for profile in loaded:
        mark = "*" if active and profile["id"] == active["id"] else " "
        print(
            f"{mark} {profile['id']}  {profile['name']}  "
            f"privado={'sí' if profile['private-mode'] else 'no'}  "
            f"ventanas={len(profile['exclude-windows'])}  "
            f"patrones={len(profile['exclude-patterns'])}"
        )
    return 0


def cmd_profile_use(args) -> int:
    config = Config()
    profile = profiles.activate(config, args.name)
    if args.name.lower() not in ("off", "ninguno", "none", "") and profile is None:
        print(f"no existe el perfil {args.name!r}", file=sys.stderr)
        return 1
    print(f"perfil activo: {profile['name'] if profile else '(ninguno)'}")
    return 0


def cmd_profile_add(args) -> int:
    config = Config()
    if profiles.find_profile(profiles.load_profiles(config), args.name):
        print(f"ya existe un perfil con ese nombre: {args.name!r}", file=sys.stderr)
        return 1
    profile = profiles.new_profile(
        args.name,
        exclude_windows=_split_list(args.windows),
        exclude_patterns=_split_list(args.patterns),
        private_mode=bool(args.private),
    )
    loaded = profiles.load_profiles(config)
    loaded.append(profile)
    profiles.save_profiles(config, loaded)
    print(f"perfil creado: {profile['id']} ({profile['name']})")
    return 0


def cmd_profile_edit(args) -> int:
    config = Config()
    loaded = profiles.load_profiles(config)
    profile = profiles.find_profile(loaded, args.name)
    if profile is None:
        print(f"no existe el perfil {args.name!r}", file=sys.stderr)
        return 1
    if args.new_name:
        profile["name"] = args.new_name.strip() or profile["name"]
    if args.private is not None:
        profile["private-mode"] = args.private == "on"
    if args.windows is not None:
        profile["exclude-windows"] = _split_list(args.windows)
    if args.patterns is not None:
        profile["exclude-patterns"] = _split_list(args.patterns)
    profiles.save_profiles(config, loaded)
    print(f"perfil actualizado: {profile['name']}")
    return 0


def cmd_profile_rm(args) -> int:
    config = Config()
    loaded = profiles.load_profiles(config)
    profile = profiles.find_profile(loaded, args.name)
    if profile is None:
        print(f"no existe el perfil {args.name!r}", file=sys.stderr)
        return 1
    loaded = [p for p in loaded if p["id"] != profile["id"]]
    profiles.save_profiles(config, loaded)
    print(f"perfil eliminado: {profile['name']}")
    return 0


def cmd_setup(args) -> int:
    config = Config()
    report = migration.run(report_log=print)
    autostart.set_enabled(bool(config.get("autostart")))
    keybindings.reconcile(config)
    print("Portap configurado para el usuario actual.")
    for line in keybindings.status_lines():
        print(f"  atajo {line}")
    print(f"  autostart: {'activado' if autostart.is_enabled() else 'desactivado'}")
    if report:
        print(f"  migración: {report}")
    return 0


def cmd_shortcuts(args) -> int:
    config = Config()
    print(f"configuración ({config.backend}):")
    for key in ("shortcut", "shortcut-private"):
        value = str(config.get(key) or "")
        print(f"  {key} = {value!r} -> {keybindings.accel_to_human(value) or 'sin atajo'}")
    print("estado en Cinnamon:")
    for line in keybindings.status_lines():
        print(f"  {line}")
    return 0


def cmd_remove_shortcuts(args) -> int:
    for kind in keybindings.SHORTCUTS:
        keybindings.remove_shortcut(kind)
    keybindings.remove_legacy()
    print("atajos de Portap eliminados de Cinnamon")
    return 0


def cmd_purge_user_data(args) -> int:
    if not args.yes:
        print(
            "Esto borrará el historial, las imágenes y la configuración de Portap "
            "del usuario actual:\n  "
            + "\n  ".join(str(p) for p in (paths.data_dir(), paths.config_dir(), paths.cache_dir()))
            + "\nAñade --yes para confirmar.",
            file=sys.stderr,
        )
        return 2
    for directory in (paths.data_dir(), paths.config_dir(), paths.cache_dir()):
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)
            print(f"borrado: {directory}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="portapctl", description=__doc__)
    parser.add_argument("--version", action="version", version=f"Portap {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="estado del servicio").set_defaults(func=cmd_status)
    sub.add_parser("ping", help="comprobar que el servicio responde").set_defaults(
        func=lambda args: print(DaemonClient()._call("Ping", None, ())[0]) or 0
    )
    sub.add_parser("conflicts", help="otros gestores de portapapeles detectados").set_defaults(
        func=cmd_conflicts
    )
    sub.add_parser("profiles", help="perfiles de privacidad").set_defaults(
        func=cmd_profiles
    )
    p_puse = sub.add_parser("profile-use", help="activar un perfil de privacidad")
    p_puse.add_argument("name", help="nombre o id del perfil, o 'off'")
    p_puse.set_defaults(func=cmd_profile_use)
    p_padd = sub.add_parser("profile-add", help="crear un perfil de privacidad")
    p_padd.add_argument("name")
    p_padd.add_argument("--private", action="store_true", help="activar el modo privado")
    p_padd.add_argument("--windows", default="", help="ventanas excluidas, separadas por comas")
    p_padd.add_argument("--patterns", default="", help="patrones excluidos, separados por comas")
    p_padd.set_defaults(func=cmd_profile_add)
    p_pedit = sub.add_parser("profile-edit", help="editar un perfil de privacidad")
    p_pedit.add_argument("name")
    p_pedit.add_argument(
        "--name", "--name-new", dest="new_name", default="",
        help="nuevo nombre del perfil",
    )
    p_pedit.add_argument("--private", choices=["on", "off"], default=None)
    p_pedit.add_argument("--windows", default=None)
    p_pedit.add_argument("--patterns", default=None)
    p_pedit.set_defaults(func=cmd_profile_edit)
    p_prm = sub.add_parser("profile-rm", help="eliminar un perfil de privacidad")
    p_prm.add_argument("name")
    p_prm.set_defaults(func=cmd_profile_rm)
    sub.add_parser("setup", help="atajos, autostart y migración").set_defaults(
        func=cmd_setup
    )
    p_doctor = sub.add_parser("doctor", help="diagnóstico del entorno")
    p_doctor.add_argument("--json", action="store_true")
    p_doctor.set_defaults(func=cmd_doctor)
    sub.add_parser("shortcuts", help="estado de los atajos").set_defaults(
        func=cmd_shortcuts
    )
    sub.add_parser("remove-shortcuts", help="quitar los atajos de Cinnamon").set_defaults(
        func=cmd_remove_shortcuts
    )

    p_list = sub.add_parser("list", help="listar el historial")
    p_list.add_argument("query", nargs="?", default="")
    p_list.add_argument("--limit", type=int, default=50)
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_copy = sub.add_parser("copy", help="volver a copiar una entrada")
    p_copy.add_argument("uuid")
    p_copy.set_defaults(
        func=lambda a: _report(DaemonClient().copy_item(a.uuid), "copiado")
    )

    for name, method, flag in (
        ("pin", "set_pinned", True),
        ("unpin", "set_pinned", False),
    ):
        p = sub.add_parser(name, help=f"{name} una entrada")
        p.add_argument("uuid")
        p.set_defaults(
            func=lambda a, flag=flag: _report(
                getattr(DaemonClient(), "set_pinned")(a.uuid, flag), "ok"
            )
        )

    p_tag = sub.add_parser("tag", help="poner etiquetas a una entrada")
    p_tag.add_argument("uuid")
    p_tag.add_argument("tags", nargs="+", help="etiquetas separadas por comas o espacios")
    p_tag.set_defaults(
        func=lambda a: _report(
            DaemonClient().set_tags(a.uuid, ",".join(a.tags)), "etiquetada"
        )
    )

    def _tags(a):
        data = DaemonClient().stats().get("tags", [])
        if not data:
            print("(sin etiquetas)")
            return 0
        for entry in data:
            print(f"{entry['tag']:<20} {entry['count']}")
        return 0

    sub.add_parser("tags", help="listar etiquetas").set_defaults(func=_tags)

    p_del = sub.add_parser("delete", help="borrar una entrada")
    p_del.add_argument("uuid")
    p_del.set_defaults(
        func=lambda a: _report(DaemonClient().delete(a.uuid), "borrada")
    )

    sub.add_parser("undo", help="deshacer el último borrado").set_defaults(
        func=lambda a: _report(
            DaemonClient().undo_delete(), "deshecho", "nada que deshacer"
        )
    )

    def _stats(a):
        print(json.dumps(DaemonClient().stats(), indent=2, ensure_ascii=False))
        return 0

    sub.add_parser("stats", help="estadísticas del historial").set_defaults(func=_stats)

    def _optimize(a):
        result = DaemonClient().optimize()
        removed = int(result.get("removed", 0))
        print(
            f"base de datos compactada; {removed} imágenes huérfanas eliminadas; "
            f"tamaño actual: {human_size(int(result.get('db_size_bytes', 0)))}"
        )
        return 0

    sub.add_parser("optimize", help="compactar la base de datos").set_defaults(
        func=_optimize
    )

    def _security(a):
        status = DaemonClient().status()
        info = {
            "encrypted": bool(status.get("encrypted")),
            "algorithm": status.get("algorithm", ""),
            "kdf": status.get("kdf", ""),
            "key_backend": status.get("key_backend", ""),
            "encryption_summary": status.get("encryption_summary", ""),
            "db_path": status.get("db_path", ""),
        }
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return 0

    sub.add_parser("security", help="estado del cifrado en reposo").set_defaults(
        func=_security
    )

    def _rotate_key(a):
        result = DaemonClient().rotate_key()
        print(
            f"clave rotada: {result.get('items', 0)} elementos, "
            f"{result.get('images', 0)} imágenes re-cifradas "
            f"({result.get('algorithm', '')} / {result.get('key_backend', '')})"
        )
        return 0

    sub.add_parser("rotate-key", help="rotar la clave maestra de cifrado").set_defaults(
        func=_rotate_key
    )

    p_clear = sub.add_parser("clear", help="vaciar el historial")
    p_clear.add_argument("--pinned", action="store_true", help="incluir fijados")
    p_clear.set_defaults(
        func=lambda a: _report(DaemonClient().clear_all(a.pinned), "historial vaciado")
    )

    p_priv = sub.add_parser("private", help="modo privado")
    p_priv.add_argument("state", choices=["on", "off"])
    p_priv.set_defaults(
        func=lambda a: _report(DaemonClient().set_private(a.state == "on"), "ok")
    )

    sub.add_parser("toggle-private", help="alternar el modo privado").set_defaults(
        func=lambda a: print(
            "modo privado:",
            "activado" if DaemonClient().toggle_private() else "desactivado",
        )
        or 0
    )

    p_export = sub.add_parser("export", help="exportar historial, fijados o una búsqueda")
    p_export.add_argument("file")
    p_export.add_argument("--pinned", action="store_true")
    p_export.add_argument("--query", default="", help="solo lo que encaje con la búsqueda")
    p_export.add_argument("--encrypt", action="store_true", help="cifrar la exportación con contraseña (Scrypt + AES-256-GCM)")
    p_export.add_argument("--password-env", default="", help="variable de entorno con la contraseña")

    def _export(a):
        client = DaemonClient()
        payload = client.export("pinned" if a.pinned else "all")
        if a.query:
            wanted = [i["uuid"] for i in client.list_items(a.query, 5000)]
            payload = filter_export_payload(payload, wanted, f"query:{a.query}")
        count = len(payload.get("items", []))
        if a.encrypt or a.password_env:
            if a.password_env:
                password = os.environ.get(a.password_env, "")
                if not password:
                    print(f"portapctl: variable {a.password_env} vacía o ausente", file=sys.stderr)
                    return 1
            else:
                password = getpass.getpass("Contraseña para cifrar la exportación: ")
                confirm = getpass.getpass("Repetir contraseña: ")
                if not password or password != confirm:
                    print("portapctl: las contraseñas no coinciden o están vacías", file=sys.stderr)
                    return 1
            payload = crypto.encrypt_backup(payload, password)
        try:
            crypto.atomic_write_text(
                Path(a.file),
                json.dumps(payload, indent=2, ensure_ascii=False),
                mode=0o600,
            )
        except OSError as exc:
            print(f"portapctl: no se pudo escribir {a.file}: {exc}", file=sys.stderr)
            return 1
        suffix = " (cifradas)" if (a.encrypt or a.password_env) else ""
        print(f"exportadas {count} entradas{suffix} a {a.file}")
        return 0

    p_export.set_defaults(func=_export)

    p_import = sub.add_parser("import", help="importar un archivo exportado (plano o cifrado)")
    p_import.add_argument("file")
    p_import.add_argument("--replace", action="store_true")
    p_import.add_argument("--password-env", default="", help="variable de entorno con la contraseña")

    def _import(a):
        client = DaemonClient()
        try:
            payload = json.loads(Path(a.file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"portapctl: no se pudo leer {a.file}: {exc}", file=sys.stderr)
            return 1
        if crypto.is_encrypted_backup(payload):
            if a.password_env:
                password = os.environ.get(a.password_env, "")
            else:
                password = getpass.getpass("Contraseña para descifrar la exportación: ")
            try:
                payload = crypto.decrypt_backup(payload, password)
            except crypto.DecryptionError as exc:
                print(f"portapctl: {exc}", file=sys.stderr)
                return 1
        try:
            result = client.import_data(payload, replace=bool(a.replace))
        except DaemonError as exc:
            print(f"portapctl: {exc}", file=sys.stderr)
            return 1
        print(result)
        return 0

    p_import.set_defaults(func=_import)

    def _check_update(a):
        res = updater.check_for_updates()
        print(res.message)
        if res.status == "update-available" and res.release_url:
            print(res.release_url)
        return 0

    sub.add_parser("check-update", help="buscar actualizaciones en GitHub").set_defaults(
        func=_check_update
    )

    p_purge = sub.add_parser("purge-user-data", help="borrar historial y configuración")
    p_purge.add_argument("--yes", action="store_true")
    p_purge.set_defaults(func=cmd_purge_user_data)

    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--panel":
        from . import panel_main

        return panel_main.main(argv[1:])
    if argv and argv[0] == "--settings":
        from . import settings_main

        return settings_main.main(argv[1:])

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except DaemonError as exc:
        print(f"portapctl: {exc}", file=sys.stderr)
        return 1
    except DaemonUnavailable:
        print(
            "portapctl: el servicio de Portap no responde. ¿Está arrancado portapd?",
            file=sys.stderr,
        )
        return 1
    except GLib.Error as exc:
        print(f"portapctl: {exc.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
