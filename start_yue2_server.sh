#!/usr/bin/env bash
set -euo pipefail

# YUE2-Refined-Engine をバックグラウンドで起動する。

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ -f "$SCRIPT_DIR/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "$SCRIPT_DIR/.env"
    set +a
fi

YUE2_DIR="${YUE2_DIR:-}"
if [ -z "$YUE2_DIR" ] && [ -d "$SCRIPT_DIR/../YUE2-Refined-Engine" ]; then
    YUE2_DIR="$(cd "$SCRIPT_DIR/../YUE2-Refined-Engine" && pwd)"
fi

YUE2_RUN_SCRIPT="${YUE2_RUN_SCRIPT:-${YUE2_DIR:+$YUE2_DIR/run_yue2_api_server.sh}}"
YUE2_API_URL="${YUE2_API_URL:-http://127.0.0.1:8002}"
YUE2_HEALTH_URL="${YUE2_HEALTH_URL:-${YUE2_API_URL%/}/health}"
YUE2_LOG="${YUE2_LOG:-$SCRIPT_DIR/yue2_api_server.log}"

if curl -s -m 5 -o /dev/null -w '%{http_code}' "$YUE2_HEALTH_URL" 2>/dev/null | grep -q '^200$'; then
    echo "YUE2-Refined-Engineは既に起動しています: $YUE2_HEALTH_URL"
    exit 0
fi

if [ -z "$YUE2_RUN_SCRIPT" ] || [ ! -x "$YUE2_RUN_SCRIPT" ]; then
    echo "YUE2-Refined-Engineの起動スクリプトが見つからないか、実行権限がありません: ${YUE2_RUN_SCRIPT:-未設定}" >&2
    echo ".envでYUE2_DIRまたはYUE2_RUN_SCRIPTを設定してください。" >&2
    exit 1
fi

echo "YUE2-Refined-Engineを起動しています... (ログ: $YUE2_LOG)"
nohup "$YUE2_RUN_SCRIPT" >"$YUE2_LOG" 2>&1 &
server_pid=$!
disown || true
echo "YUE2-Refined-Engineを起動しました (PID: $server_pid)"
echo "モデルの準備状態: $YUE2_HEALTH_URL"
