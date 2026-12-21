"""Procura versões novas nas Releases do GitHub e instala sozinho no Windows.

No macOS e no Linux só avisa: lá a instalação continua manual (no Mac, trocar o
app sem assinatura da Apple faz o sistema pedir a permissão de Acessibilidade de novo).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .storage import config_dir

# Arquivo gerado por packaging/manifest.py e publicado junto com cada Release. Vem do
# endereço de downloads, que não tem o limite de 60 consultas por hora (por IP) da API.
MANIFEST_URL = "https://github.com/Mayanzx/Snapdesk/releases/latest/download/latest.json"
# Reserva para uma Release que não tenha o latest.json; o formato é o mesmo.
API_URL = "https://api.github.com/repos/Mayanzx/Snapdesk/releases/latest"
DOWNLOAD_PREFIX = "https://github.com/Mayanzx/Snapdesk/releases/download/"
RELEASES_PAGE = "https://github.com/Mayanzx/Snapdesk/releases/latest"

CHECK_EVERY = 6 * 3600  # segundos entre verificações
RETRY_CHECK = 30 * 60  # se a verificação falhar (sem internet, por exemplo)
RETRY_AFTER = 24 * 3600  # se a instalação falhar, espera antes de tentar a mesma versão


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Update:
    version: str
    url: str
    sha256: str


def parse_version(text: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    if not m:
        return None
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:  # 0.3 e 0.3.0 são a mesma versão
        parts.pop()
    return tuple(parts)


def is_newer(candidate: str, current: str = __version__) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return a is not None and b is not None and a > b


def _asset_suffix() -> str:
    if sys.platform == "win32":
        return ".exe"
    return ".dmg" if sys.platform == "darwin" else ".tar.gz"


def pick_update(release: dict, current: str = __version__, suffix: str | None = None) -> Update | None:
    """Escolhe o arquivo deste sistema, se a Release for mais nova que a versão atual."""
    tag = release.get("tag_name", "")
    if not is_newer(tag, current):
        return None
    suffix = suffix or _asset_suffix()
    for asset in release.get("assets", []):
        url = asset.get("browser_download_url", "")
        algo, _, digest = (asset.get("digest") or "").partition(":")
        if (asset.get("name", "").endswith(suffix) and url.lower().startswith(DOWNLOAD_PREFIX.lower())
                and algo == "sha256" and digest):
            return Update(tag.lstrip("v"), url, digest.lower())
    return None  # a Release pode ainda estar recebendo os arquivos


def _open(url: str, timeout: float):
    ctx = ssl.create_default_context()
    try:
        # O app empacotado no Mac/Linux não encontra os certificados do sistema.
        import certifi
        ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    req = urllib.request.Request(url, headers={"User-Agent": "Snapdesk"})
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


def _get_json(url: str) -> dict:
    with _open(url, 20) as r:
        return json.load(r)


def check() -> Update | None:
    try:
        try:
            release = _get_json(MANIFEST_URL)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            release = _get_json(API_URL)
        return pick_update(release)
    except (OSError, ValueError) as e:
        raise UpdateError(f"não consegui consultar as versões agora. Tente de novo mais tarde. ({e})") from e


def download(update: Update) -> Path:
    """Baixa o instalador e confere o SHA-256 publicado pelo GitHub."""
    folder = Path(tempfile.mkdtemp(prefix="snapdesk-update-"))
    target = folder / f"Snapdesk-Setup-{update.version}.exe"
    digest = hashlib.sha256()
    try:
        with _open(update.url, 60) as r, open(target, "wb") as f:
            while chunk := r.read(1 << 16):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != update.sha256:
            raise UpdateError("o arquivo baixado veio corrompido")
    except (OSError, UpdateError) as e:
        target.unlink(missing_ok=True)
        folder.rmdir()
        raise e if isinstance(e, UpdateError) else UpdateError(f"o download falhou: {e}") from e
    return target


def can_install() -> bool:
    """Só instala sozinho se der para fazer isso sem pedir senha de administrador."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    try:
        with tempfile.TemporaryFile(dir=Path(sys.executable).parent):
            return True
    except OSError:
        return False


def install_command(installer: Path, app_dir: Path) -> list[str]:
    # /SNAPDESKUPDATE é nosso (ver installer/snapdesk.iss): reabre o app no fim
    # e não mexe na opção "Iniciar com o Windows".
    return [str(installer), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER",
            "/FORCECLOSEAPPLICATIONS", "/NORESTARTAPPLICATIONS", "/SNAPDESKUPDATE=1", f"/DIR={app_dir}"]


def start_installer(installer: Path) -> None:
    # Sem as variáveis do PyInstaller, para o app novo não achar que é filho do antigo.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("_PYI")}
    try:
        subprocess.Popen(install_command(installer, Path(sys.executable).parent),
                         env=env, cwd=tempfile.gettempdir(), close_fds=True)
    except OSError as e:
        raise UpdateError(f"não consegui abrir o instalador: {e}") from e


def clean_downloads() -> None:
    """Apaga instaladores de atualizações anteriores."""
    for folder in Path(tempfile.gettempdir()).glob("snapdesk-update-*"):
        try:
            for f in folder.iterdir():
                f.unlink()
            folder.rmdir()
        except OSError:
            pass  # o instalador ainda pode estar fechando; fica para a próxima


class UpdateState:
    """Preferência do usuário e última tentativa, em update.json."""

    def __init__(self, path: Path | None = None):
        self.path = path or config_dir() / "update.json"

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _set(self, **values) -> None:
        data = {**self._read(), **values}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def auto(self) -> bool:
        return self._read().get("auto", True) is not False

    @auto.setter
    def auto(self, value: bool) -> None:
        self._set(auto=value)

    def record_attempt(self, version: str) -> None:
        self._set(attempt=version, attempt_at=time.time(), pending=True)

    def should_try(self, version: str) -> bool:
        """Evita ficar reiniciando sem parar se uma instalação falhar."""
        data = self._read()
        if data.get("attempt") != version:
            return True
        return abs(time.time() - data.get("attempt_at", 0)) >= RETRY_AFTER

    def take_result(self, current: str = __version__) -> tuple[str, bool] | None:
        """Depois de reabrir: (versão, deu certo?) da última tentativa, uma vez só."""
        data = self._read()
        version = data.get("attempt")
        if not version or not data.get("pending"):
            return None
        self._set(pending=False)
        return version, not is_newer(version, current)

    def first_notice(self, version: str) -> bool:
        """True só na primeira vez que avisamos sobre esta versão."""
        if self._read().get("notified") == version:
            return False
        self._set(notified=version)
        return True
