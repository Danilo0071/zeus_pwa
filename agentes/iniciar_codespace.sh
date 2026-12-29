#!/bin/bash
# Sobe desktop/noVNC + daemon Zeus-Codespace a cada arranque do Codespace.
cd /workspaces/zeus_pwa 2>/dev/null || cd "$(dirname "$0")/.." || exit 0
if ! command -v chromium >/dev/null || ! command -v vncserver >/dev/null || ! command -v websockify >/dev/null; then
  sudo grep -rl yarnpkg /etc/apt/sources.list.d/ | xargs -r sudo rm -f
  sudo apt-get update && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends xfce4 tigervnc-standalone-server novnc websockify chromium dbus-x11 xterm fonts-dejavu-core
fi
python3 -c "import playwright" 2>/dev/null || pip install -q playwright
python3 -c "from agentes.zeus_codespace import garantir_desktop; print(garantir_desktop())"
pgrep -f "http.server 8000" >/dev/null || nohup python3 -m http.server 8000 --bind 127.0.0.1 >/tmp/http8000.log 2>&1 &
pgrep -f "agentes/zeus_codespace.py" >/dev/null || nohup python3 agentes/zeus_codespace.py >/tmp/zeus-codespace-daemon.log 2>&1 &
echo ZEUS_CODESPACES_PRONTO
pgrep -f "streamlit run app.py" >/dev/null || nohup python3 -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0 --server.headless true --browser.gatherUsageStats false >/tmp/zeus-app.log 2>&1 &
mkdir -p .streamlit; touch .streamlit/secrets.toml
