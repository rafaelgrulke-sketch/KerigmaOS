#!/bin/bash
# ==============================================================================
# KERIGMA OS - ATUALIZAÇÃO ONLINE v1.3.1 (SEQUOIA EDITION)
# Correção GPG Spotify + Dock Flutuante Sequoia + Tiling + Mission Control + Apps
# Localização no GitHub: update.sh
# ==============================================================================
set -euo pipefail

GITHUB_REPO="rafaelgrulke-sketch/KerigmaOS"
GITHUB_BRANCH="main"
KERIGMA_VERSION="1.3.1"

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

# Detecta o ambiente gráfico real do plasmashell (resolve XAUTHORITY do SDDM no Debian)
PLASMA_PID="$(pgrep -u "$TARGET_USER" -x plasmashell | head -n 1 || true)"
USER_DISPLAY=":0"
USER_DBUS="unix:path=/run/user/$TARGET_UID/bus"
USER_XAUTH="$TARGET_HOME/.Xauthority"

if [ -n "$PLASMA_PID" ] && [ -r "/proc/$PLASMA_PID/environ" ]; then
    P_DISPLAY="$(tr '\0' '\n' < "/proc/$PLASMA_PID/environ" | grep '^DISPLAY=' | cut -d= -f2- || true)"
    P_DBUS="$(tr '\0' '\n' < "/proc/$PLASMA_PID/environ" | grep '^DBUS_SESSION_BUS_ADDRESS=' | cut -d= -f2- || true)"
    P_XAUTH="$(tr '\0' '\n' < "/proc/$PLASMA_PID/environ" | grep '^XAUTHORITY=' | cut -d= -f2- || true)"
    [ -n "$P_DISPLAY" ] && USER_DISPLAY="$P_DISPLAY"
    [ -n "$P_DBUS" ] && USER_DBUS="$P_DBUS"
    [ -n "$P_XAUTH" ] && USER_XAUTH="$P_XAUTH"
fi

run_as_user() {
    sudo -u "$TARGET_USER" \
        env DISPLAY="$USER_DISPLAY" \
        XAUTHORITY="$USER_XAUTH" \
        XDG_RUNTIME_DIR="/run/user/$TARGET_UID" \
        DBUS_SESSION_BUS_ADDRESS="$USER_DBUS" \
        "$@"
}

export DEBIAN_FRONTEND=noninteractive

echo ">>> [1/8] Limpando repositórios quebrados, Plank antigo e instalando base..."
# Remove o repositório antigo do Spotify antes do apt-get update (corrige NO_PUBKEY)
rm -f /etc/apt/sources.list.d/spotify.list /usr/share/keyrings/spotify.gpg

# Remove o Plank antigo (vamos usar o Dock Flutuante Nativo do Plasma)
pkill -u "$TARGET_USER" -x plank 2>/dev/null || true
rm -f /etc/xdg/autostart/plank.desktop "$TARGET_HOME/.config/autostart/plank.desktop"

apt-get update -qq
apt-get install -y -qq \
    zstd \
    python3-pyqt5 \
    python3-requests \
    ca-certificates \
    curl \
    gnupg \
    papirus-icon-theme \
    fonts-roboto \
    fonts-noto-color-emoji \
    fontconfig \
    qdbus-qt5 \
    libkf5config-bin \
    kdialog \
    librsvg2-bin \
    kiwix-tools \
    neofetch

apt-get install -y -qq fonts-inter 2>/dev/null || true
apt-get install -y -qq kiwix 2>/dev/null || true
apt-get install -y -qq plasma-widgets-addons 2>/dev/null || true

echo ">>> [2/8] Instalando Brave Browser e Spotify (com proteção de chave GPG)..."
if ! command -v brave-browser >/dev/null 2>&1; then
    if curl -fsSLo /usr/share/keyrings/brave-browser-archive-keyring.gpg \
        https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg; then
        echo "deb [signed-by=/usr/share/keyrings/brave-browser-archive-keyring.gpg] https://brave-browser-apt-release.s3.brave.com/ stable main" \
            > /etc/apt/sources.list.d/brave-browser-release.list
        if ! (apt-get update -qq && apt-get install -y -qq brave-browser); then
            echo ">>> Aviso: Falha ao instalar Brave via APT; limpando repositório."
            rm -f /etc/apt/sources.list.d/brave-browser-release.list
        fi
    fi
fi

