#!/bin/bash
set -euo pipefail
dest=/opt/homework-releases/pdfium-5.16.0
test ! -e "$dest"
stage=$(mktemp -d /opt/homework-releases/pdf-build.XXXXXX)
chmod 755 "$stage"
chown 10002:10002 "$stage"
image=$(docker inspect -f '{{.Image}}' sub2api-wechat-astrbot)
docker run --rm --user 10002:10002 --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp:rw,nosuid,size=128m -v "$stage:/target" -v "$(pwd)/pdf-requirements.txt:/requirements.txt:ro" --entrypoint python "$image" -m pip install --index-url https://pypi.org/simple --no-cache-dir --disable-pip-version-check --only-binary=:all: --no-deps --require-hashes -r /requirements.txt --target /target
chown -R root:root "$stage"
mv "$stage" "$dest"
