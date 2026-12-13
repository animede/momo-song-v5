#!/usr/bin/env bash
set -euo pipefail

# Momo Song v5 起動スクリプト

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"
requested_momo_port="${MOMO_PORT:-}"
requested_image_backend="${IMAGE_BACKEND:-}"

# .env は任意。存在する場合は、以降に起動するYuE2とWebアプリの両方へ渡す。
if [ -f "$SCRIPT_DIR/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "$SCRIPT_DIR/.env"
    set +a
fi
if [[ -n "$requested_momo_port" ]]; then
    export MOMO_PORT="$requested_momo_port"
fi
if [[ -n "$requested_image_backend" ]]; then
    export IMAGE_BACKEND="$requested_image_backend"
fi

music_backend="${1:-${MOMO_MUSIC_BACKEND:-}}"
if [[ "$music_backend" == "--help" || "$music_backend" == "-h" ]]; then
    echo "Usage: ./start.sh [yue2|flash]"
    exit 0
fi
if [[ -z "$music_backend" && -t 0 && -t 1 ]]; then
    printf '音楽サーバーを選択してください\n  1) YuE 2（既定）\n  2) ACE Music V1 Flash\n選択 [1/2]: '
    read -r music_backend || exit 1
fi
case "$music_backend" in
    ""|1|yue2) music_backend=yue2 ;;
    2|flash) music_backend=flash ;;
    *) echo "音楽サーバーは yue2 または flash を指定してください。" >&2; exit 2 ;;
esac

YUE2_API_URL="${YUE2_API_URL:-http://127.0.0.1:8002}"
YUE2_HEALTH_URL="${YUE2_HEALTH_URL:-${YUE2_API_URL%/}/health}"
YUE2_STARTUP_TIMEOUT="${YUE2_STARTUP_TIMEOUT:-1200}"   # モデルロードは数分かかることがある
YUE2_LOG="${YUE2_LOG:-$SCRIPT_DIR/yue2_api_server.log}"

echo "Momo Song v5 を起動しています..."

if [[ "$music_backend" == "yue2" ]]; then
export YUE2_API_URL
# --- 1. YuE2 APIサーバが起動しているか確認、なければ起動する ---
yue2_model_ready() {
    curl -s -m 5 "$YUE2_HEALTH_URL" 2>/dev/null | grep -q '"model_ready":[[:space:]]*true'
}

"$SCRIPT_DIR/start_yue2_server.sh"

# --- 2. YuE2の/healthをポーリングし、model_readyになるまで待つ ---
echo "YuE2モデルのロードを待機しています（最大 ${YUE2_STARTUP_TIMEOUT}秒）..."
elapsed=0
poll_interval=5
while [ "$elapsed" -lt "$YUE2_STARTUP_TIMEOUT" ]; do
    if yue2_model_ready; then
        echo "YuE2モデルの準備が完了しました（約${elapsed}秒）。"
        break
    fi
    sleep "$poll_interval"
    elapsed=$((elapsed + poll_interval))
    if [ $((elapsed % 30)) -eq 0 ]; then
        echo "  ...待機中（${elapsed}秒経過）"
    fi
done
if ! yue2_model_ready; then
    echo "警告: YuE2モデルの準備がタイムアウト（${YUE2_STARTUP_TIMEOUT}秒）内に完了しませんでした。" >&2
    echo "ログを確認してください: $YUE2_LOG" >&2
    echo "music_server.py は起動しますが、生成リクエストは失敗する可能性があります。" >&2
fi
fi

# --- 3. Python仮想環境の確認 ---
if [ -x ".venv/bin/python" ]; then
    VENV_DIR=".venv"
elif [ -x "venv/bin/python" ]; then
    VENV_DIR="venv"
else
    echo "Python仮想環境がありません。README.mdのセットアップ手順を実行してください。" >&2
    exit 1
fi

PYTHON_BIN="$VENV_DIR/bin/python"
if ! "$PYTHON_BIN" -c 'import fastapi, uvicorn, requests, PIL, openai' >/dev/null 2>&1; then
    echo "依存パッケージが不足しています。'pip install -r requirements.txt' を実行してください。" >&2
    exit 1
fi

if [[ "$music_backend" == "flash" ]]; then
    export YUE2_API_URL="${MOMO_FLASH_API_URL:-http://127.0.0.1:23865/momo}"
    MOMO_PYTHON="$SCRIPT_DIR/$PYTHON_BIN" bash "$SCRIPT_DIR/start_flash_server.sh"
fi

# --- 4. music_server.py (v5) の起動 ---
echo "music_server.py を起動しています（$music_backend）..."
echo "ブラウザで http://localhost:${MOMO_PORT:-64654} にアクセスしてください"
exec "$PYTHON_BIN" music_server.py