if ! command -v spotify >/dev/null 2>&1 && [ ! -f /var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop ]; then
    SPOTIFY_OK=0
    if curl -fsSL https://download.spotify.com/debian/pubkey_5384CE82BA52C83A.gpg \
        | gpg --dearmor --yes -o /usr/share/keyrings/spotify.gpg 2>/dev/null; then
        echo "deb [signed-by=/usr/share/keyrings/spotify.gpg] https://repository.spotify.com stable non-free" \
            > /etc/apt/sources.list.d/spotify.list
        if apt-get update -qq && apt-get install -y -qq spotify-client; then
            SPOTIFY_OK=1
        else
            rm -f /etc/apt/sources.list.d/spotify.list /usr/share/keyrings/spotify.gpg
        fi
    fi

    if [ "$SPOTIFY_OK" -eq 0 ]; then
        echo ">>> Instalando Spotify via Flatpak (fallback seguro)..."
        apt-get update -qq || true
        apt-get install -y -qq flatpak || true
        flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo || true
        flatpak install -y --noninteractive flathub com.spotify.Client || true
    fi
fi

echo ">>> [3/8] Configurando Kerigma IA v2.1 e Kerigma Wikipédia (Gerenciador Offline)..."
if ! command -v ollama >/dev/null 2>&1; then
    curl -fsSL https://ollama.com/install.sh | sh || true
fi
chmod 755 /usr/local/bin/ollama /usr/bin/ollama 2>/dev/null || true
chmod -R a+rX /usr/local/lib/ollama 2>/dev/null || true
systemctl enable --now ollama 2>/dev/null || true

# 1. Kerigma IA v2.1 (App Gráfico + Seletor de Modelos na 1ª execução)
IA_APP_URL="https://raw.githubusercontent.com/${GITHUB_REPO}/${GITHUB_BRANCH}/apps/kerigma-ia/kerigma-ia.py"
curl -fsSL "$IA_APP_URL" -o /usr/local/bin/kerigma-ia-gui
python3 -m py_compile /usr/local/bin/kerigma-ia-gui
chmod +x /usr/local/bin/kerigma-ia-gui

cat > /usr/local/bin/kerigma-ia << 'EOF'
#!/bin/bash
exec python3 /usr/local/bin/kerigma-ia-gui "$@"
EOF
chmod +x /usr/local/bin/kerigma-ia

mkdir -p /usr/share/icons
cat > /usr/share/icons/kerigma-ia-icon.svg << 'EOF'
<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="kbg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#115e59"/>
      <stop offset="52%" stop-color="#0b2733"/>
      <stop offset="100%" stop-color="#061018"/>
    </linearGradient>
    <radialGradient id="kglow" cx="30%" cy="22%" r="70%">
      <stop offset="0%" stop-color="#5eead4" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="#061018" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#kbg)" stroke="#5eead4" stroke-opacity="0.45" stroke-width="5"/>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#kglow)"/>
  <circle cx="128" cy="128" r="76" fill="none" stroke="#ffffff" stroke-opacity="0.90" stroke-width="11"/>
  <path d="M100 84v88M100 130l58-46M119 116l42 56" stroke="#ffffff" stroke-width="14" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
</svg>
EOF
rsvg-convert -w 256 -h 256 /usr/share/icons/kerigma-ia-icon.svg -o /usr/share/icons/kerigma-ia-icon.png
chmod 644 /usr/share/icons/kerigma-ia-icon.svg /usr/share/icons/kerigma-ia-icon.png

run_as_user kwriteconfig5 --file kded5rc --group Module-appmenu --key autoload true || true

cat > /usr/share/applications/kerigma-ia.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Kerigma IA
Comment=Assistente de Inteligência Artificial local com histórico salvo
Exec=/usr/local/bin/kerigma-ia-gui
Icon=/usr/share/icons/kerigma-ia-icon.png
Terminal=false
Categories=Utility;Development;
EOF
chmod 644 /usr/share/applications/kerigma-ia.desktop

# 2. Kerigma Wikipédia (Downloader com escolha de edição + Abertura automática)
mkdir -p /opt/kerigma/wikipedia "$TARGET_HOME/Wikipedia"
chown -R "$TARGET_USER:$TARGET_USER" "$TARGET_HOME/Wikipedia"

WIKI_APP_URL="https://raw.githubusercontent.com/${GITHUB_REPO}/${GITHUB_BRANCH}/apps/kerigma-wikipedia/kerigma-wikipedia.py"
curl -fsSL "$WIKI_APP_URL" -o /usr/local/bin/kerigma-wikipedia-gui
python3 -m py_compile /usr/local/bin/kerigma-wikipedia-gui
chmod +x /usr/local/bin/kerigma-wikipedia-gui

