#!/bin/bash
# Looks Jarvis over and writes "Jarvis check.md". Nothing is clicked, played or downloaded.
cd "$(dirname "$0")"
.venv/bin/python check.py
