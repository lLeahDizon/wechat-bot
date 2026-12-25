#!/bin/bash
set -euo pipefail
case "${1:-}" in
  homework)
    docker exec homework-agent python -c 'from pathlib import Path; import hashlib
for line in Path("SHA256SUMS").read_text().splitlines():
 digest,name=line.split(maxsplit=1)
 if hashlib.sha256(Path(name).read_bytes()).hexdigest()!=digest:raise SystemExit("file mismatch")
print(Path("REVISION").read_text().strip())'
    ;;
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
