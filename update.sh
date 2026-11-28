#!/bin/bash
# ==============================================================================
# KERIGMA OS - ATUALIZAÇÃO ONLINE v1.3.0 (SEQUOIA EDITION)
# Dock Flutuante Nativo + Launchpad + Window Tiling + Mission Control + Apps
# Localização no GitHub: update.sh
# ==============================================================================
set -euo pipefail

GITHUB_REPO="rafaelgrulke-sketch/KerigmaOS"
GITHUB_BRANCH="main"
KERIGMA_VERSION="1.3.0"

echo "============================================================"
echo "   KERIGMA OS - ATUALIZAÇÃO ONLINE v${KERIGMA_VERSION} (SEQUOIA)"
echo "============================================================"

if [ "$(id -u)" -ne 0 ]; then
    echo ">>> Solicitando permissão de administrador (sudo)..."
    exec sudo GITHUB_REPO="$GITHUB_REPO" GITHUB_BRANCH="$GITHUB_BRANCH" bash "$0" "$@"
fi

TARGET_USER="${SUDO_USER:-$(logname 2>/dev/null || ls /home | head -n 1)}"
TARGET_UID="$(id -u "$TARGET_USER")"
TARGET_HOME="$(eval echo "~$TARGET_USER")"

if [ -z "$TARGET_USER" ] || [ ! -d "$TARGET_HOME" ]; then
    echo "ERRO: Não foi possível identificar o usuário da sessão gráfica."
    exit 1
fi

run_as_user() {
    sudo -u "$TARGET_USER" \
        env DISPLAY=":0" \
        XDG_RUNTIME_DIR="/run/user/$TARGET_UID" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$TARGET_UID/bus" \
        "$@"
}

export DEBIAN_FRONTEND=noninteractive

echo ">>> [1/8] Limpando Plank antigo e instalando pacotes visuais..."
pkill -u "$TARGET_USER" -x plank 2>/dev/null || true
rm -f /etc/xdg/autostart/plank.desktop "$TARGET_HOME/.config/autostart/plank.desktop"

apt-get update -qq
apt-get install -y -qq \
    ca-certificates \
    curl \
    gnupg \
    papirus-icon-theme \
    fonts-roboto \
    fonts-noto-color-emoji \
    qdbus-qt5 \
    libkf5config-bin \
    kdialog \
    librsvg2-bin \
    kiwix-tools \
    neofetch

apt-get install -y -qq kiwix 2>/dev/null || true

echo ">>> [2/8] Garantindo Brave Browser e Spotify..."
if ! command -v brave-browser >/dev/null 2>&1; then
    curl -fsSLo /usr/share/keyrings/brave-browser-archive-keyring.gpg \
        https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/brave-browser-archive-keyring.gpg] https://brave-browser-apt-release.s3.brave.com/ stable main" \
        > /etc/apt/sources.list.d/brave-browser-release.list
    apt-get update -qq
    apt-get install -y -qq brave-browser || true
fi

if ! command -v spotify >/dev/null 2>&1 && [ ! -f /var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop ]; then
    SPOTIFY_OK=0
    if curl -fsSL https://download.spotify.com/debian/pubkey_C85668DF69375001.gpg \
        | gpg --dearmor --yes -o /usr/share/keyrings/spotify.gpg 2>/dev/null; then
        echo "deb [signed-by=/usr/share/keyrings/spotify.gpg] http://repository.spotify.com stable non-free" \
            > /etc/apt/sources.list.d/spotify.list
        if apt-get update -qq && apt-get install -y -qq spotify-client; then
            SPOTIFY_OK=1
        fi
    fi
    if [ "$SPOTIFY_OK" -eq 0 ]; then
        apt-get install -y -qq flatpak || true
        flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo || true
        flatpak install -y --noninteractive flathub com.spotify.Client || true
    fi
fi

echo ">>> [3/8] Configurando Kerigma IA (Ollama + Gemma) e Wikipédia Offline..."
if ! command -v ollama >/dev/null 2>&1; then
    curl -fsSL https://ollama.com/install.sh | sh || true
fi
systemctl enable --now ollama 2>/dev/null || true

cat > /usr/local/bin/kerigma-ia << 'EOF'
#!/bin/bash
echo "============================================================"
echo "   KERIGMA IA - ASSISTENTE LOCAL OFFLINE (GEMMA)"
echo "============================================================"
if ! command -v ollama >/dev/null 2>&1; then
    echo "Ollama não encontrado. Execute 'kerigma-update'."
    read -p "Pressione ENTER para sair..."
    exit 1
