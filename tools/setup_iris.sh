#!/usr/bin/env bash
set -euo pipefail

# IMAGE_ENGINE=iris (Iris-3B + 4-step Turbo LoRA) 用のセットアップ。
# 推論に必要なiris3bパッケージを、検証済みコミットで.venvへ導入する。
# 上流のpyprojectは学習用依存(dion、wandb等)も要求するため --no-deps で入れ、
# 推論に要る依存だけを別途入れる。モデル重み(約12GB+Qwen3-VL-4B 約8GB)は
# 初回生成時にHugging Faceから取得される。事前取得する場合は --download を付ける。

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
IRIS_REF="${IRIS_REF:-d6316790813ee9a531e595d9a54500f468be223e}"

echo "[1/2] 画像生成の共通依存とiris3bを導入..."
.venv/bin/pip install --quiet -r requirements-image.txt "omegaconf>=2.3"
.venv/bin/pip install --quiet --no-deps \
    "iris-3b @ git+https://github.com/pentaCoxian/iris-3b-turbo@${IRIS_REF}"

if [ "${1:-}" = "--download" ]; then
    echo "[2/2] モデル重みを事前取得..."
    .venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download("speridlabs/iris-3b", allow_patterns=["model.safetensors", "config.yaml"])
snapshot_download("pentacoxian-dev/iris-3b-turbo-lora", allow_patterns=["config.json", "r2-1000/*"])
snapshot_download("Qwen/Qwen3-VL-4B-Instruct")
PY
else
    echo "[2/2] モデル重みは初回生成時に取得します (事前取得: $0 --download)"
fi
echo "完了。.envで IMAGE_BACKEND=local と IMAGE_ENGINE=iris を設定してください。"
