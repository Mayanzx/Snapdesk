# Snapdesk

Salve a posição das suas janelas em vários monitores e restaure tudo com um clique, direto do ícone perto do relógio.

[![Baixar](https://img.shields.io/github/v/release/Mayanzx/Snapdesk?label=baixar&style=for-the-badge)](https://github.com/Mayanzx/Snapdesk/releases/latest)
[![Testes](https://github.com/Mayanzx/Snapdesk/actions/workflows/tests.yml/badge.svg)](https://github.com/Mayanzx/Snapdesk/actions/workflows/tests.yml)

## Instalação

Baixe o arquivo do seu sistema na [página de downloads](https://github.com/Mayanzx/Snapdesk/releases/latest). Não precisa instalar Python nem rodar comandos.

### Windows 10/11

1. Baixe `Snapdesk-Setup-x.y.z.exe` e dê dois cliques.
2. Se aparecer **"O Windows protegeu o computador"**, clique em **Mais informações** > **Executar assim mesmo**. Isso acontece porque o app ainda não tem assinatura digital paga.
3. Siga o assistente. Não pede senha de administrador.

Para desinstalar: **Configurações > Aplicativos > Snapdesk > Desinstalar**.

### macOS

1. Baixe o `.dmg`, abra e arraste o **Snapdesk** para **Aplicativos**.
2. Na primeira vez, clique com o botão direito no app > **Abrir** (o app não é assinado pela Apple).
3. Libere o Snapdesk em **Ajustes do Sistema > Privacidade e Segurança > Acessibilidade**. Sem isso ele não consegue mover janelas.

### Linux

1. Baixe o `.tar.gz` e extraia.
2. Dentro da pasta, rode `./install.sh`. O Snapdesk aparece no menu de aplicativos.

Funciona em sessões **X11** (GNOME, KDE, XFCE, Cinnamon...). No **Wayland**, o sistema bloqueia mover janelas de outros apps, então só funciona com apps rodando via XWayland. Para suporte completo, escolha a sessão "Xorg" na tela de login. No GNOME, o ícone precisa da extensão "AppIndicator and KStatusNotifierItem Support".

## Como usar

1. Arrume suas janelas nos monitores do jeito que você gosta.
2. Clique com o botão direito no ícone do Snapdesk perto do relógio (pode estar escondido na setinha `^`) e escolha **Salvar layout atual...**. Dê um nome, como "Trabalho" ou "Jogos".
3. Quando quiser voltar para esse layout, clique no ícone e escolha o nome. O Snapdesk abre os apps que estiverem fechados e coloca cada janela no lugar.

O layout guarda o monitor, a posição e o tamanho de cada janela, se ela estava maximizada ou minimizada e se estava
[fixada por cima](#fixar-uma-janela-por-cima).

### Abas do navegador

No Windows, ao salvar um layout o Snapdesk guarda também as abas abertas em cada janela do Chrome, Edge, Firefox, Brave
e Opera. Ao aplicar, ele abre cada janela com as abas dela e coloca no lugar. Se a janela já estiver aberta com pelo menos
metade das abas, ele aproveita essa janela e abre só as que faltam. Suas outras abas não são fechadas.

Para ler os endereços, o Snapdesk passa rapidamente por todas as abas e volta para a que estava aberta. Por isso as abas
piscam na tela por alguns segundos ao salvar e ao aplicar.

- Janelas popup, sem barra de abas, também são salvas a partir da versão 0.6.1. No Chrome, Edge e Brave elas reabrem
  sem a barra de abas; no Firefox e no Opera, reabrem como uma janela comum.
- Abas de janelas anônimas não são salvas.
- No Opera, só entram as abas do espaço de trabalho (workspace) que está na tela.
- Páginas internas do navegador (configurações, nova aba) não são salvas.
- Sites que pedem login abrem na tela de entrada se a sua sessão tiver expirado.
- Se você usa mais de um perfil no navegador, as abas reabrem no último perfil usado.
- Os endereços ficam só no seu computador, no arquivo de layouts.

Layouts salvos antes da versão 0.5.0 não têm abas: salve de novo com o mesmo nome para incluir.

### Abrir links junto com o layout

Cada layout pode abrir sites no seu navegador padrão (ex.: "Trabalho" abre o e-mail e o Jira). No menu, vá em
**Links do navegador** > nome do layout, cole um link por linha e clique em **Salvar**. Pode escrever só
`mail.google.com`, sem o `https://`.

Quando você aplica o layout, os links abrem como abas. Se o navegador estava fechado, a janela que ele abrir vai
para a posição salva. Salvar o layout de novo por cima mantém os links.

### Fixar uma janela por cima

No menu, vá em **Fixar janela por cima** e clique na janela. Ela fica na frente das outras, mesmo quando você clica
em outro app, e aparece marcada na lista. Para soltar, clique nela de novo. Dá para fixar mais de uma.

A janela continua fixada até você soltar ou fechar ela, mesmo se você sair do Snapdesk.

Ao salvar um layout, o Snapdesk guarda quais janelas estão fixadas. Ao aplicar, ele fixa essas janelas de novo e solta
as que não estavam fixadas quando você salvou. Janelas que não fazem parte do layout ficam como estão. Layouts salvos
antes da versão 0.6.0 não mexem nas janelas fixadas: salve de novo com o mesmo nome para incluir.

Funciona no Windows e no Linux
(X11); no macOS a opção não aparece, porque o sistema não deixa um app fixar janelas de outro. No Linux, se uma janela
não estiver na lista, clique em **Atualizar lista** e abra o menu de novo.

Outras opções do menu: **Excluir layout**, **Abrir pasta dos layouts** e **Iniciar com o Windows** (ou **com o sistema** no Mac/Linux).

Dica: no Windows, arraste o ícone da setinha `^` para a barra de tarefas para deixá-lo sempre visível.

### Atualizações

No Windows, o Snapdesk se atualiza sozinho: ele procura versões novas ao abrir e a cada 6 horas, instala em segundo
plano e reabre em seguida, mantendo seus layouts. Se você estiver usando o Snapdesk, ele espera você terminar. Para
desligar, desmarque **Atualizar automaticamente** no menu. **Procurar atualizações** verifica na hora.

No macOS e no Linux ele avisa quando há versão nova, e a instalação é manual. O mesmo vale no Windows se o Snapdesk
foi instalado para todos os usuários, porque aí a atualização precisa de senha de administrador.

A atualização automática existe a partir da versão 0.3.0. Quem tem uma versão anterior precisa instalar a 0.3.0 à mão.

## Limitações conhecidas

- O app do Claude fica fora dos layouts: a janela dele não é salva, movida nem aberta.
- Apps abertos como administrador não podem ser movidos nem fixados por cima (o Windows bloqueia).
- Apps da Microsoft Store (Calculadora, Configurações etc.) podem não reabrir sozinhos, mas são reposicionados se já estiverem abertos.
- Se um monitor salvo não estiver conectado, as janelas dele vão para o monitor principal.
- A posição é salva relativa ao monitor, então se a resolução mudar o layout se adapta.

## Para desenvolvedores

Requer Python 3.10+.

```sh
pip install -r requirements.txt
python -m snapdesk                     # abre o ícone na bandeja
python -m snapdesk salvar "Trabalho"   # também funciona pelo terminal
python -m snapdesk aplicar "Trabalho"
python -m snapdesk links "Trabalho" mail.google.com jira.empresa.com   # define os links
python -m snapdesk listar | monitores | janelas | excluir "Nome"
python -m unittest discover -s tests -t .
```

Os layouts ficam em `%APPDATA%\Snapdesk\layouts.json` (Windows), `~/Library/Application Support/Snapdesk/` (macOS) ou `~/.config/snapdesk/` (Linux).

### Estrutura

- `snapdesk/core.py`: captura e aplicação do layout, sem depender do sistema.
- `snapdesk/platforms/`: um adaptador por sistema: `windows.py` (API Win32 via `ctypes`), `macos.py` (Acessibilidade via pyobjc) e `linux.py` (X11/EWMH via python-xlib).
- `snapdesk/platforms/browsers.py`: lê as abas dos navegadores no Windows (UI Automation via comtypes).
- `snapdesk/tray.py`: ícone e menu na bandeja.
- `snapdesk/updater.py`: procura, baixa e instala versões novas.
- `installer/snapdesk.iss`: instalador do Windows (Inno Setup).

### Publicar uma nova versão

1. Mude o número em `snapdesk/__init__.py`.
2. Na aba **Actions**, abra o workflow **Release**, clique em **Run workflow** e marque **publicar**.

O GitHub gera o instalador do Windows, o `.dmg` do Mac e o pacote do Linux, e cria a Release. Os apps instalados no Windows recebem a versão nova em até 6 horas.

## Licença

MIT. Veja [LICENSE](LICENSE).