fi
if ! pgrep -x ollama >/dev/null 2>&1; then
    sudo systemctl start ollama 2>/dev/null || (nohup ollama serve >/dev/null 2>&1 & sleep 2)
fi
MODEL=$(ollama list 2>/dev/null | awk 'NR>1 && $1 ~ /^gemma/ {print $1; exit}')
if [ -z "$MODEL" ]; then
    echo ">>> Primeira execução: baixando modelo leve Gemma offline..."
    if ollama pull gemma3n:e2b; then
        MODEL="gemma3n:e2b"
    elif ollama pull gemma3:4b; then
        MODEL="gemma3:4b"
    else
        ollama pull gemma2:2b
        MODEL="gemma2:2b"
    fi
fi
echo ">>> Modelo ativo: $MODEL (digite /bye para sair)"
echo ""
ollama run "$MODEL"
EOF
chmod +x /usr/local/bin/kerigma-ia

cat > /usr/share/applications/kerigma-ia.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Kerigma IA
Comment=Assistente de Inteligência Artificial local e offline
Exec=konsole -e /usr/local/bin/kerigma-ia
Icon=applications-science
Terminal=false
Categories=Utility;Development;
EOF
chmod 644 /usr/share/applications/kerigma-ia.desktop

mkdir -p /opt/kerigma/wikipedia "$TARGET_HOME/Wikipedia"
chown -R "$TARGET_USER:$TARGET_USER" "$TARGET_HOME/Wikipedia"

cat > /usr/local/bin/kerigma-wikipedia << 'EOF'
#!/bin/bash
if command -v kiwix-desktop >/dev/null 2>&1; then
    exec kiwix-desktop
fi
ZIM_FILE=$(find /opt/kerigma/wikipedia "$HOME/Wikipedia" -maxdepth 2 -name "*.zim" 2>/dev/null | head -n 1)
if [ -n "$ZIM_FILE" ]; then
    pkill -x kiwix-serve 2>/dev/null || true
    nohup kiwix-serve --port=8090 "$ZIM_FILE" >/dev/null 2>&1 &
    sleep 1
    xdg-open "http://localhost:8090" >/dev/null 2>&1 &
else
    konsole -e bash -c '
        echo "============================================================"
        echo "   WIKIPÉDIA OFFLINE - KERIGMA OS"
        echo "============================================================"
        echo "Nenhum arquivo .zim encontrado em ~/Wikipedia."
        read -p "Abrir biblioteca Kiwix para baixar a Wikipédia PT-BR? (s/N): " RESP
        if [[ "$RESP" =~ ^[sS]$ ]]; then
            xdg-open "https://library.kiwix.org/#lang=por&q=wikipedia" >/dev/null 2>&1 &
            echo "Salve o arquivo .zim em ~/Wikipedia e abra o app novamente."
        fi
        read -p "Pressione ENTER para fechar..."
    '
fi
EOF
chmod +x /usr/local/bin/kerigma-wikipedia

cat > /usr/share/applications/kerigma-wikipedia.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Wikipédia Offline
Comment=Enciclopédia offline do Kerigma OS via Kiwix
Exec=/usr/local/bin/kerigma-wikipedia
Icon=accessories-dictionary
Terminal=false
Categories=Education;Reference;
EOF
chmod 644 /usr/share/applications/kerigma-wikipedia.desktop

echo ">>> [4/8] Atualizando identidade Kerigma OS e comando kerigma-update..."
cat > /etc/os-release << EOF
PRETTY_NAME="Kerigma OS ${KERIGMA_VERSION} (Sequoia Edition)"
NAME="Kerigma OS"
VERSION_ID="${KERIGMA_VERSION}"
VERSION="${KERIGMA_VERSION} (Sequoia Edition)"
VERSION_CODENAME=bookworm
ID=kerigma
ID_LIKE=debian
HOME_URL="https://github.com/${GITHUB_REPO}"
EOF

echo "${KERIGMA_VERSION}" > /etc/kerigma-version
cat > /etc/kerigma-updater.conf << EOF
GITHUB_REPO="${GITHUB_REPO}"
GITHUB_BRANCH="${GITHUB_BRANCH}"
EOF

cat > /usr/local/bin/kerigma-update << 'EOF'
#!/bin/bash
set -e
source /etc/kerigma-updater.conf
URL="https://raw.githubusercontent.com/${GITHUB_REPO}/${GITHUB_BRANCH:-main}/update.sh"
TMP_SCRIPT="/tmp/kerigma-online-update.sh"
echo ">>> Baixando atualização de: $URL"
curl -fsSL "$URL" -o "$TMP_SCRIPT"
bash -n "$TMP_SCRIPT"
chmod +x "$TMP_SCRIPT"
exec bash "$TMP_SCRIPT"
EOF
chmod +x /usr/local/bin/kerigma-update

