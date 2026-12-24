#!/bin/bash
# Looks Jarvis over and writes "Jarvis check.md". Nothing is clicked, played or downloaded.
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo 'Jarvis is not set up yet. Double-click "Set up on Mac" first.'
    exit 1
fi
.venv/bin/python check.py
