#!/bin/sh
# Open the local wizard from Finder or a Linux terminal.
interpreter=python3
if [ "$(uname -s)" = Darwin ]; then
    # Finder may omit Homebrew from PATH.
    for candidate in /opt/homebrew/bin/python3 /usr/local/bin/python3; do
        if [ -x "$candidate" ] && "$candidate" -I -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
            interpreter=$candidate
            break
        fi
    done
fi
if command -v "$interpreter" >/dev/null 2>&1; then
    "$interpreter" -I "$(dirname "$0")/scripts/health.py" wizard
    result=$?
else
    printf '%s\n' 'Install Python 3.11+ first. See references/setup.md.' 'Сначала установите Python 3.11 или новее. См. references/setup.md.'
    result=2
fi
if [ "$result" -ne 0 ] && [ -t 0 ]; then
    printf '%s' 'Press Enter to close / Нажмите Enter для выхода '
    read -r answer
fi
exit "$result"
