#!/usr/bin/env bash
# Automated checks for the 3x page (C1-C10, C12-C16). Prints one line per check; exit 1 on any FAIL.
cd "$(dirname "$0")/.." || exit 2
exec python3 tools/checks/checks.py
