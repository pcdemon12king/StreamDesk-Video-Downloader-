#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$HOME/.local/share/streamdesk"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
LAUNCHER="$BIN_DIR/streamdesk"
DESKTOP_FILE="$DESKTOP_DIR/streamdesk.desktop"
SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# Ask before touching an existing installation. "No" exits without modifying it.
if [[ -e "$APP_DIR" || -e "$LAUNCHER" || -e "$DESKTOP_FILE" ]]; then
    echo "An existing StreamDesk installation was found."
    echo "Replace it? The old app files and virtual environment will be removed."
    echo "Your Downloads folder and downloaded videos will NOT be touched."
    read -r -p "Replace existing StreamDesk? [y/N]: " answer
    case "$answer" in
        y|Y|yes|YES)
            echo "Removing previous StreamDesk application files..."
            rm -rf -- "$APP_DIR"
            rm -f -- "$LAUNCHER" "$DESKTOP_FILE"
            ;;
        *)
            echo "Installation cancelled. Existing StreamDesk was left unchanged."
            exit 0
            ;;
    esac
fi

echo "Installing Fedora system dependencies..."
sudo dnf install -y python3 python3-tkinter python3-pip ffmpeg

mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR"
install -m 0644 "$SOURCE_DIR/streamdesk.py" "$APP_DIR/streamdesk.py"

echo "Creating isolated Python environment..."
python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/python" -m pip install --upgrade pip
"$APP_DIR/venv/bin/python" -m pip install customtkinter yt-dlp

cat > "$LAUNCHER" <<EOF
#!/usr/bin/env bash
exec "$APP_DIR/venv/bin/python" "$APP_DIR/streamdesk.py" "\$@"
EOF
chmod 0755 "$LAUNCHER"

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=StreamDesk Video Downloader
Comment=Compact yt-dlp desktop downloader
Exec=$LAUNCHER
Icon=applications-multimedia
Terminal=false
Categories=AudioVideo;Network;
EOF
chmod 0644 "$DESKTOP_FILE"

echo
echo "StreamDesk 2.0 installed."
echo "Launch with: $LAUNCHER"
