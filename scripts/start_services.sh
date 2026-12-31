#!/usr/bin/env bash
set -e

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"

nvm_script="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
if [[ -s "$nvm_script" ]]; then
    source "$nvm_script" --no-use
    nvm use --silent 22
fi
export PATH="$project_dir/.venv/bin:$HOME/.local/bin:$PATH"

start_service() {
    local session="$1"
    shift
    if tmux has-session -t "=$session" 2>/dev/null; then
        printf '复用已有会话  %s\n' "$session"
        return
    fi
    tmux new-session -d -s "$session" -c "$project_dir" -e "PATH=$PATH" -- "$@"
    printf '已创建会话    %s\n' "$session"
}

docker compose up -d --no-recreate --wait postgres redis minio
.venv/bin/alembic upgrade head

start_service course .venv/bin/uvicorn services.course_service.app.main:app \
    --host 127.0.0.1 --port 8001
start_service knowledge .venv/bin/uvicorn services.knowledge_service.app.main:app \
    --host 127.0.0.1 --port 8002
start_service knowledge-worker .venv/bin/arq services.knowledge_service.app.jobs.worker.WorkerSettings
start_service chapters nice -n 10 .venv/bin/arq services.generation_service.app.worker.WorkerSettings
start_service generation .venv/bin/uvicorn services.generation_service.app.main:app \
    --host 127.0.0.1 --port 8003

start_service agent .venv/bin/uvicorn services.harness_runtime.app.main:app \
    --host 127.0.0.1 --port 8004
start_service export-worker env "NODE_PATH=${NODE_PATH:-$HOME/.cache/eduagent/chromium/node_modules}" \
    .venv/bin/arq services.export_service.app.worker.WorkerSettings

start_service gateway env EDUAGENT_SECURE_COOKIE=0 .venv/bin/uvicorn services.api_gateway.app.main:app \
    --host 127.0.0.1 --port 8000
start_service retention .venv/bin/python -m scripts.retain_classroom_data
if [[ ! -f tmp/web-current/apps/web/.next/BUILD_ID ]]; then
    bash scripts/build_web.sh
fi
start_service web node node_modules/next/dist/bin/next start "$project_dir/tmp/web-current/apps/web" --hostname 127.0.0.1 --port 3000
