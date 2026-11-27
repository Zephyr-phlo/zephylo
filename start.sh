#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
if [ ! -x .venv/bin/python ]; then "$PYTHON" -m venv .venv; fi
.venv/bin/python -m pip install -e .
if ! .venv/bin/python -c 'from playwright.sync_api import sync_playwright; from pathlib import Path; p=sync_playwright().start(); exists=Path(p.chromium.executable_path).is_file(); p.stop(); raise SystemExit(not exists)'; then
  .venv/bin/python -m playwright install chromium
fi
printf '%s\n' 'Local: http://127.0.0.1:8792' 'LAN: ./start.sh --host 0.0.0.0 (open http://<your-LAN-IP>:8792 on your trusted network)'
exec .venv/bin/zephylo serve "$@"
