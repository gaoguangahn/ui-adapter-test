"""Save a local credential using the current Windows user's DPAPI profile."""
import ctypes
from ctypes import wintypes
from pathlib import Path

from .files import atomic_write_bytes


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _protect(value: bytes, encrypt: bool) -> bytes:
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL
    operation = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    operation.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    operation.restype = wintypes.BOOL
    buffer = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    source = Blob(len(value), buffer)
    result = Blob()
    try:
        if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(buffer, 0, len(value))
        if result.data:
            kernel.LocalFree(ctypes.cast(result.data, wintypes.HLOCAL))


class SavedCredential:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> str:
        if not self.path.exists():
            return ""
        return _protect(self.path.read_bytes(), False).decode("utf-8")

    def save(self, key: str) -> None:
        if key:
            atomic_write_bytes(self.path, _protect(key.encode("utf-8"), True))
        else:
            self.path.unlink(missing_ok=True)
