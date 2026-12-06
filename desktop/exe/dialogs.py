"""Windows 原生文件对话框（comdlg32 / shell32），给桌面壳的 js_api 用。

不直接用 pywebview 的 window.create_file_dialog：那个函数在 js_api 的后台线程里
当场 ShowDialog，跨线程弹模态框在部分机器上会抛 InvalidOperationException，
或者把 WebView 的消息循环顶住。这里自己控线程，按 STA 初始化 COM。

非 Windows 上全部返回空，调用方按"用户取消"处理。
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

_AVAILABLE = sys.platform == "win32"

OFN_READONLY = 0x00000001
OFN_OVERWRITEPROMPT = 0x00000002
OFN_HIDEREADONLY = 0x00000004
OFN_NOCHANGEDIR = 0x00000008
OFN_PATHMUSTEXIST = 0x00000800
OFN_FILEMUSTEXIST = 0x00001000
OFN_ALLOWMULTISELECT = 0x00000200
OFN_EXPLORER = 0x00080000

BIF_RETURNONLYFSDIRS = 0x00000001
BIF_EDITBOX = 0x00000010
BIF_NEWDIALOGSTYLE = 0x00000040

_COINIT_APARTMENTTHREADED = 0x2
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106 已是有线程模型的 apartment

if _AVAILABLE:
    _comdlg32 = ctypes.WinDLL("comdlg32")
    _shell32 = ctypes.WinDLL("shell32")
    _ole32 = ctypes.WinDLL("ole32")


class _OpenFileName(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD),
    ]


class _BrowseInfo(ctypes.Structure):
    _fields_ = [
        ("hwndOwner", wintypes.HWND),
        ("pidlRoot", ctypes.c_void_p),
        ("pszDisplayName", wintypes.LPWSTR),
        ("lpszTitle", wintypes.LPCWSTR),
        ("ulFlags", wintypes.UINT),
        ("lpfn", ctypes.c_void_p),
        ("lParam", wintypes.LPARAM),
        ("iImage", ctypes.c_int),
    ]


if _AVAILABLE:
    _comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(_OpenFileName)]
    _comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
    _comdlg32.GetSaveFileNameW.argtypes = [ctypes.POINTER(_OpenFileName)]
    _comdlg32.GetSaveFileNameW.restype = wintypes.BOOL
    _shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(_BrowseInfo)]
    _shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    _shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    _shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    _ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _ole32.CoInitializeEx.restype = ctypes.c_long
    _ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _ole32.CoTaskMemFree.restype = None


def available() -> bool:
    return _AVAILABLE


def _com_init() -> bool:
    """进入 STA；返回是否需要配对 CoUninitialize（S_FALSE 也要配对）。

    已经是 MTA（RPC_E_CHANGED_MODE）时照常弹框，只是不配对。
    """
    if not _AVAILABLE:
        return False
    hr = _ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    return hr in (0, 1)


def _com_uninit(owned: bool) -> None:
    if owned:
        _ole32.CoUninitialize()


def _as_filter(file_types) -> str:
    """[('体系文件 (*.json)', '*.json'), ...] → comdlg32 的双 NUL 过滤串。"""
    parts: list[str] = []
    for label, pattern in file_types or ():
        parts.append(str(label))
        parts.append(str(pattern))
    if not parts:
        parts = ["所有文件 (*.*)", "*.*"]
    return "\x00".join(parts) + "\x00\x00"


def _split_multi(raw: str) -> list[str]:
    """多选返回 '目录\\0文件1\\0文件2\\0\\0'；单选返回完整路径。"""
    parts = [p for p in raw.split("\x00") if p]
    if not parts:
        return []
    if len(parts) == 1:
        return parts
    folder = parts[0]
    return [os.path.join(folder, name) for name in parts[1:] if name]


def pick_open_files(title: str, initial_dir: str = "", multiple: bool = True,
                    file_types=()) -> list[str]:
    if not _AVAILABLE:
        return []
    owned = _com_init()
    try:
        size = 32768 if multiple else 1024
        buf = ctypes.create_unicode_buffer(size)
        flags = OFN_EXPLORER | OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY
        if multiple:
            flags |= OFN_ALLOWMULTISELECT
        ofn = _OpenFileName()
        ofn.lStructSize = ctypes.sizeof(_OpenFileName)
        ofn.lpstrFilter = _as_filter(file_types)
        ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
        ofn.nMaxFile = size
        ofn.lpstrInitialDir = initial_dir or None
        ofn.lpstrTitle = title
        ofn.Flags = flags
        if not _comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
            return []
        if not multiple:
            return [buf.value] if buf.value else []
        # 多选返回值是 NUL 分隔串，必须按整块缓冲读，不能 buf.value（会在第一个 NUL 断掉）
        return _split_multi(ctypes.wstring_at(ctypes.addressof(buf), size))
    finally:
        _com_uninit(owned)


def pick_save_file(title: str, initial_dir: str = "", default_name: str = "",
                   file_types=()) -> str | None:
    if not _AVAILABLE:
        return None
    owned = _com_init()
    try:
        size = 1024
        buf = ctypes.create_unicode_buffer(size)
        if default_name:
            buf.value = default_name
        ofn = _OpenFileName()
        ofn.lStructSize = ctypes.sizeof(_OpenFileName)
        ofn.lpstrFilter = _as_filter(file_types)
        ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
        ofn.nMaxFile = size
        ofn.lpstrInitialDir = initial_dir or None
        ofn.lpstrTitle = title
        ofn.lpstrDefExt = "json"
        ofn.Flags = OFN_EXPLORER | OFN_OVERWRITEPROMPT | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR
        if not _comdlg32.GetSaveFileNameW(ctypes.byref(ofn)):
            return None
        # 必须用 buf.value：wstring_at(addr, size) 会读满 size 个 wchar，
        # 路径后面的 0 全带回来，Path() 直接报 embedded null character。
        return buf.value or None
    finally:
        _com_uninit(owned)


def pick_folder(title: str, initial_dir: str = "") -> str | None:
    if not _AVAILABLE:
        return None
    owned = _com_init()
    try:
        display = ctypes.create_unicode_buffer(260)
        bi = _BrowseInfo()
        bi.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
        bi.lpszTitle = title
        bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
        pidl = _shell32.SHBrowseForFolderW(ctypes.byref(bi))
        if not pidl:
            return None
        try:
            out = ctypes.create_unicode_buffer(1024)
            if not _shell32.SHGetPathFromIDListW(pidl, out):
                return None
            return out.value or None
        finally:
            _ole32.CoTaskMemFree(pidl)
    finally:
        _com_uninit(owned)
