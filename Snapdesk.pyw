# Abre o Snapdesk na bandeja sem janela de terminal (dê dois cliques).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from snapdesk.tray import main  # noqa: E402

main()