cat > /usr/share/applications/kerigma-updater.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Atualizar Kerigma OS
Comment=Baixa e aplica a atualização mais recente do Kerigma OS online
Exec=konsole -e bash -c "kerigma-update; echo ''; read -p 'Pressione ENTER para fechar...'"
Icon=system-software-update
Terminal=false
Categories=System;Settings;
EOF
chmod 644 /usr/share/applications/kerigma-updater.desktop

echo ">>> [5/8] Gerando papel de parede Kerigma Sequoia (1920x1080)..."
WALL_DIR="/usr/share/wallpapers/KerigmaOS"
mkdir -p "$WALL_DIR"
cat > "$WALL_DIR/kerigma-sequoia.svg" << 'EOF'
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="sky" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#07131d"/>
      <stop offset="45%" stop-color="#0e2a38"/>
      <stop offset="80%" stop-color="#1b3b4b"/>
      <stop offset="100%" stop-color="#0b1622"/>
    </linearGradient>
    <radialGradient id="sunGlow" cx="50%" cy="38%" r="48%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.32"/>
      <stop offset="55%" stop-color="#6366f1" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#07131d" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ridge1" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#134e4a" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="#0f172a" stop-opacity="0.90"/>
    </linearGradient>
    <linearGradient id="ridge2" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#0f2937" stop-opacity="0.88"/>
      <stop offset="50%" stop-color="#1e1b4b" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#091521" stop-opacity="0.95"/>
    </linearGradient>
  </defs>
  <rect width="1920" height="1080" fill="url(#sky)"/>
  <rect width="1920" height="1080" fill="url(#sunGlow)"/>
  <path d="M0,690 C280,580 560,720 920,620 C1280,520 1600,660 1920,570 L1920,1080 L0,1080 Z" fill="url(#ridge1)"/>
  <path d="M0,790 C360,700 680,860 1120,750 C1480,660 1720,770 1920,710 L1920,1080 L0,1080 Z" fill="url(#ridge2)"/>
  <path d="M0,910 C480,850 940,980 1440,890 C1680,845 1820,880 1920,860 L1920,1080 L0,1080 Z" fill="#060c14" fill-opacity="0.92"/>
  <text x="960" y="455" text-anchor="middle" fill="#f8fafc" fill-opacity="0.92" font-family="Roboto, sans-serif" font-size="68" font-weight="300" letter-spacing="16">KERIGMA OS</text>
  <text x="960" y="498" text-anchor="middle" fill="#94a3b8" fill-opacity="0.70" font-family="Roboto, sans-serif" font-size="16" letter-spacing="9">SEQUOIA EDITION</text>
</svg>
EOF
rsvg-convert -w 1920 -h 1080 "$WALL_DIR/kerigma-sequoia.svg" -o "$WALL_DIR/kerigma-sequoia.png"
chmod 644 "$WALL_DIR/kerigma-sequoia.png" "$WALL_DIR/kerigma-sequoia.svg"

echo ">>> [6/8] Aplicando Tema Escuro, Botões macOS, Window Tiling e Efeitos KWin..."
if command -v lookandfeeltool >/dev/null 2>&1; then
    run_as_user lookandfeeltool -a org.kde.breezedark.desktop || true
fi

run_as_user kwriteconfig5 --file kdeglobals --group Icons --key Theme "Papirus-Dark"
run_as_user kwriteconfig5 --file kdeglobals --group General --key font "Roboto,10,-1,5,50,0,0,0,0,0"
run_as_user kwriteconfig5 --file kdeglobals --group General --key menuFont "Roboto,10,-1,5,50,0,0,0,0,0"
run_as_user kwriteconfig5 --file kdeglobals --group WM --key activeFont "Roboto,10,-1,5,75,0,0,0,0,0"

# Botões estilo macOS à esquerda + Efeitos (Blur, Magic Lamp, Mission Control/Overview)
run_as_user kwriteconfig5 --file kwinrc --group Compositing --key Enabled true
run_as_user kwriteconfig5 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnLeft "XIA"
run_as_user kwriteconfig5 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnRight ""
run_as_user kwriteconfig5 --file kwinrc --group org.kde.kdecoration2 --key BorderSize "None"
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key blurEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key contrastEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key magiclampEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key overviewEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key slidingpopupsEnabled true

