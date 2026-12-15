#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export VITE_NUTRIUM_RELEASE=local NUTRIUM_RELEASE=local
url=http://127.0.0.1:18750/lab
for port in 18750 18751 18752 18753 18754; do
    if nc -z -w 1 127.0.0.1 "$port" 2>/dev/null; then
        printf 'Порт %s занят. Закройте прежний экземпляр Lab перед запуском из %s.\n' "$port" "$PWD" >&2
        exit 1
    fi
done

lock_stamp="$(shasum -a 256 webapp/package-lock.json webapp/package.json)"
if [[ ! -x webapp/node_modules/.bin/vite || "$lock_stamp" != "$(cat webapp/node_modules/.nutrium-lock 2>/dev/null || true)" ]]; then
    (cd webapp && npm ci --prefer-offline)
    printf '%s\n' "$lock_stamp" > webapp/node_modules/.nutrium-lock
fi
uv sync --locked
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
# Both children belong to this launch. Never leave an apparently working
# dashboard behind after the watcher or the server has stopped.
while kill -0 "$server_pid" 2>/dev/null && kill -0 "$watcher_pid" 2>/dev/null; do
    sleep 1
done
printf 'Сервер или сборщик Lab остановился. Проверьте вывод и запустите Lab заново.\n' >&2
exit 1
