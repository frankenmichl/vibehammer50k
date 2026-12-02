#!/bin/sh
# Build the rules database on first start, and again whenever the rules
# package (wh40kdc) or the importer changes, e.g. after pulling a new image.
set -e
DATA="${VIBEHAMMER_DATA:-/data}"
STAMP="$DATA/wh40k.db.version"
WANT="$(python -c 'import importlib.metadata as m; print(m.version("wh40kdc"))')-$(sha256sum build_db.py | cut -c1-12)"

if [ ! -f "$DATA/wh40k.db" ] || [ "$(cat "$STAMP" 2>/dev/null)" != "$WANT" ]; then
    echo "Building the rules database ($WANT)..."
    python build_db.py
    echo "$WANT" > "$STAMP"
fi

exec uvicorn app:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips='*'