cat > /usr/local/bin/kerigma-wikipedia << 'EOF'
#!/bin/bash
exec python3 /usr/local/bin/kerigma-wikipedia-gui --auto "$@"
EOF
chmod +x /usr/local/bin/kerigma-wikipedia

cat > /usr/share/icons/kerigma-wikipedia-icon.svg << 'EOF'
<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="wbg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1d4ed8"/>
      <stop offset="55%" stop-color="#0f2b46"/>
      <stop offset="100%" stop-color="#07131f"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#wbg)" stroke="#93c5fd" stroke-opacity="0.45" stroke-width="5"/>
  <path d="M58 84 L88 176 L128 108 L168 176 L198 84" stroke="#ffffff" stroke-width="16" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
</svg>
EOF
rsvg-convert -w 256 -h 256 /usr/share/icons/kerigma-wikipedia-icon.svg -o /usr/share/icons/kerigma-wikipedia-icon.png
chmod 644 /usr/share/icons/kerigma-wikipedia-icon.svg /usr/share/icons/kerigma-wikipedia-icon.png

cat > /usr/share/applications/kerigma-wikipedia.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Wikipédia Offline
Comment=Enciclopédia offline do Kerigma OS com gerenciador integrado
Exec=/usr/local/bin/kerigma-wikipedia
Icon=/usr/share/icons/kerigma-wikipedia-icon.png
Terminal=false
Categories=Education;Reference;
EOF
chmod 644 /usr/share/applications/kerigma-wikipedia.desktop

cat > /usr/share/applications/kerigma-wikipedia-manager.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Gerenciar Wikipédia Offline
Comment=Baixar, pausar ou remover edições da Wikipédia em português
Exec=/usr/local/bin/kerigma-wikipedia-gui
Icon=/usr/share/icons/kerigma-wikipedia-icon.png
Terminal=false
Categories=Education;Settings;
EOF
chmod 644 /usr/share/applications/kerigma-wikipedia-manager.desktop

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

echo ">>> [5/8] Gerando logo da barra superior e papel de parede Kerigma Sequoia..."
mkdir -p /usr/share/icons
cat > /usr/share/icons/kerigma-logo.svg << 'EOF'
<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <circle cx="32" cy="32" r="27" fill="none" stroke="#ffffff" stroke-width="4.5"/>
  <path d="M23 18v28M23 33l17-15M29 28l13 18" stroke="#ffffff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
</svg>
EOF
chmod 644 /usr/share/icons/kerigma-logo.svg

WALL_DIR="/usr/share/wallpapers/KerigmaOS"
mkdir -p "$WALL_DIR"
cat > "$WALL_DIR/kerigma-sequoia.svg" << 'EOF'
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="sky" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#05131a"/>
      <stop offset="38%" stop-color="#0a2934"/>
      <stop offset="68%" stop-color="#14454c"/>
      <stop offset="100%" stop-color="#061218"/>
    </linearGradient>
    <radialGradient id="sunrise" cx="50%" cy="62%" r="46%">
      <stop offset="0%" stop-color="#f59e0b" stop-opacity="0.34"/>
      <stop offset="38%" stop-color="#14b8a6" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#05131a" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="mist" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#5eead4" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#041016" stop-opacity="0.96"/>
    </linearGradient>
  </defs>
  <rect width="1920" height="1080" fill="url(#sky)"/>
  <rect width="1920" height="1080" fill="url(#sunrise)"/>
  <!-- Camadas de montanhas e floresta Sequoia -->
  <path d="M0,690 Q240,600 520,665 T1080,620 T1640,660 L1920,610 L1920,1080 L0,1080 Z" fill="#0c3138" fill-opacity="0.72"/>
  <path d="M0,760 L120,690 L210,745 L330,660 L440,735 L580,670 L710,745 L880,685 L1030,750 L1190,670 L1340,740 L1490,665 L1650,735 L1810,675 L1920,720 L1920,1080 L0,1080 Z" fill="#08232b" fill-opacity="0.88"/>
  <rect x="0" y="700" width="1920" height="380" fill="url(#mist)"/>
  <path d="M0,860 L90,770 L160,840 L260,740 L350,830 L470,760 L580,845 L720,785 L840,855 L1020,795 L1160,850 L1310,765 L1440,840 L1580,745 L1710,835 L1840,765 L1920,820 L1920,1080 L0,1080 Z" fill="#041017" fill-opacity="0.96"/>
  <!-- Tipografia limpa Kerigma OS -->
  <text x="960" y="420" text-anchor="middle" fill="#f8fafc" fill-opacity="0.94" font-family="Inter, Roboto, sans-serif" font-size="72" font-weight="300" letter-spacing="18">KERIGMA OS</text>
  <text x="960" y="464" text-anchor="middle" fill="#99f6e4" fill-opacity="0.72" font-family="Inter, Roboto, sans-serif" font-size="16" font-weight="500" letter-spacing="10">SEQUOIA EDITION</text>
