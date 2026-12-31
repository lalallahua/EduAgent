#!/usr/bin/env bash
set -e

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"

bash scripts/start_services.sh

printf '\nEduAgent  http://127.0.0.1:3000/\n'
printf '服务会话  tmux ls\n'
