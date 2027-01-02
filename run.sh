#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ] || [ ! -d desktop/node_modules/electron ]; then
    sh install.sh
fi
cd desktop
exec npm start
