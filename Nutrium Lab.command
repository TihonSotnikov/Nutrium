#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export VITE_NUTRIUM_RELEASE=local NUTRIUM_RELEASE=local
url=http://127.0.0.1:18750/lab
if curl --silent --fail --max-time 2 http://127.0.0.1:18750/lab/revision >/dev/null; then
    open "$url"
    exit 0
fi

if [[ ! -x webapp/node_modules/.bin/vite ]]; then
    (cd webapp && npm ci)
fi
if [[ ! -x .venv/bin/python ]]; then
    uv sync --locked
fi
printf 'Nutrium Lab: собираем актуальную версию приложения…\n'
(cd webapp && ./node_modules/.bin/vite build --mode test --outDir dist-lab)
cleanup() {
    for pid in "${server_pid:-}" "${watcher_pid:-}"; do
        if [[ -n "$pid" ]]; then
            kill -TERM "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
.venv/bin/python -m webapp.lab.server &
server_pid=$!
for (( attempt=0; attempt<100; attempt++ )); do
    if curl --silent --fail --max-time 1 "$url" >/dev/null; then
        break
    fi
    kill -0 "$server_pid" 2>/dev/null || { wait "$server_pid"; exit 1; }
    sleep .1
done
curl --silent --fail --max-time 2 "$url" >/dev/null
open "$url"
printf 'Nutrium Lab открыт. Для завершения закройте это окно Terminal.\n'
(
    cd webapp
    exec ./node_modules/.bin/vite build --mode test --outDir dist-lab --emptyOutDir false --watch
) &
watcher_pid=$!
wait "$server_pid"
