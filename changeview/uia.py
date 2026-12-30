"""Reading a window's controls as text through Windows UI Automation, the interface that screen readers use.

Only ctypes, nothing to install. One call fetches the whole window at once, so that reading stays fast. Password fields are never read.
"""

from __future__ import annotations

import ctypes
import functools
import uuid
from ctypes import wintypes
from dataclasses import dataclass, field

import numpy as np

NAME, KIND, BOX, ENABLED, HIDDEN, VALUE, SELECTED, TICKED, SECRET, OPENED, HAS_VALUE, HAS_TEXT = (
    30005, 30003, 30001, 30010, 30022, 30045, 30079, 30086, 30019, 30070, 30043, 30040)
WANTED = (NAME, KIND, BOX, ENABLED, HIDDEN, VALUE, SELECTED, TICKED, SECRET, OPENED, HAS_VALUE, HAS_TEXT)
TEXT_PATTERN, MOST_TEXT = 10014, 6000
KINDS = {50000: "button", 50001: "calendar", 50002: "checkbox", 50003: "combobox", 50004: "field", 50005: "link", 50006: "image", 50007: "item",
         50008: "list", 50009: "menu", 50010: "menubar", 50011: "menu item", 50012: "progress", 50013: "radio", 50014: "scrollbar",
         50015: "slider", 50016: "spinner", 50017: "status bar", 50018: "tabs", 50019: "tab", 50020: "text", 50021: "toolbar",
         50022: "tooltip", 50023: "tree", 50024: "tree item", 50025: "custom", 50026: "group", 50027: "thumb", 50028: "grid",
         50029: "cell", 50030: "document", 50031: "split button", 50032: "window", 50033: "pane", 50034: "header", 50035: "column",
         50036: "table", 50037: "title bar", 50038: "line"}


class NoAutomation(RuntimeError):
    """The window cannot be read as text."""


