#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
flash_url="${FLASH_URL:-http://127.0.0.1:23765}"
momo_api="${MOMO_FLASH_API_URL:-http://127.0.0.1:23865/momo}"
momo_api="${momo_api%/}"
refine_dir="${MOMO_FLASH_REFINE_DIR:-$SCRIPT_DIR/flash_adapter}"
python_bin="${MOMO_FLASH_PYTHON:-${MOMO_PYTHON:-python3}}"
log_dir="${MOMO_FLASH_LOG_DIR:-$SCRIPT_DIR}"
native_ready() {
    curl -fsS --max-time 3 "${flash_url%/}/api/info" 2>/dev/null |
        "$python_bin" -c 'import json, sys; sys.exit(json.load(sys.stdin).get("readiness") != "ready")' 2>/dev/null
}
adapter_ready() {
    curl -fsS --max-time 3 "$momo_api/health" 2>/dev/null |
        "$python_bin" -c 'import json, sys; d=json.load(sys.stdin); sys.exit(d.get("backend") != "flash" or d.get("ready") is not True)' 2>/dev/null
}

if adapter_ready; then
    echo "ACE Music V1 Flash互換APIを再利用します: $momo_api"
    exit 0
fi
if [[ "$momo_api" != "http://127.0.0.1:23865/momo" ]]; then
    echo "指定したFlash互換APIが準備できていません: $momo_api" >&2
    exit 1
fi
if [[ ! -f "$refine_dir/server.py" ]] || ! "$python_bin" -c 'import fastapi, httpx, uvicorn'; then
    echo "Flash互換APIの場所またはPython環境を確認してください。MOMO_FLASH_REFINE_DIR / MOMO_FLASH_PYTHON" >&2
    exit 1
fi
if ! native_ready; then
    if [[ "$flash_url" != "http://127.0.0.1:23765" ]]; then
        echo "指定したFlash本体が準備できていません: $flash_url" >&2
        exit 1
    fi
    flash_bin="${MOMO_FLASH_BIN:-acemusic}"
    flash_launcher="${MOMO_FLASH_START_SCRIPT:-$SCRIPT_DIR/.flash-runtime/start-service.sh}"
    if [[ -n "$flash_launcher" && -f "$flash_launcher" ]]; then
        flash_command=(bash "$flash_launcher")
    elif command -v "$flash_bin" >/dev/null; then
        flash_command=("$flash_bin" service start)
    else
        echo "Flash本体が見つかりません。./setup_flash.sh を実行するか、MOMO_FLASH_BIN を設定してください。" >&2
        exit 1
    fi
    echo "ACE Music V1 Flash本体を起動しています（GPU ${MOMO_FLASH_GPU:-1}）..."
    CUDA_VISIBLE_DEVICES="${MOMO_FLASH_GPU:-1}" "${flash_command[@]}"
    if ! native_ready; then
        echo "Flash本体の準備を確認できません: $flash_url" >&2
        exit 1
    fi
fi

mkdir -p "$log_dir"
FLASH_URL="$flash_url" nohup "$python_bin" -m uvicorn server:app --app-dir "$refine_dir" \
    --host 127.0.0.1 --port 23865 >"$log_dir/ace_music_refine.log" 2>&1 &
adapter_pid=$!
for ((attempt=0; attempt<30; attempt++)); do
    if adapter_ready; then
        echo "ACE Music V1 Flash互換APIの準備が完了しました: $momo_api"
        exit 0
    fi
    kill -0 "$adapter_pid" 2>/dev/null || break
    sleep 1
done
if kill -0 "$adapter_pid" 2>/dev/null; then
    kill -TERM "$adapter_pid"
fi
echo "Flash互換APIを起動できませんでした。ログ: $log_dir/ace_music_refine.log" >&2
exit 1
