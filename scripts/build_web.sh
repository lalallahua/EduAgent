#!/usr/bin/env bash
set -e
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [[ -s "$HOME/.nvm/nvm.sh" ]]; then
    source "$HOME/.nvm/nvm.sh" --no-use
    nvm use --silent 22
fi

# One cgroup for the web build and all its child processes.
systemd-run --user --unit=eduagent-web-build --wait --collect --pipe \
    --working-directory="$PWD" --setenv="PATH=$PATH" \
    -p CPUQuota=60% -p Nice=15 -p IOSchedulingClass=idle \
    -p MemoryMax=850M -p MemorySwapMax=256M \
    bash -e <<'BUILD'
export RAYON_NUM_THREADS=1 NEXT_TELEMETRY_DISABLED=1
mkdir -p tmp
stage=$(mktemp -d "$PWD/tmp/web.XXXXXX")
echo "Building in $stage"
cp -R --parents package.json pnpm-lock.yaml pnpm-workspace.yaml packages/{ui,shared-types}/src \
    skills/eduagent-ppt/assets/theme.json "$stage"
ln -s "$PWD/node_modules" "$stage/node_modules"
app=apps/web
cp -R --parents "$app"/{src,package.json,tsconfig.json,postcss.config.mjs,next.config.ts} "$stage"
ln -s "$PWD/$app"/{node_modules,public} "$stage/$app/"
if [[ -f "$app/.env.local" ]]; then
    ln -s "$PWD/$app/.env.local" "$stage/$app/.env.local"
fi
(cd "$stage/$app" && node node_modules/next/dist/bin/next build --webpack)

cat "/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/memory.peak" | awk '{printf "Build peak %.1f MiB\n", $1/1048576}'
ln -s "$stage" "$stage/current"
mv -Tf "$stage/current" tmp/web-current
echo "Build ready. Restart the web session to serve the new build."
BUILD
