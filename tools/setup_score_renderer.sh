#!/usr/bin/env bash
set -euo pipefail

# 楽譜PDF出力(/score_render)用のセットアップ。
# SheetSage2公式レンダラ(モデル重みは含まない)をHugging Faceから取得し、
# Playwright+Chromiumの専用venv (.venv-render) を作成する。
#
# 注意: 取得物(vendor/sheetsage2-render)は CC BY-NC 4.0 (非商用) です。
#       本リポジトリには同梱しません。商用利用時はm-a-pのライセンスを確認してください。

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
PYTHON="${PYTHON:-python3}"

echo "[1/4] 専用venvを作成..."
"$PYTHON" -m venv .venv-render
.venv-render/bin/python -m pip install --quiet --upgrade pip
.venv-render/bin/python -m pip install --quiet \
    playwright==1.58.0 pretty_midi==0.2.10 setuptools==78.1.1 "huggingface_hub>=0.34"

echo "[2/4] SheetSage2レンダラを取得 (モデル重みは除外)..."
HF_HUB_DISABLE_XET="${HF_HUB_DISABLE_XET:-1}" .venv-render/bin/python - <<'EOF'
from huggingface_hub import snapshot_download
snapshot_download(
    repo_id="m-a-p/SheetSage2",
    allow_patterns=["render.py", "rendering_sheetsage2.py", "setup_render.py",
                    "requirements-render.txt", "render_assets/*",
                    "LICENSE", "THIRD_PARTY_NOTICES.md"],
    local_dir="vendor/sheetsage2-render",
)
print("downloaded to vendor/sheetsage2-render")
EOF

echo "[3/4] Chromium (ヘッドレス描画用) をインストール..."
.venv-render/bin/playwright install chromium

echo "[4/4] 動作確認..."
cat > /tmp/momo_render_test.abc <<'ABC'
X:1
T:Setup Test
M:4/4
L:1/8
Q:1/4=100
V: Vocal clef=treble
V: Ins clef=treble
K:C
V: Vocal
"C"C2D2E2F2|"G"G8|
V: Ins
Z2|
ABC
.venv-render/bin/python vendor/sheetsage2-render/render.py \
    --abc /tmp/momo_render_test.abc --score pdf --output /tmp/momo_render_test_out >/dev/null
test -f /tmp/momo_render_test_out/score.pdf && echo "OK: 楽譜PDFレンダラの準備が完了しました"
rm -rf /tmp/momo_render_test.abc /tmp/momo_render_test_out