class _Variant(ctypes.Structure):
    class _Data(ctypes.Union):
        _fields_ = [("long", ctypes.c_long), ("bool", ctypes.c_short), ("double", ctypes.c_double), ("pointer", ctypes.c_void_p),
                    ("room", ctypes.c_byte * 16)]
    _fields_ = [("type", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("data", _Data)]


@dataclass
class Control:
    kind: str
    name: str = ""
    value: str = ""
    box: tuple[int, int, int, int] = (0, 0, 0, 0)      # left, top, width, height on the real screen
    enabled: bool = True
    hidden: bool = False
    selected: bool = False
    ticked: int | None = None
    opened: int | None = None
    unread: bool = False                   # it holds something that could not be read, which is not the same as empty
    children: list["Control"] = field(default_factory=list)


def real_pixels(work):
    """Runs `work` with places in real screen pixels. Without this, Windows gives smaller numbers on a screen set to 150%."""
    @functools.wraps(work)
    def exact(*args, **more):
        change = ctypes.WinDLL("user32").SetThreadDpiAwarenessContext
        change.restype, change.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
        before = change(ctypes.c_void_p(-4)) or change(ctypes.c_void_p(-3))
        try:
            return work(*args, **more)
        finally:
            if before:
                change(before)
    return exact


def _guid(text: str):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _call(this, index: int, *args, kinds=()):
    """Method number `index` of a COM object. Raises when it reports a failure."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    method = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[index])
    code = method(this, *args)
    if code < 0:
        raise NoAutomation(f"Windows could not read this window ({code & 0xFFFFFFFF:#x}).")
    return code


def _release(this) -> None:
    if this:
        table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(this)


def _get(element, what: int):
    variant = _Variant()
    _call(element, 12, what, ctypes.byref(variant), kinds=(ctypes.c_int, ctypes.POINTER(_Variant)))
    try:
        kind, data = variant.type, variant.data
        if kind == 8:
            return ctypes.wstring_at(data.pointer) if data.pointer else ""
        if kind == 3:
            return data.long
        if kind == 11:
            return bool(data.bool)
        if kind == 0x2005:                     # four doubles
            start = ctypes.c_void_p()
            if ctypes.oledll.oleaut32.SafeArrayAccessData(ctypes.c_void_p(data.pointer), ctypes.byref(start)) == 0:
                four = tuple((ctypes.c_double * 4).from_address(start.value))
                ctypes.oledll.oleaut32.SafeArrayUnaccessData(ctypes.c_void_p(data.pointer))
                return four
        return None
    finally:
        ctypes.windll.oleaut32.VariantClear(ctypes.byref(variant))


def _long_text(element) -> str | None:
    """The visible text of a document, such as a page in Word. None when it cannot be read."""
    out = ctypes.POINTER(ctypes.c_void_p)
    pattern, ranges, found = ctypes.c_void_p(), ctypes.c_void_p(), []
    try:
        _call(element, 16, TEXT_PATTERN, ctypes.byref(pattern), kinds=(ctypes.c_int, out))
        if not pattern:
            return None
        _call(pattern, 6, ctypes.byref(ranges), kinds=(out,))
        count = ctypes.c_int()
        if ranges:
            _call(ranges, 3, ctypes.byref(count), kinds=(ctypes.POINTER(ctypes.c_int),))
        for i in range(min(count.value, 200)):
            part, text = ctypes.c_void_p(), ctypes.c_void_p()
            _call(ranges, 4, i, ctypes.byref(part), kinds=(ctypes.c_int, out))
            try:
                _call(part, 12, MOST_TEXT, ctypes.byref(text), kinds=(ctypes.c_int, out))
                if text:
                    found.append(ctypes.wstring_at(text.value))
                    ctypes.windll.oleaut32.SysFreeString(text)
            finally:
                _release(part)
        return "\n".join(found)[:MOST_TEXT]
    except (NoAutomation, OSError):
        return None
    finally:
        _release(ranges)
        _release(pattern)


def _control(element, room: list[int], depth: int) -> Control:
    room[0] -= 1
    box = _get(element, BOX) or (0, 0, 0, 0)
    box = tuple(int(v) if abs(v) < 1e6 else 0 for v in box)
    secret = _get(element, SECRET) is True
    kind = KINDS.get(_get(element, KIND), "custom")
    value = "" if secret else _get(element, VALUE)
    ticked, opened = _get(element, TICKED), _get(element, OPENED)
    unread = False
    if not secret and not value and kind in ("document", "field", "custom", "pane"):
        if _get(element, HAS_TEXT) is True:
            value = _long_text(element)
            unread = value is None
        else:
            unread = kind in ("document", "field") and _get(element, HAS_VALUE) is not True
    found = Control("password field" if secret else kind, _get(element, NAME) or "", value if isinstance(value, str) else "", box,
                    _get(element, ENABLED) is not False, _get(element, HIDDEN) is True, _get(element, SELECTED) is True,
                    ticked if isinstance(ticked, int) else None, opened if isinstance(opened, int) else None,
                    unread)
    children = ctypes.c_void_p()
    try:
        _call(element, 19, ctypes.byref(children), kinds=(ctypes.POINTER(ctypes.c_void_p),))
    except (NoAutomation, OSError):
        return found
    if not children:
        return found
    try:
        count = ctypes.c_int()
        _call(children, 3, ctypes.byref(count), kinds=(ctypes.POINTER(ctypes.c_int),))
        for i in range(count.value):
            if room[0] <= 0 or depth > 60:
                break
            child = ctypes.c_void_p()
            _call(children, 4, i, ctypes.byref(child), kinds=(ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)))
            try:
                found.children.append(_control(child, room, depth + 1))
            finally:
                _release(child)
    finally:
        _release(children)
    return found


@real_pixels
def read_window(handle: int, most: int = 4000) -> Control:
    """Everything a window says about itself, as a tree."""
    ole = ctypes.windll.ole32
    began = ole.CoInitializeEx(None, 0)
    automation, request, element, view = (ctypes.c_void_p() for _ in range(4))
    try:
        if ole.CoCreateInstance(_guid("ff48dba4-60ef-4201-aa87-54103eef594e"), None, 1, _guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"),
                                ctypes.byref(automation)) < 0:
            raise NoAutomation("Windows' UI Automation is not available.")
        out = ctypes.POINTER(ctypes.c_void_p)
        _call(automation, 20, ctypes.byref(request), kinds=(out,))
        for what in WANTED:
            _call(request, 3, what, kinds=(ctypes.c_int,))
        _call(request, 7, 7, kinds=(ctypes.c_int,))              # the element and everything below it
        _call(automation, 18, ctypes.byref(view), kinds=(out,))
        _call(request, 9, view, kinds=(ctypes.c_void_p,))
        _call(automation, 10, wintypes.HWND(handle), request, ctypes.byref(element), kinds=(wintypes.HWND, ctypes.c_void_p, out))
        if not element:
            raise NoAutomation("This window gives no text.")
        return _control(element, [most], 0)
    finally:
        for thing in (element, view, request, automation):
            _release(thing)
        if began in (0, 1):
            ole.CoUninitialize()


@real_pixels
def picture(handle: int) -> tuple["np.ndarray", tuple[int, int]]:
    """The window drawn by itself, also when another one covers it, and where its top left corner is on the screen."""
    user, gdi, box = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), wintypes.RECT()
    for library, names in ((user, ("GetWindowDC",)), (gdi, ("CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject"))):
        for name in names:
            getattr(library, name).restype = ctypes.c_void_p
    user.GetWindowRect(wintypes.HWND(handle), ctypes.byref(box))
    width, height = box.right - box.left, box.bottom - box.top
    if width < 2 or height < 2:
        raise NoAutomation("This window has no size.")
    window = ctypes.c_void_p(user.GetWindowDC(wintypes.HWND(handle)))
    memory = ctypes.c_void_p(gdi.CreateCompatibleDC(window))
    bitmap = ctypes.c_void_p(gdi.CreateCompatibleBitmap(window, width, height))
    try:
        old = ctypes.c_void_p(gdi.SelectObject(memory, bitmap))
        drawn = user.PrintWindow(wintypes.HWND(handle), memory, 2)           # 2: also what the graphics card draws
        gdi.SelectObject(memory, old)
        head = (ctypes.c_uint32 * 10)(40, width, (-height) & 0xFFFFFFFF, 1 | 32 << 16)
        pixels = np.empty((height, width, 4), np.uint8)
        if not drawn or not gdi.GetDIBits(memory, bitmap, 0, height, pixels.ctypes.data_as(ctypes.c_void_p), head, 0):
            raise NoAutomation("Windows gave no picture of this window.")
        return pixels[:, :, :3].copy(), (box.left, box.top)
    finally:
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(memory)
        user.ReleaseDC(wintypes.HWND(handle), window)


def minimised(handle: int) -> bool:
    return bool(ctypes.windll.user32.IsIconic(handle))


def windows() -> list[tuple[int, str]]:
    """Handle and title of each window a person can see, the front one first."""
    user, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        length = user.GetWindowTextLengthW(handle)
        cloaked = ctypes.c_int()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 14, ctypes.byref(cloaked), 4)
        if length and user.IsWindowVisible(handle) and not cloaked.value:
            text = ctypes.create_unicode_buffer(length + 1)
            user.GetWindowTextW(handle, text, length + 1)
            found.append((handle, text.value))
        return True
    user.EnumWindows(each, 0)
    return found
