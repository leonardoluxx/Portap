"""Diálogos de confirmación de Portap (panel y ventana de Ajustes).

Las acciones destructivas (borrar un elemento, vaciar el historial) piden
confirmación salvo que el usuario lo desactive en Ajustes
(`confirm-delete`). El diálogo incluye la casilla «No volver a preguntar»,
que desactiva ese ajuste; se puede volver a activar en Ajustes → Historial.

`requires_confirmation()` es una función pura para poder probarla sin GTK.
"""

from __future__ import annotations


def requires_confirmation(settings: dict) -> bool:
    """¿Hay que pedir confirmación para acciones destructivas?"""
    return bool(settings.get("confirm-delete", True))


def confirm(parent, title: str, message: str, action_label: str, checkbox_label: str | None = None):
    """Muestra un diálogo modal.

    Devuelve (confirmado, no_volver_a_preguntar). Si el usuario cancela o
    cierra el diálogo, confirmado es False.
    """
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.NONE,
        text=message,
    )
    dialog.set_title(title)
    dialog.add_button(_tr("Cancelar"), Gtk.ResponseType.CANCEL)
    confirm_button = dialog.add_button(action_label, Gtk.ResponseType.OK)
    confirm_button.get_style_context().add_class("destructive-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    checkbox = None
    if checkbox_label:
        checkbox = Gtk.CheckButton(label=checkbox_label)
        checkbox.set_margin_start(12)
        dialog.get_message_area().pack_start(checkbox, False, False, 6)
    dialog.show_all()
    response = dialog.run()
    dont_ask = bool(checkbox.get_active()) if checkbox is not None else False
    dialog.destroy()
    return response == Gtk.ResponseType.OK, dont_ask


def _tr(text: str) -> str:
    from .i18n import tr

    return tr(text)
