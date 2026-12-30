"""Acceso mínimo a X11 con ctypes (libX11 + libXtst). Sin dependencias extra.

Qué resuelve:
  * ventana activa (EWMH ``_NET_ACTIVE_WINDOW``) con WM_CLASS y título,
  * restaurar el foco a una ventana (mensaje EWMH ``_NET_ACTIVE_WINDOW`` a la
    raíz, que es lo que respeta Muffin; ``XSetInputFocus`` solo como último
    recurso porque los gestores de ventanas suelen revertirlo),
  * inyectar Ctrl+V / Ctrl+Shift+V con la extensión XTEST.

Todo es X11. En Wayland este módulo no sirve (no hay XTEST ni propiedad de
ventana activa global accesible a clientes normales); se documenta la
limitación y las funciones devuelven fallos limpios.
"""

from __future__ import annotations

import ctypes
import ctypes.util

from .paste_rules import TargetWindow

# --- tipos de Xlib -----------------------------------------------------------
Window = ctypes.c_ulong
Atom = ctypes.c_ulong
Bool = ctypes.c_int
Status = ctypes.c_int
_ulong_p = ctypes.POINTER(ctypes.c_ulong)
_int_p = ctypes.POINTER(ctypes.c_int)
_void_p_p = ctypes.POINTER(ctypes.c_void_p)

ANY_PROPERTY_TYPE = 0
XA_WINDOW = 33
XA_STRING = 31
PROP_MODE_REPLACE = 0

SUBSTRUCTURE_REDIRECT_MASK = 1 << 20
SUBSTRUCTURE_NOTIFY_MASK = 1 << 19

CLIENT_MESSAGE = 33


class XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", Window),
        ("message_type", Atom),
        ("format", ctypes.c_int),
        ("data", ctypes.c_long * 5),
    ]


class XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xclient", XClientMessageEvent),
        ("pad", ctypes.c_long * 24),
    ]


