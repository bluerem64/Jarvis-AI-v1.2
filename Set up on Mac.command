#!/bin/bash
# Gets everything Jarvis needs on a Mac into this folder, and makes Jarvis.app. Safe to run again: it only does what is missing.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd -P)"

PYTHON=cpython-3.13.18+20261215-aarch64-apple-darwin-install_only.tar.gz
PYTHON_FROM="https://github.com/astral-sh/python-build-standalone/releases/download/20261215/${PYTHON/+/%2B}"
PYTHON_SHA=181427362c2020b901e316118aecf7f1c8960a5cba34981c597e2dde35b01793

stop() { echo; echo "$1"; exit 1; }

[ "$(uname -m)" = arm64 ] || stop "This has only been made for Macs with Apple silicon (M1 or newer)."
xcode-select -p >/dev/null 2>&1 || { xcode-select --install || true; stop "Install Apple's Command Line Tools in the window that opened, then run this again."; }

if [ ! -x .venv/bin/python ] || [ ! -x .python/bin/python3.13 ]; then
    echo "This downloads Python 3.13 and the packages Jarvis uses, about 225 MB, into this folder."
    read -r -p "Go ahead? [y/N] " answer
    case "$answer" in [yY]*) ;; *) stop "Nothing was changed." ;; esac
fi
if [ ! -x .python/bin/python3.13 ]; then
    echo "Getting Python..."
    file="$(mktemp -t jarvis-python)"
    curl -fL --progress-bar -o "$file" "$PYTHON_FROM"
    echo "$PYTHON_SHA  $file" | shasum -a 256 -c - >/dev/null || stop "Python did not arrive intact. Try again."
    mkdir -p .python
    tar -xzf "$file" -C .python --strip-components 1
    rm "$file"
fi
# A venv remembers where it stands, so it is made again when this folder has moved. Nothing of yours is in it.
if [ ! -x .venv/bin/python ] || ! grep -qF "home = $ROOT/.python/bin" .venv/pyvenv.cfg; then
    .python/bin/python3.13 -m venv --clear .venv
    rm -f .venv/installed
fi
if ! cmp -s requirements.txt .venv/installed; then
    echo "Getting the packages..."
    .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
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

echo
echo "Done. Double-click Jarvis in this folder."
[ -x "$HOME/.local/bin/claude" ] || command -v claude >/dev/null || echo "To use your Claude plan, also install Claude Code: https://claude.com/code"
