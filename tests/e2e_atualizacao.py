"""Teste de ponta a ponta da atualização no Windows (só no GitHub Actions).

Gera dois instaladores de verdade, instala o antigo, publica o novo num servidor
local e confere se o app se atualiza e reabre sozinho. Altera os arquivos do
repositório e instala o app: não rode na sua máquina.
"""

import functools
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD, NEW = "0.0.1", "0.0.2"
BASE = "http://127.0.0.1:8765/"
ISCC = r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
APP = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Snapdesk" / "Snapdesk.exe"
CONFIG = Path(os.environ["APPDATA"]) / "Snapdesk"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F4C2B1E-5D3A-4E7B-9C61-4A2D7E0B5C93}_is1"


def build(version: str) -> Path:
    init = ROOT / "snapdesk" / "__init__.py"
    init.write_text(re.sub(r'__version__ = ".*"', f'__version__ = "{version}"', init.read_text("utf-8")), "utf-8")
    subprocess.run(["pyinstaller", "--noconfirm", "--windowed", "--onedir", "--name", "Snapdesk", "--icon",
                    "build/icons/snapdesk.ico", "--hidden-import", "pystray._win32", "Snapdesk.pyw"],
                   cwd=ROOT, check=True)
    subprocess.run([ISCC, "/Q", f"/DAppVersion={version}", r"installer\snapdesk.iss"], cwd=ROOT, check=True)
    return ROOT / "dist" / f"Snapdesk-Setup-{version}.exe"


def reg(key: str, name: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def pids() -> list[str]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Snapdesk.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return re.findall(r'"Snapdesk\.exe","(\d+)"', out)


def main() -> None:
    src = ROOT / "snapdesk" / "updater.py"
    text = src.read_text("utf-8")
    text = re.sub(r'(?m)^MANIFEST_URL = .*$', f'MANIFEST_URL = "{BASE}latest.json"', text)
    text = re.sub(r'(?m)^DOWNLOAD_PREFIX = .*$', f'DOWNLOAD_PREFIX = "{BASE}"', text)
    src.write_text(text, "utf-8")
    subprocess.run([sys.executable, "-m", "snapdesk.icon", "build/icons"], cwd=ROOT, check=True)
    old, new = build(OLD), build(NEW)

    # Mesmo gerador usado na Release de verdade, só com os endereços trocados.
    old_copy = old.rename(ROOT / old.name)
    subprocess.run([sys.executable, "packaging/manifest.py", NEW, "dist"], cwd=ROOT, check=True)
    manifest = ROOT / "dist" / "latest.json"
    data = json.loads(manifest.read_text("utf-8"))
    for asset in data["assets"]:
        asset["browser_download_url"] = BASE + asset["name"]
    manifest.write_text(json.dumps(data), "utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "dist"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    subprocess.run([str(old_copy), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/CURRENTUSER", "/TASKS=startup"], check=True)
    assert reg(UNINSTALL, "DisplayVersion") == OLD and reg(RUN_KEY, "Snapdesk")
    # O usuário desligou "Iniciar com o Windows" depois de instalar: a atualização não pode religar.
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.DeleteValue(k, "Snapdesk")
    CONFIG.mkdir(parents=True, exist_ok=True)
    layouts = CONFIG / "layouts.json"
    layouts.write_text("{}")

    app = subprocess.Popen([str(APP)])
    state = CONFIG / "update.json"
    deadline = time.time() + 180
    done = False
    while time.time() < deadline and not done:
        time.sleep(2)
        data = json.loads(state.read_text()) if state.exists() else {}
        # "pending" só vira false quando o app reaberto lê o resultado.
        done = data.get("attempt") == NEW and data.get("pending") is False
    print("estado:", state.read_text() if state.exists() else "sem update.json")
    print("versão instalada:", reg(UNINSTALL, "DisplayVersion"), "processos:", pids(), "antigo:", app.pid)
    assert done, "o app não reabriu depois da atualização"
    assert reg(UNINSTALL, "DisplayVersion") == NEW
    assert app.poll() is not None, "a versão antiga continuou aberta"
    time.sleep(10)  # dá tempo de aparecer um laço de reinstalação
    running = pids()
    assert len(running) == 1 and str(app.pid) not in running, running
    assert reg(RUN_KEY, "Snapdesk") is None, "a atualização religou o Iniciar com o Windows"
    assert layouts.read_text() == "{}"
    print("Atualização automática OK")
    subprocess.run(["taskkill", "/F", "/IM", "Snapdesk.exe"], check=False)


if __name__ == "__main__":
    main()
