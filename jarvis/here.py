"""Words and choices that differ between Windows and the Mac."""

import sys

MAC = sys.platform == "darwin"


def here(windows, mac):
    return mac if MAC else windows
