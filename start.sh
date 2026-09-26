#!/usr/bin/env bash
set -euo pipefail

# Momo Song v5 起動スクリプト（YuE2バックエンド）

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# .env は任意。存在する場合は、以降に起動するYuE2とWebアプリの両方へ渡す。
if [ -f "$SCRIPT_DIR/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "$SCRIPT_DIR/.env"
    set +a
fi

# YuE2 APIサーバのディレクトリ (既定: 本リポジトリの隣の yue2-api-server または yue-2)
YUE2_DIR="${YUE2_DIR:-}"
if [ -z "$YUE2_DIR" ]; then
    if [ -d "$SCRIPT_DIR/../yue2-api-server" ]; then
        YUE2_DIR="$(cd "$SCRIPT_DIR/../yue2-api-server" && pwd)"
    elif [ -d "$SCRIPT_DIR/../yue-2" ]; then
        YUE2_DIR="$(cd "$SCRIPT_DIR/../yue-2" && pwd)"
    fi
fi
YUE2_RUN_SCRIPT="${YUE2_RUN_SCRIPT:-${YUE2_DIR:+$YUE2_DIR/run_yue2_api_server.sh}}"
YUE2_API_URL="${YUE2_API_URL:-http://127.0.0.1:8002}"
YUE2_HEALTH_URL="${YUE2_HEALTH_URL:-${YUE2_API_URL%/}/health}"
YUE2_STARTUP_TIMEOUT="${YUE2_STARTUP_TIMEOUT:-1200}"   # モデルロードは数分かかることがある
YUE2_LOG="${YUE2_LOG:-$SCRIPT_DIR/yue2_api_server.log}"

echo "Momo Song v5 を起動しています..."

# --- 1. YuE2 APIサーバが起動しているか確認、なければ起動する ---
yue2_model_ready() {
    curl -s -m 5 "$YUE2_HEALTH_URL" 2>/dev/null | grep -q '"model_ready":[[:space:]]*true'
}

yue2_responding() {
    curl -s -m 5 -o /dev/null -w '%{http_code}' "$YUE2_HEALTH_URL" 2>/dev/null | grep -q '^200$'
}

if yue2_responding; then
    echo "YuE2 APIサーバは既に起動しています。"
else
    if [ ! -x "$YUE2_RUN_SCRIPT" ]; then
        echo "YuE2起動スクリプトが見つからないか実行権限がありません: ${YUE2_RUN_SCRIPT:-未設定}" >&2
        echo ".envでYUE2_DIRまたはYUE2_RUN_SCRIPTを設定してください。" >&2
        exit 1
    fi
    echo "YuE2 APIサーバを起動しています... (ログ: $YUE2_LOG)"
    nohup "$YUE2_RUN_SCRIPT" >"$YUE2_LOG" 2>&1 &
    disown || true
fi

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

# --- 4. music_server.py (v5) の起動 ---
echo "music_server.py を起動しています..."
echo "ブラウザで http://localhost:${MOMO_PORT:-64654} にアクセスしてください"
exec "$PYTHON_BIN" music_server.py