class _X11:
    """Carga perezosa de libX11/libXtst con sus prototipos."""

    def __init__(self) -> None:
        self.ok = False
        self.xtest = False
        self.dpy = None
        self._x11 = None
        self._xtst = None
        try:
            self._x11 = ctypes.CDLL("libX11.so.6")
        except OSError:
            try:
                path = ctypes.util.find_library("X11")
                self._x11 = ctypes.CDLL(path) if path else None
            except OSError:
                self._x11 = None
        if self._x11 is None:
            return
        x = self._x11
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x.XDefaultRootWindow.restype = Window
        x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x.XInternAtom.restype = Atom
        x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, Bool]
        x.XGetWindowProperty.restype = Status
        x.XGetWindowProperty.argtypes = [
            ctypes.c_void_p,
            Window,
            Atom,
            ctypes.c_long,
            ctypes.c_long,
            Bool,
            Atom,
            _ulong_p,
            _int_p,
            _ulong_p,
            _ulong_p,
            _void_p_p,
        ]
        x.XFree.argtypes = [ctypes.c_void_p]
        x.XSendEvent.restype = Status
        x.XSendEvent.argtypes = [
            ctypes.c_void_p,
            Window,
            Bool,
            ctypes.c_long,
            ctypes.POINTER(XEvent),
        ]
        x.XStringToKeysym.restype = ctypes.c_ulong
        x.XStringToKeysym.argtypes = [ctypes.c_char_p]
        x.XKeysymToKeycode.restype = ctypes.c_ubyte
        x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XFlush.argtypes = [ctypes.c_void_p]
        x.XSync.argtypes = [ctypes.c_void_p, Bool]
        x.XRaiseWindow.argtypes = [ctypes.c_void_p, Window]
        x.XSetInputFocus.argtypes = [ctypes.c_void_p, Window, ctypes.c_int, ctypes.c_ulong]
        x.XGetInputFocus.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(Window),
            _int_p,
        ]
        x.XGetSelectionOwner.restype = Window
        x.XGetSelectionOwner.argtypes = [ctypes.c_void_p, Atom]
        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            return
        self.ok = True
        self._load_xtest()

    def _load_xtest(self) -> None:
        try:
            self._xtst = ctypes.CDLL("libXtst.so.6")
        except OSError:
            path = ctypes.util.find_library("Xtst")
            self._xtst = ctypes.CDLL(path) if path else None
        if self._xtst is None:
            return
        t = self._xtst
        t.XTestQueryExtension.restype = Bool
        t.XTestQueryExtension.argtypes = [
            ctypes.c_void_p,
            _int_p,
            _int_p,
            _int_p,
            _int_p,
        ]
        t.XTestFakeKeyEvent.restype = Status
        t.XTestFakeKeyEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            Bool,
            ctypes.c_ulong,
        ]
        t.XTestFakeMotionEvent.restype = Status
        t.XTestFakeMotionEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_ulong,
        ]
        t.XTestFakeButtonEvent.restype = Status
        t.XTestFakeButtonEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            Bool,
            ctypes.c_ulong,
        ]
        ev, err, major, minor = (
            ctypes.c_int(),
            ctypes.c_int(),
            ctypes.c_int(),
            ctypes.c_int(),
        )
        self.xtest = bool(
            t.XTestQueryExtension(
                ctypes.c_void_p(self.dpy),
                ctypes.byref(ev),
                ctypes.byref(err),
                ctypes.byref(major),
                ctypes.byref(minor),
            )
        )

    # -- propiedades ---------------------------------------------------------
    def _get_property(self, window: int, name: str, req_type: int = 0):
        """Devuelve (tipo, formato, bytes) o None."""
        if not self.ok:
            return None
        x = self._x11
        atom = x.XInternAtom(ctypes.c_void_p(self.dpy), name.encode(), False)
        actual_type = ctypes.c_ulong(0)
        actual_format = ctypes.c_int(0)
        nitems = ctypes.c_ulong(0)
        bytes_after = ctypes.c_ulong(0)
        data = ctypes.c_void_p()
        status = x.XGetWindowProperty(
            ctypes.c_void_p(self.dpy),
            Window(window),
            atom,
            0,
            65536,
            False,
            Atom(req_type),
            ctypes.byref(actual_type),
            ctypes.byref(actual_format),
            ctypes.byref(nitems),
            ctypes.byref(bytes_after),
            ctypes.byref(data),
        )
        if status != 0 or not data.value:
            return None
        try:
            size = nitems.value * (actual_format.value // 8)
            raw = ctypes.string_at(data.value, size) if size else b""
            return actual_type.value, actual_format.value, raw
        finally:
            x.XFree(data)

    def _get_cardinal32(self, window: int, name: str) -> int:
        # Tipo cualquiera: _NET_ACTIVE_WINDOW es WINDOW y _NET_WM_PID CARDINAL;
        # pedir XA_WINDOW para todo hacía que _NET_WM_PID no devolviera nada.
        prop = self._get_property(window, name, 0)
        if not prop:
            return 0
        _type, _fmt, raw = prop
        if len(raw) < 4:
            return 0
        value = int.from_bytes(raw[:8] if len(raw) >= 8 else raw[:4], "little")
        return value

    def _get_string(self, window: int, name: str) -> str:
        prop = self._get_property(window, name)
        if not prop:
            return ""
        _type, _fmt, raw = prop
        return raw.decode("utf-8", "replace").rstrip("\x00").strip()

    # -- API -----------------------------------------------------------------
    def root_window(self) -> int:
        if not self.ok:
            return 0
        return int(self._x11.XDefaultRootWindow(ctypes.c_void_p(self.dpy)))

    def active_window_id(self) -> int:
        return self._get_cardinal32(self.root_window(), "_NET_ACTIVE_WINDOW")

    def focused_window_id(self) -> int:
        if not self.ok:
            return 0
        win = Window(0)
        revert = ctypes.c_int(0)
        self._x11.XGetInputFocus(
            ctypes.c_void_p(self.dpy), ctypes.byref(win), ctypes.byref(revert)
        )
        return int(win.value)

    def selection_owner(self, selection: str = "CLIPBOARD") -> int:
        """Ventana dueña de una selección X11 (llamada directa, sin bloqueo)."""
        if not self.ok:
            return 0
        atom = self._x11.XInternAtom(
            ctypes.c_void_p(self.dpy), selection.encode(), False
        )
        return int(self._x11.XGetSelectionOwner(ctypes.c_void_p(self.dpy), Atom(atom)))

    def window_info(self, window_id: int) -> TargetWindow:
        if not window_id:
            return TargetWindow()
        wm_class = self._get_string(window_id, "WM_CLASS").replace("\x00", " ")
        title = self._get_string(window_id, "_NET_WM_NAME") or self._get_string(
            window_id, "WM_NAME"
        )
        pid = self._get_cardinal32(window_id, "_NET_WM_PID")
        return TargetWindow(window_id, wm_class.strip(), title, pid)

    def active_window(self) -> TargetWindow:
        return self.window_info(self.active_window_id())

    def activate_window(self, window_id: int) -> bool:
        """Pide al WM (Muffin) que active la ventana; si no, foco directo."""
        if not self.ok or not window_id:
            return False
        x = self._x11
        event = XEvent()
        event.xclient.type = CLIENT_MESSAGE
        event.xclient.serial = 0
        event.xclient.send_event = 1
        event.xclient.display = ctypes.c_void_p(self.dpy)
        event.xclient.window = Window(window_id)
        event.xclient.message_type = x.XInternAtom(
            ctypes.c_void_p(self.dpy), b"_NET_ACTIVE_WINDOW", False
        )
        event.xclient.format = 32
        event.xclient.data[0] = 1  # source: aplicación (petición legítima)
        event.xclient.data[1] = 0  # CurrentTime
        event.xclient.data[2] = 0
        event.xclient.data[3] = 0
        event.xclient.data[4] = 0
        sent = x.XSendEvent(
            ctypes.c_void_p(self.dpy),
            Window(self.root_window()),
            False,
            ctypes.c_long(SUBSTRUCTURE_REDIRECT_MASK | SUBSTRUCTURE_NOTIFY_MASK),
            ctypes.byref(event),
        )
        x.XSync(ctypes.c_void_p(self.dpy), False)
        if sent:
            return True
        # Último recurso: subir y dar foco directo (algunos WM lo revierten)
        x.XRaiseWindow(ctypes.c_void_p(self.dpy), Window(window_id))
        x.XSetInputFocus(ctypes.c_void_p(self.dpy), Window(window_id), 1, 0)
        x.XSync(ctypes.c_void_p(self.dpy), False)
        return True

    def send_paste(self, modifier: str = "ctrl-v", delay_ms: int = 0) -> bool:
        """Inyecta Ctrl+V o Ctrl+Shift+V con XTEST. Devuelve True si envió."""
        if not (self.ok and self.xtest):
            return False
        x, t = self._x11, self._xtst
        ctrl = x.XKeysymToKeycode(
            ctypes.c_void_p(self.dpy), x.XStringToKeysym(b"Control_L")
        )
        shift = x.XKeysymToKeycode(
            ctypes.c_void_p(self.dpy), x.XStringToKeysym(b"Shift_L")
        )
        v_key = x.XKeysymToKeycode(ctypes.c_void_p(self.dpy), x.XStringToKeysym(b"v"))
        if not ctrl or not v_key or (modifier == "ctrl-shift-v" and not shift):
            return False
        dpy = ctypes.c_void_p(self.dpy)
        sequence = [(ctrl, True)]
        if modifier == "ctrl-shift-v":
            sequence.append((shift, True))
        sequence.append((v_key, True))
        sequence.append((v_key, False))
        if modifier == "ctrl-shift-v":
            sequence.append((shift, False))
        sequence.append((ctrl, False))
        for keycode, press in sequence:
            t.XTestFakeKeyEvent(dpy, keycode, 1 if press else 0, 0)
        x.XFlush(dpy)
        x.XSync(dpy, False)
        return True

    def click(self, x: int, y: int, button: int = 1) -> bool:
        """Mueve el puntero a (x, y) y hace un clic (solo para pruebas)."""
        if not (self.ok and self.xtest):
            return False
        t = self._xtst
        dpy = ctypes.c_void_p(self.dpy)
        t.XTestFakeMotionEvent(dpy, -1, int(x), int(y), 0)
        t.XTestFakeButtonEvent(dpy, int(button), 1, 0)
        t.XTestFakeButtonEvent(dpy, int(button), 0, 0)
        self._x11.XFlush(dpy)
        self._x11.XSync(dpy, False)
        return True

    def send_key(self, keysym_name: str) -> bool:
        """Pulsa y suelta una tecla por nombre de keysym (p. ej. 'Return')."""
        if not (self.ok and self.xtest):
            return False
        x, t = self._x11, self._xtst
        keycode = x.XKeysymToKeycode(
            ctypes.c_void_p(self.dpy), x.XStringToKeysym(keysym_name.encode())
        )
        if not keycode:
            return False
        dpy = ctypes.c_void_p(self.dpy)
        t.XTestFakeKeyEvent(dpy, keycode, 1, 0)
        t.XTestFakeKeyEvent(dpy, keycode, 0, 0)
        x.XFlush(dpy)
        x.XSync(dpy, False)
        return True

    def close(self) -> None:
        if self.ok and self.dpy:
            try:
                self._x11.XCloseDisplay(ctypes.c_void_p(self.dpy))
            except Exception:
                pass
        self.ok = False
        self.dpy = None


_instance: _X11 | None = None


def instance() -> _X11:
    global _instance
    if _instance is None:
        _instance = _X11()
    return _instance


def xtest_available() -> bool:
    return bool(instance().xtest)


def active_window() -> TargetWindow:
    return instance().active_window()


def window_info(window_id: int) -> TargetWindow:
    return instance().window_info(window_id)


def selection_owner(selection: str = "CLIPBOARD") -> int:
    return instance().selection_owner(selection)


def activate_window(window_id: int) -> bool:
    return instance().activate_window(window_id)


def send_paste(modifier: str = "ctrl-v") -> bool:
    return instance().send_paste(modifier)


def send_key(keysym_name: str) -> bool:
    return instance().send_key(keysym_name)


def click(x: int, y: int, button: int = 1) -> bool:
    return instance().click(x, y, button)
