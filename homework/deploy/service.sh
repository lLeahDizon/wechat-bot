#!/bin/bash
set -eu
cd "$(dirname "$0")"
image=$(docker inspect -f '{{.Image}}' sub2api-wechat-astrbot)
args=(--user 10002:10002 --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp:rw,noexec,nosuid,size=96m --pids-limit 80 --cpus 0.8 --memory 650m --memory-swap 800m --entrypoint python --workdir /app -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e OPENBLAS_NUM_THREADS=1 -v "$PWD:/app:ro")
args+=(-e PYTHONPATH=/pdf -v /opt/homework-releases/pdfium-5.16.0:/pdf:ro)
if [[ $1 == test ]];then
 docker run --rm --network none "${args[@]}" "$image" selfcheck.py
 exit
fi
test -s /etc/homework-bot/cpr.key || exit 22
install -m 0400 -o 10002 -g 10002 /etc/homework-bot/cpr.key /run/homework-cpr.key
args+=(-v /run/homework-cpr.key:/run/cpr.key:ro)
if [[ $1 == probe ]];then
 docker run --rm "${args[@]}" "$image" -c 'import worker as w
try:
 assert w.model("只回复 OK").strip();print("CPR response verified")
except Exception as e:
 print("CPR check failed:",type(e).__name__,str(e) if type(e)==RuntimeError else "")
 exit(1)'
 exit
fi
exec docker run --rm --name homework-agent "${args[@]}" -v /var/lib/homework-bot:/data "$image" -u worker.py
