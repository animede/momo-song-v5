# Third-party notices

## 同梱物

- **abcjs 6.4.4** (`static/abcjs-basic-min.js`) — MIT License。
  Copyright (c) 2009-2024 Paul Rosen and Gregory Dyke. https://abcjs.net
  ライセンス表示はファイル冒頭のバナーに含まれています。

## セットアップ時に取得されるもの (リポジトリには同梱しない)

- **SheetSage2 レンダラ** (`tools/setup_score_renderer.sh` が
  https://huggingface.co/m-a-p/SheetSage2 から取得、`vendor/sheetsage2-render/`) —
  リポジトリ全体が CC BY-NC 4.0 (非商用)。楽譜PDF出力(任意機能)にのみ使用。
  同梱される abcjs は MIT、FluidR3 ピアノ音源は CC BY 3.0 US。
- **Playwright / Chromium** — Apache 2.0 / BSD系。同スクリプトがインストール。

## 別途ユーザーが用意するもの

- **YUE2-Refined-Engine** (音楽生成APIサーバ) — Apache License 2.0。
  https://github.com/animede/YUE2-Refined-Engine
- **YuE2** (音楽生成) — コードは Apache 2.0、モデル重みは CC BY-NC 4.0
  (個人クリエイターの生成物収益化は許諾、企業利用は別途)。
  https://github.com/multimodal-art-projection/YuE
- **作詞LLM** (OpenAI互換API、例: Gemma系) — 各モデルのライセンスに従う。
- **faster-whisper** (任意、インストゥルメンタル検査用) — MIT License。
- **Diffusers画像モデル／LoRA** (任意、ローカル背景生成用) — 重みは本リポジトリに
  同梱しません。`IMAGE_MODEL_ID`、`IMAGE_LCM_LORA_ID`で指定した各配布元の
  ライセンスおよび利用条件に従ってください。
- **Iris-3B** (任意、`IMAGE_ENGINE=iris`) — コード・重みとも Apache License 2.0。
  https://github.com/speridlabs/iris-3b / https://huggingface.co/speridlabs/iris-3b
- **Iris-3B Turbo LoRA と推論コード iris-3b-turbo** (任意、同上) — Apache License 2.0。
  `tools/setup_iris.sh`が検証済みコミットを導入します。
  https://github.com/pentaCoxian/iris-3b-turbo / https://huggingface.co/pentacoxian-dev/iris-3b-turbo-lora
- **Qwen3-VL-4B-Instruct** (任意、Irisのテキストエンコーダ) — Apache License 2.0。
  https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct

## 依存パッケージ

`requirements.txt` に列挙。各パッケージのライセンスに従います
(FastAPI/uvicorn: MIT・BSD, Pillow: MIT-CMU, requests: Apache 2.0, openai: Apache 2.0 等)。
任意のローカル画像生成依存は`requirements-image.txt`に列挙しています。
