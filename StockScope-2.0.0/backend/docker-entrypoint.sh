#!/bin/sh
# Fly volumes mount root-owned; hand /data to the app user, then drop root.
set -e
# PWA icons ship as base64 text in git (binary push limitation); restore PNGs.
python3 - <<'PYEOF'
import base64, glob, os
for src in glob.glob("app/web/*.png.b64"):
    dst = src[:-4]
    if not os.path.exists(dst):
        with open(src) as f, open(dst, "wb") as out:
            out.write(base64.b64decode(f.read()))
PYEOF
mkdir -p /data
if [ "$(id -u)" = "0" ]; then
  chown -R appuser:appuser /data
  exec runuser -u appuser -- uvicorn app.main:app \
    --host 0.0.0.0 --port "${PORT:-8080}" --workers 1 \
    --no-access-log --proxy-headers --forwarded-allow-ips='*'
fi
exec uvicorn app.main:app \
  --host 0.0.0.0 --port "${PORT:-8080}" --workers 1 \
  --no-access-log --proxy-headers --forwarded-allow-ips='*'
