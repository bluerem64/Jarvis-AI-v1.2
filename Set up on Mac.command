#!/bin/bash
# Gets everything Jarvis needs into this folder, makes Jarvis.app in it, and starts him. Safe to run again: it only does what is missing.
# For automatic tests, --unattended asks nothing and doesn't start him.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd -P)"
UNATTENDED="${1:-}"

PYTHON=cpython-3.13.18+20261215-aarch64-apple-darwin-install_only.tar.gz
PYTHON_FROM="https://github.com/astral-sh/python-build-standalone/releases/download/20261215/${PYTHON/+/%2B}"
PYTHON_SHA=181427362c2020b901e316118aecf7f1c8960a5cba34981c597e2dde35b01793

stop() { echo; echo "$1"; exit 1; }

if [ ! -f mac/launcher.c ] || [ ! -f jarvis/app.py ]; then
    stop "The rest of Jarvis isn't next to this file. Leave it in the folder that came out of the zip, and double-click it there."
fi
[ "$(uname -m)" = arm64 ] || stop "This has only been made for Macs with Apple silicon (M1 or newer)."
xcode-select -p >/dev/null 2>&1 || { xcode-select --install || true; stop "Install Apple's Command Line Tools in the window that opened, then run this again."; }

needs_python="" needs_packages=""
[ -x .python/bin/python3.13 ] || needs_python=yes
cmp -s requirements.txt .venv/installed || needs_packages=yes
if [ -n "$needs_python$needs_packages" ]; then
    what="the packages he uses, about 210 MB"
    [ -z "$needs_python" ] || what="Python 3.13 and the packages he uses, about 230 MB"
    echo "Jarvis needs a few things that are not in this folder yet."
    echo
    echo "  Now:                 $what, from github.com and pypi.org"
    echo "  When he first runs:  what he needs to understand speech, about 480 MB, from huggingface.co"
    echo
    echo "He needs about 1.5 GB of space for it."
    if [ "$UNATTENDED" != --unattended ]; then
        answer=""
        read -r -p "Download them? Type y for yes, and press Return: " answer || true
        case "$answer" in [yY]*) ;; *) stop "Nothing was changed." ;; esac
    fi
fi

if [ -n "$needs_python" ]; then
    echo "Getting Python..."
    file="$(mktemp -t jarvis-python)"
    curl -fL --progress-bar -o "$file" "$PYTHON_FROM" || stop "Python did not arrive. Is this Mac online? Try again."
    echo "$PYTHON_SHA  $file" | shasum -a 256 -c - >/dev/null || stop "Python did not arrive intact. Try again."
    rm -rf .python .python.new  # it only gets its real name when all of it is there
    mkdir .python.new
    tar -xzf "$file" -C .python.new --strip-components 1
    mv .python.new .python
    rm "$file"
fi
# The packages remember where Python stands, so that is written anew when this folder has moved. It takes no download.
if [ ! -f .venv/installed ] || [ ! -x .venv/bin/python ] || ! grep -qF "home = $ROOT/.python/bin" .venv/pyvenv.cfg; then
    rm -f .venv/bin/python*
    .python/bin/python3.13 -m venv .venv
fi
if [ -n "$needs_packages" ]; then
    echo "Getting the packages. This can take some minutes..."
    .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt ||
        stop "The packages did not arrive. Is this Mac online? Try again: what has arrived is kept."
    cp requirements.txt .venv/installed
fi

# Its permissions belong to this exact build, so it is only built when something about it has changed.
made_from="$(cat mac/launcher.c mac/Info.plist mac/icon.py <(echo "$ROOT") | shasum -a 256 | cut -d' ' -f1)"
if [ ! -x Jarvis.app/Contents/MacOS/Jarvis ] || [ "$(cat .venv/built 2>/dev/null)" != "$made_from" ]; then
    echo "Making Jarvis.app..."
    app="$(mktemp -d)/Jarvis.app"
    mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
    cp mac/Info.plist "$app/Contents/Info.plist"
    .venv/bin/python mac/icon.py "$app/Contents/Resources/Jarvis.icns"
    clang -O2 -Wall -mmacosx-version-min=14.0 -DJARVIS_FOLDER="\"$ROOT\"" -I .python/include/python3.13 mac/launcher.c \
        -L .python/lib -lpython3.13 -framework CoreFoundation \
        -Wl,-rpath,@executable_path/../../../.python/lib -Wl,-rpath,"$ROOT/.python/lib" -o "$app/Contents/MacOS/Jarvis"
    codesign --force --sign - --identifier local.jarvis.desktop "$app"
    rm -rf Jarvis.app
    mv "$app" Jarvis.app
    echo "$made_from" > .venv/built
fi

# "Start when you log in" in his Settings has a note of its own. When this folder has moved, that one leads nowhere.
login="$HOME/Library/LaunchAgents/local.jarvis.desktop.plist"
if [ -f "$login" ] && [ ! -d "$(plutil -extract ProgramArguments.3 raw "$login" 2>/dev/null || true)" ]; then
    .venv/bin/python -c "from jarvis import startup; startup.set_on(True)"
fi
# This file was allowed to run, so its neighbor from the same download needn't be asked about again.
xattr -d com.apple.quarantine "Check Jarvis.command" "Set up on Mac.command" 2>/dev/null || true

echo
echo "Done. From now on, double-click Jarvis in this folder."
[ -x "$HOME/.local/bin/claude" ] || command -v claude >/dev/null || echo "To use your Claude plan, also install Claude Code: https://claude.com/code"
if [ "$UNATTENDED" != --unattended ]; then
    echo "Starting him now. You can close this window."
    open Jarvis.app
fi
