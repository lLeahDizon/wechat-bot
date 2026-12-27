#!/bin/bash
set -euo pipefail
case "${1:-}" in
  original)
    cd "${2:-/opt/sub2api-wechat-bot/code}"
    python3 - <<'PY'
import hashlib, pathlib
for directory in ('admin','guard','plugin','operations'):
    for path in sorted(pathlib.Path(directory).glob('*.py')):
        if not path.is_symlink():
            print(hashlib.sha256(path.read_bytes()).hexdigest(),path)
PY
    ;;
  *) exit 2;;
esac
