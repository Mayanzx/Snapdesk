# Snapdesk

Salve a posição das suas janelas em vários monitores e restaure tudo com um clique.

> Funciona em Windows, macOS e Linux (X11), com ícone na bandeja.

## Requisitos

- Python 3.10+
- `pip install -r requirements.txt` (instala só o que o seu sistema precisa)

| Sistema | Situação |
|---|---|
| Windows 10/11 | Completo |
| macOS | Precisa liberar o app em Ajustes do Sistema > Privacidade e Segurança > Acessibilidade |
| Linux (X11) | Completo na maioria dos ambientes (GNOME, KDE, XFCE, Cinnamon...) |
| Linux (Wayland) | Limitado: só move janelas de apps rodando via XWayland. Use a sessão "Xorg" na tela de login |

No GNOME, o ícone na bandeja precisa da extensão "AppIndicator and KStatusNotifierItem Support".

## Uso pelo ícone na bandeja

Dê dois cliques em `Snapdesk.pyw` no Windows, ou rode `python -m snapdesk` em qualquer sistema. Um ícone aparece perto do relógio
(pode estar escondido na setinha `^`). Clique com o botão direito nele:

- **Nome do layout**: aplica o layout com um clique.
- **Salvar layout atual...**: pede um nome e salva como suas janelas estão agora.
- **Excluir layout**, **Abrir pasta dos layouts**.
- **Iniciar com o Windows** (ou **com o sistema** no Mac/Linux): liga/desliga abrir o app no login.

## Uso pelo terminal

Abra o terminal (PowerShell) dentro desta pasta e rode:

```powershell
python -m snapdesk monitores          # mostra os monitores detectados
python -m snapdesk janelas            # mostra as janelas que seriam salvas
python -m snapdesk salvar "Trabalho"  # salva o layout atual
python -m snapdesk aplicar "Trabalho" # restaura (abre os apps que estiverem fechados)
python -m snapdesk listar
python -m snapdesk excluir "Trabalho"
```

Teste sugerido: arrume suas janelas, salve, bagunce tudo (e feche um ou dois apps), aplique.

Os layouts ficam em `%APPDATA%\Snapdesk\layouts.json` (Windows), `~/Library/Application Support/Snapdesk/` (macOS) ou `~/.config/snapdesk/` (Linux).

## Testes automáticos

```powershell
python -m unittest discover -s tests -t .
```

## Limitações conhecidas

- Apps abertos como administrador não podem ser movidos (o Windows bloqueia), a menos que o Snapdesk também rode como administrador.
- Apps da Microsoft Store (Calculadora, Configurações etc.) podem não reabrir sozinhos, mas são reposicionados se já estiverem abertos.
- Se um monitor salvo não estiver conectado, as janelas dele vão para o monitor principal.

## Como funciona

- `snapdesk/core.py`: captura e aplicação do layout, sem depender do sistema.
- `snapdesk/platforms/`: um adaptador por sistema: `windows.py` (API Win32 via `ctypes`), `macos.py` (API de Acessibilidade via pyobjc) e `linux.py` (X11/EWMH via python-xlib).
- A posição de cada janela é salva **relativa ao monitor** (em porcentagem), então se a resolução mudar o layout se adapta.

## Licença

MIT. Veja [LICENSE](LICENSE).
