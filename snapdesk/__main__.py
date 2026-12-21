"""Linha de comando do Snapdesk.

Uso:
    python -m snapdesk                  (abre o ícone na bandeja)
    python -m snapdesk monitores
    python -m snapdesk janelas
    python -m snapdesk salvar "Trabalho"
    python -m snapdesk aplicar "Trabalho"
    python -m snapdesk listar
    python -m snapdesk links "Trabalho" mail.google.com jira.empresa.com
    python -m snapdesk excluir "Trabalho"
"""

from __future__ import annotations

import argparse
import os
import sys

from . import core
from .platforms import get_backend
from .storage import LayoutStore


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="snapdesk", description="Salve e restaure layouts de janelas.")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("bandeja", help="abre o ícone na bandeja (padrão)")
    sub.add_parser("monitores", help="mostra os monitores detectados")
    sub.add_parser("janelas", help="mostra as janelas que seriam salvas")
    s = sub.add_parser("salvar", help="salva o layout atual")
    s.add_argument("nome")
    a = sub.add_parser("aplicar", help="aplica um layout salvo")
    a.add_argument("nome")
    a.add_argument("--nao-abrir", action="store_true", help="não abre apps que estiverem fechados")
    sub.add_parser("listar", help="lista os layouts salvos")
    lk = sub.add_parser("links", help="mostra ou define os links que abrem com o layout")
    lk.add_argument("nome")
    lk.add_argument("urls", nargs="*", help="novos links (substituem os atuais); use --limpar para remover")
    lk.add_argument("--limpar", action="store_true")
    d = sub.add_parser("excluir", help="exclui um layout")
    d.add_argument("nome")
    args = p.parse_args(argv)

    if args.cmd in (None, "bandeja"):
        from .tray import main as tray_main
        tray_main()
        return 0

    store = LayoutStore()

    if args.cmd == "listar":
        names = store.names()
        print("\n".join(names) if names else "Nenhum layout salvo ainda.")
        print(f"\n(arquivo: {store.path})")
        return 0
    if args.cmd == "links":
        layout = store.get(args.nome)
        if not layout:
            print(f"Layout '{args.nome}' não encontrado.")
            return 1
        if args.urls or args.limpar:
            layout.urls = [] if args.limpar else core.parse_urls(" ".join(args.urls))
            store.save(layout)
        print("\n".join(layout.urls) if layout.urls else "Nenhum link neste layout.")
        return 0
    if args.cmd == "excluir":
        print("Excluído." if store.delete(args.nome) else "Layout não encontrado.")
        return 0

    backend = get_backend()

    if args.cmd == "monitores":
        for m in backend.monitors():
            r = m.rect
            print(f"{m.id}  {r.width}x{r.height} em ({r.left},{r.top}){'  [principal]' if m.primary else ''}")
    elif args.cmd == "janelas":
        mons = backend.monitors()
        for w in backend.windows():
            m = core.monitor_for(w.rect, mons)
            print(f"[{m.id}] {w.state:9} {os.path.basename(w.exe):25} {w.title[:60]}")
    elif args.cmd == "salvar":
        layout = core.capture(backend, args.nome)
        store.save(layout)
        print(f"Layout '{args.nome}' salvo com {len(layout.windows)} janelas "
              f"({sum(len(w.tabs) for w in layout.windows)} abas) em {len(layout.monitors)} monitores.")
    elif args.cmd == "aplicar":
        layout = store.get(args.nome)
        if not layout:
            print(f"Layout '{args.nome}' não encontrado. Use 'listar' para ver os disponíveis.")
            return 1
        print(f"Aplicando '{args.nome}'...")
        core.apply(backend, layout, launch_missing=not args.nao_abrir)
        print("Pronto.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