# Window Tiling estilo macOS Sequoia (com margem de 8px entre janelas) + Canto Ativo Mission Control
run_as_user kwriteconfig5 --file kwinrc --group Tiling --key padding 8
run_as_user kwriteconfig5 --file kwinrc --group Windows --key ElectricBorderTiling true
run_as_user kwriteconfig5 --file kwinrc --group ElectricBorders --key TopLeft "Overview"

# Spotlight (KRunner) centralizado
run_as_user kwriteconfig5 --file krunnerrc --group General --key FreeFloating true

echo ">>> [7/8] Detectando atalho do Spotify para o Dock..."
SPOTIFY_DESKTOP="applications:spotify.desktop"
if [ ! -f /usr/share/applications/spotify.desktop ] && [ -f /var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop ]; then
    SPOTIFY_DESKTOP="applications:com.spotify.Client.desktop"
fi

echo ">>> [8/8] Construindo Barra Superior + Dock Flutuante Nativo estilo Sequoia..."
QDBUS_BIN="$(command -v qdbus-qt5 || command -v qdbus || true)"
if [ -n "$QDBUS_BIN" ] && pgrep -u "$TARGET_USER" plasmashell >/dev/null 2>&1; then
    PLASMA_JS="
var allPanels = panels();
for (var i = 0; i < allPanels.length; i++) {
    allPanels[i].remove();
}

// 1. BARRA SUPERIOR (ESTILO MACOS SEQUOIA)
var topBar = new Panel;
topBar.location = 'top';
topBar.height = 28;
topBar.alignment = 'center';
topBar.hiding = 'none';

var menu = topBar.addWidget('org.kde.plasma.kickoff');
menu.currentConfigGroup = ['General'];
menu.writeConfig('icon', 'start-here-kde');
menu.writeConfig('alphaSort', true);

topBar.addWidget('org.kde.plasma.appmenu');
topBar.addWidget('org.kde.plasma.panelspacer');
topBar.addWidget('org.kde.plasma.systemtray');

var clock = topBar.addWidget('org.kde.plasma.digitalclock');
clock.currentConfigGroup = ['Appearance'];
clock.writeConfig('showDate', true);
clock.writeConfig('dateFormat', 'shortDate');
clock.writeConfig('use24hFormat', 2);

// 2. DOCK FLUTUANTE INFERIOR NATIVO (ESTILO MACOS SEQUOIA)
var dock = new Panel;
dock.location = 'bottom';
dock.alignment = 'center';
dock.height = 56;
dock.floating = true;
dock.hiding = 'none';
var screenW = screenGeometry(0).width;
dock.minimumLength = 420;
dock.maximumLength = Math.round(screenW * 0.85);

// Launchpad (Grade de aplicativos em tela cheia)
var launchpad = dock.addWidget('org.kde.plasma.kickerdash');
launchpad.currentConfigGroup = ['General'];
launchpad.writeConfig('icon', 'view-app-grid-symbolic');

// Ícones principais fixados no Dock
var tasks = dock.addWidget('org.kde.plasma.icontasks');
tasks.currentConfigGroup = ['General'];
tasks.writeConfig('launchers', [
    'applications:org.kde.dolphin.desktop',
    'applications:brave-browser.desktop',
    '${SPOTIFY_DESKTOP}',
    'applications:kerigma-ia.desktop',
    'applications:kerigma-wikipedia.desktop',
    'applications:org.kde.konsole.desktop',
    'applications:systemsettings.desktop',
    'applications:kerigma-updater.desktop'
]);
tasks.writeConfig('indicateAudioStreams', true);
tasks.writeConfig('iconSpacing', 1);

// Lixeira no canto direito do Dock
dock.addWidget('org.kde.plasma.trash');

// 3. PAPEL DE PAREDE KERIGMA SEQUOIA
var allDesktops = desktops();
for (var j = 0; j < allDesktops.length; j++) {
    var d = allDesktops[j];
    d.wallpaperPlugin = 'org.kde.image';
    d.currentConfigGroup = ['Wallpaper', 'org.kde.image', 'General'];
    d.writeConfig('Image', 'file:///usr/share/wallpapers/KerigmaOS/kerigma-sequoia.png');
}
"
    run_as_user "$QDBUS_BIN" org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript "$PLASMA_JS"
    run_as_user "$QDBUS_BIN" org.kde.KWin /KWin reconfigure || true
fi

echo "============================================================"
echo "   KERIGMA OS v${KERIGMA_VERSION} (SEQUOIA) APLICADO COM SUCESSO!"
echo "   Atalhos:"
echo "   - Alt + Espaço : Busca Spotlight"
echo "   - Canto Sup. Esquerdo / Super + W : Mission Control"
echo "   - Super + T / Super + Setas : Window Tiling (Sequoia)"
echo "============================================================"
