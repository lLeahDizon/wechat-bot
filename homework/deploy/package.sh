#!/bin/bash
# Run from a verified checkout. Output a self-contained, source-only service directory.
set -euo pipefail
cd "$(dirname "$0")/.."
test -z "$(git status --porcelain -- .)"
dest=${1:?absolute new staging directory}
[[ "$dest" = /* ]]
mkdir "$dest"
mkdir "$dest/rules"
cp artwork.py task_switch.py conversation.py attachment_wait.py pdf_ops.py worker.py bridge.py scenes.py expiry.py render.py deploy/service.sh tests/selfcheck.py "$dest/"
for name in conversation grilling mathematics english chinese document monthly schema retention; do
  cp "rules/$name.md" "$dest/rules/"
done
git rev-parse HEAD > "$dest/REVISION"
cd "$dest"
chmod 755 . rules
chmod 644 *.py *.sh rules/*.md REVISION
shasum -a 256 *.py *.sh rules/*.md REVISION > SHA256SUMS