</svg>
EOF
rsvg-convert -w 1920 -h 1080 "$WALL_DIR/kerigma-sequoia.svg" -o "$WALL_DIR/kerigma-sequoia.png"
chmod 644 "$WALL_DIR/kerigma-sequoia.png" "$WALL_DIR/kerigma-sequoia.svg"

echo ">>> [6/8] Aplicando Tema Escuro, Fonte, Botões macOS, Window Tiling e Mission Control..."
UI_FONT="Roboto"
if fc-list | grep -qi "Inter"; then
    UI_FONT="Inter"
fi

if command -v lookandfeeltool >/dev/null 2>&1; then
    run_as_user lookandfeeltool -a org.kde.breezedark.desktop || true
fi

run_as_user kwriteconfig5 --file kdeglobals --group Icons --key Theme "Papirus-Dark"
run_as_user kwriteconfig5 --file kdeglobals --group KDE --key SingleClick false
run_as_user kwriteconfig5 --file kdeglobals --group General --key font "${UI_FONT},10,-1,5,50,0,0,0,0,0"
run_as_user kwriteconfig5 --file kdeglobals --group General --key menuFont "${UI_FONT},10,-1,5,50,0,0,0,0,0"
run_as_user kwriteconfig5 --file kdeglobals --group WM --key activeFont "${UI_FONT},10,-1,5,75,0,0,0,0,0"

# Botões estilo macOS à esquerda + Efeitos (Blur, Magic Lamp, Mission Control)
run_as_user kwriteconfig5 --file kwinrc --group Compositing --key Enabled true
run_as_user kwriteconfig5 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnLeft "XIA"
run_as_user kwriteconfig5 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnRight ""
run_as_user kwriteconfig5 --file kwinrc --group org.kde.kdecoration2 --key BorderSize "None"
run_as_user kwriteconfig5 --file kwinrc --group org.kde.kdecoration2 --key BorderSizeAuto false
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key blurEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key contrastEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key magiclampEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key overviewEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Plugins --key slidingpopupsEnabled true
run_as_user kwriteconfig5 --file kwinrc --group Effect-blur --key BlurStrength 12
run_as_user kwriteconfig5 --file kwinrc --group Effect-blur --key NoiseStrength 2

# Window Tiling estilo macOS Sequoia + Canto Ativo Mission Control
run_as_user kwriteconfig5 --file kwinrc --group Tiling --key padding 8
run_as_user kwriteconfig5 --file kwinrc --group Windows --key ElectricBorderTiling true
run_as_user kwriteconfig5 --file kwinrc --group Windows --key ElectricBorderMaximize true
run_as_user kwriteconfig5 --file kwinrc --group ElectricBorders --key TopLeft "Overview"

# Spotlight (KRunner) flutuante centralizado
run_as_user kwriteconfig5 --file krunnerrc --group General --key FreeFloating true

echo ">>> [7/8] Montando lista validada de aplicativos para o Dock..."
LAUNCHERS_LIST=()
add_launcher() {
    local file_path="$1"
    local desktop_id="$2"
    if [ -f "$file_path" ]; then
        LAUNCHERS_LIST+=("'applications:${desktop_id}'")
    fi
}

add_launcher "/usr/share/applications/org.kde.dolphin.desktop" "org.kde.dolphin.desktop"
add_launcher "/usr/share/applications/brave-browser.desktop" "brave-browser.desktop"

if [ -f "/usr/share/applications/spotify.desktop" ]; then
    add_launcher "/usr/share/applications/spotify.desktop" "spotify.desktop"
elif [ -f "/var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop" ]; then
    add_launcher "/var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop" "com.spotify.Client.desktop"
fi

