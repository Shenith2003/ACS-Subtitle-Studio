"""GitHub release access for the current Windows user on this PC."""

import ctypes
import os
from ctypes import wintypes
from functools import cache
from pathlib import Path


_TARGET = "ACS Subtitle Studio/GitHub/Shenith2003/ACS-Subtitle-Studio"
_CREATE_URL = "https://github.com/settings/personal-access-tokens/new?name=ACS+Subtitle+Studio&contents=read"
_GENERIC = 1
_PERSIST_LOCAL_MACHINE = 2
_NOT_FOUND = 1168
_MAX_BLOB_BYTES = 5 * 512


class _Credential(ctypes.Structure):
    """WinCred CREDENTIALW. Only the generic credential fields are populated."""

    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.c_void_p), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


@cache
def _wincred():
    if os.name != "nt":
        raise OSError("Automatic update credentials require Windows Credential Manager.")
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    key = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    pointer = ctypes.POINTER(_Credential)
    api.CredReadW.argtypes = [*key, ctypes.POINTER(pointer)]
    api.CredWriteW.argtypes = [pointer, wintypes.DWORD]
    api.CredDeleteW.argtypes = key
    api.CredFree.argtypes = [ctypes.c_void_p]
    api.CredFree.restype = None
    return api


def read_token() -> str:
    if os.name != "nt":
        return ""
    api = _wincred()
    pointer = ctypes.POINTER(_Credential)()
    if not api.CredReadW(_TARGET, _GENERIC, 0, ctypes.byref(pointer)):
        error = ctypes.get_last_error()
        if error == _NOT_FOUND:
            return ""
        raise ctypes.WinError(error)
    try:
        value = pointer.contents
        data = ctypes.string_at(value.CredentialBlob, value.CredentialBlobSize)
        token = data.decode("utf-16-le", errors="replace")
        return token if _valid(token) else ""
    finally:
        api.CredFree(pointer)


def _valid(token):
    return (bool(token) and token.isascii() and token.isprintable()
            and " " not in token and len(token) * 2 <= _MAX_BLOB_BYTES)


def save_token(token):
    if not _valid(token):
        raise ValueError("Enter a GitHub token without spaces or line breaks.")
    api = _wincred()
    blob = ctypes.create_unicode_buffer(token)
    credential = _Credential(
        Type=_GENERIC, TargetName=_TARGET, UserName="ACS Subtitle Studio",
        CredentialBlobSize=ctypes.sizeof(blob) - ctypes.sizeof(ctypes.c_wchar),
        CredentialBlob=ctypes.addressof(blob), Persist=_PERSIST_LOCAL_MACHINE,
    )
    try:
        if not api.CredWriteW(ctypes.byref(credential), 0):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        ctypes.memset(ctypes.addressof(blob), 0, ctypes.sizeof(blob))


def delete_token():
    if os.name == "nt" and not _wincred().CredDeleteW(_TARGET, _GENERIC, 0):
        error = ctypes.get_last_error()
        if error != _NOT_FOUND:
            raise ctypes.WinError(error)


def prompt_token() -> str:
    """Collect a token in a native dialog outside the editor's web page."""
    import tkinter as tk
    import webbrowser

    result = ""
    window = tk.Tk()
    window.withdraw()
    window.title("ACS Subtitle Studio • GitHub access")
    window.resizable(False, False)
    icon = Path(__file__).resolve().parent / "web" / "studio.ico"
    if icon.is_file():
        window.iconbitmap(str(icon))
    background, ink, accent = "#191c26", "#f4f5fb", "#ff9c79"
    window.configure(bg=background, padx=24, pady=20)
    window.option_add("*Font", "{Segoe UI} 10")

    def label(text, **options):
        tk.Label(window, text=text, bg=background, fg=ink, justify="left", **options).pack(anchor="w")

    def create():
        if not webbrowser.open(_CREATE_URL):
            hint.config(text="Open GitHub Settings and create a fine-grained personal access token.")

    def accept(event=None):
        nonlocal result
        value = entry.get().strip()
        if not _valid(value):
            hint.config(text="Paste the token without spaces or line breaks.")
            entry.focus_set()
            return
        result = value
        window.destroy()

    label("Connect to GitHub updates", font=("Segoe UI", 15, "bold"))
    label("Create a fine-grained token with an expiration date. Grant access only to")
    label("Shenith2003/ACS-Subtitle-Studio", font=("Segoe UI", 10, "bold"))
    label("Set Contents to Read-only. Renew the token here when it expires.")
    tk.Button(window, text="Create token on GitHub", command=create, bg="#2c313f", fg=ink,
              relief="flat", padx=10, pady=4, cursor="hand2").pack(anchor="w", pady=12)
    label("Personal access token")
    entry = tk.Entry(window, show="●", exportselection=False, bg="#11141d", fg=ink,
                     insertbackground=ink, highlightthickness=1, highlightcolor=accent, relief="flat")
    entry.pack(fill="x", ipady=6, pady=(4, 6))
    hint = tk.Label(window, bg=background, fg="#c2c8d6", wraplength=440, justify="left",
                    text="Saved in Windows Credential Manager for your account on this PC.")
    hint.pack(anchor="w")
    tk.Button(window, text="Connect", command=accept, bg=accent, fg="#11141d",
              relief="flat", padx=16, pady=5).pack(side="right", pady=(16, 0))
    tk.Button(window, text="Cancel", command=window.destroy, bg="#2c313f", fg=ink,
              relief="flat", padx=16, pady=5).pack(side="right", padx=8, pady=(16, 0))
    window.bind("<Escape>", lambda event: window.destroy())
    entry.bind("<Return>", accept)
    window.update_idletasks()
    x = max(0, (window.winfo_screenwidth() - window.winfo_reqwidth()) // 2)
    y = max(0, (window.winfo_screenheight() - window.winfo_reqheight()) // 2)
    window.geometry(f"+{x}+{y}")
    window.deiconify()
    window.lift()
    entry.focus_force()
    window.mainloop()
    return result
