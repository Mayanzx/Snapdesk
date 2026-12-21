"""Gera o latest.json, que o app consulta para saber se há versão nova.

Uso: python packaging/manifest.py 0.4.1 pasta-com-os-instaladores
"""

import hashlib
import json
import sys
from pathlib import Path

DOWNLOADS = "https://github.com/Mayanzx/Snapdesk/releases/download"
SUFFIXES = (".exe", ".dmg", ".tar.gz")


def build(version: str, folder: Path) -> dict:
    files = sorted(f for f in folder.iterdir() if f.is_file() and f.name.endswith(SUFFIXES))
    if not files:
        raise SystemExit(f"nenhum instalador em {folder}")
    return {
        "tag_name": f"v{version}",
        "assets": [{
            "name": f.name,
            "browser_download_url": f"{DOWNLOADS}/v{version}/{f.name}",
            "digest": "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest(),
        } for f in files],
    }


if __name__ == "__main__":
    out = Path(sys.argv[2])
    (out / "latest.json").write_text(json.dumps(build(sys.argv[1], out), indent=2), encoding="utf-8")