add_launcher "/usr/share/applications/kerigma-ia.desktop" "kerigma-ia.desktop"
add_launcher "/usr/share/applications/kerigma-wikipedia.desktop" "kerigma-wikipedia.desktop"
add_launcher "/usr/share/applications/org.kde.konsole.desktop" "org.kde.konsole.desktop"
add_launcher "/usr/share/applications/systemsettings.desktop" "systemsettings.desktop"
add_launcher "/usr/share/applications/kerigma-updater.desktop" "kerigma-updater.desktop"

LAUNCHERS_JS="$(IFS=,; echo "${LAUNCHERS_LIST[*]}")"

echo ">>> [8/8] Construindo Barra Superior + Dock Flutuante Nativo estilo Sequoia..."
QDBUS_BIN="$(command -v qdbus-qt5 || command -v qdbus || true)"
if [ -n "$QDBUS_BIN" ] && [ -n "$PLASMA_PID" ]; then
    cat > /tmp/kerigma-plasma-layout.js << 'PLASMA_EOF'
var allPanels = panels();
for (var i = 0; i < allPanels.length; i++) {
    allPanels[i].remove();
}

// 1. BARRA SUPERIOR (MACOS SEQUOIA)
var topBar = new Panel;
topBar.location = "top";
topBar.height = 28;
topBar.alignment = "center";
topBar.hiding = "none";

var menu = topBar.addWidget("org.kde.plasma.kickoff");
menu.currentConfigGroup = ["General"];
menu.writeConfig("icon", "/usr/share/icons/kerigma-logo.svg");
menu.writeConfig("alphaSort", true);

topBar.addWidget("org.kde.plasma.appmenu");
topBar.addWidget("org.kde.plasma.panelspacer");
topBar.addWidget("org.kde.plasma.systemtray");

var clock = topBar.addWidget("org.kde.plasma.digitalclock");
clock.currentConfigGroup = ["Appearance"];
clock.writeConfig("showDate", true);
clock.writeConfig("dateFormat", "shortDate");
clock.writeConfig("use24hFormat", 2);

// 2. DOCK FLUTUANTE INFERIOR NATIVO (MACOS SEQUOIA)
var dock = new Panel;
dock.location = "bottom";
dock.alignment = "center";
dock.height = 58;
dock.floating = true;
dock.hiding = "none";

var screenW = 1366;
try {
    screenW = screenGeometry(dock.screen).width;
} catch (e) {}
dock.minimumLength = 240;
dock.maximumLength = Math.round(screenW * 0.88);

// Launchpad (Grade de aplicativos em tela cheia)
var launchpad = dock.addWidget("org.kde.plasma.kickerdash");
launchpad.currentConfigGroup = ["General"];
launchpad.writeConfig("icon", "view-app-grid-symbolic");

// Aplicativos fixados e abertos
var tasks = dock.addWidget("org.kde.plasma.icontasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", [__LAUNCHERS__]);
tasks.writeConfig("indicateAudioStreams", true);
tasks.writeConfig("iconSpacing", 1);

// Lixeira na ponta direita do Dock
dock.addWidget("org.kde.plasma.trash");

// 3. PAPEL DE PAREDE KERIGMA SEQUOIA
var allDesktops = desktops();
for (var j = 0; j < allDesktops.length; j++) {
    var d = allDesktops[j];
    d.wallpaperPlugin = "org.kde.image";
    d.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    d.writeConfig("Image", "file:///usr/share/wallpapers/KerigmaOS/kerigma-sequoia.png");
}
PLASMA_EOF

    sed -i "s|__LAUNCHERS__|${LAUNCHERS_JS}|g" /tmp/kerigma-plasma-layout.js
    run_as_user "$QDBUS_BIN" org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript "$(cat /tmp/kerigma-plasma-layout.js)"
    rm -f /tmp/kerigma-plasma-layout.js
    run_as_user "$QDBUS_BIN" org.kde.KWin /KWin reconfigure || true
else
    echo ">>> Aviso: Sessão gráfica Plasma não detectada no momento. Reinicie a sessão."
fi

echo "============================================================"
echo "   KERIGMA OS v${KERIGMA_VERSION} (SEQUOIA) APLICADO COM SUCESSO!"
echo "   Atalhos:"
echo "   - Alt + Espaço : Busca Spotlight"
echo "   - Canto Sup. Esquerdo / Super + W : Mission Control"
echo "   - Super + T / Super + Setas : Window Tiling (Sequoia)"
echo "============================================================"
