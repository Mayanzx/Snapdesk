import sys

from .base import Backend


def get_backend() -> Backend:
    if sys.platform == "win32":
        from .windows import WindowsBackend
        return WindowsBackend()
    if sys.platform == "darwin":
        from .macos import MacBackend
        return MacBackend()
    if sys.platform.startswith("linux"):
        from .linux import LinuxX11Backend
        return LinuxX11Backend()
    raise NotImplementedError(f"Sistema '{sys.platform}' não suportado.")
