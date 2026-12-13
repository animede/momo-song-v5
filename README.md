# Momo Song v5

> 現在の段階: v5.0.0公開候補版。主要な生成・楽譜・ダウンロード経路は統合確認済みです。

歌詞生成(LLM)、**YuE2またはACE Music V1 Flashによる作曲**、背景演出を統合したWebアプリケーションです。
音楽サーバーは起動時に選択できます（`./start.sh yue2` / `./start.sh flash`）。
楽譜(ABC)の表示・編集・再生成はYuE2選択時に利用できます。
[YuE2](https://github.com/multimodal-art-projection/YuE) の「ホワイトボックス作曲」
(音声化前に楽譜を確認・編集できる)を活かした楽譜ワークフローを追加しています。
サーバ側には [YUE2-Refined-Engine](https://github.com/animede/YUE2-Refined-Engine) を使用します。
公開版では、楽譜プランからの編集に対応する修正を含むサーバーリビジョンを固定します。
現在の基準リビジョンは`b64625f`で、対応修正の公開後にこの記載を確定します。

![Momo Song v5で生成曲を再生している画面](docs/images/momo-song-v5-playing.png)

## 主な機能

- ローカル/リモートLLM(OpenAI互換API)による歌詞・曲解説の生成
- YuE2による作曲(48kHz FLAC)。作曲モード `full`(楽譜+コード) / `melody` / `off` を選択可能
- ACE Music V1 Flashによる作曲。起動時にYuE2と切り替え可能
- **楽譜パネル**: ABC記譜のテキスト編集とビジュアル五線譜表示(abcjs)の切り替え、
  「この楽譜で再生成」「同じ楽譜で別テイク」「楽譜のみ生成→確認して音声化」、楽譜PDF出力(任意機能)
- 生成が長さ上限で切り詰められた場合の警告表示、ABC方言(YuE2ネイティブ)の編集ルールチートシート
- インストゥルメンタル生成(検証済みのプロンプト戦略+任意のASR自動検査)
- 曲に合う背景画像の生成(任意)・音量/周波数連動の演出・ループ生成・履歴と一括ダウンロード

### 楽譜ワークフロー

生成されたABC楽譜は、テキストとビジュアル五線譜を切り替えて確認できます。編集した楽譜からの再生成や、
同じ楽譜を使った別テイクの生成にも対応します。

<img src="docs/images/momo-song-v5-score.png" width="760" alt="生成曲とビジュアル楽譜を表示したMomo Song v5の画面">

## 必要なもの

| 依存 | 必須/任意 | 備考 |
|---|---|---|
| [YUE2-Refined-Engine](https://github.com/animede/YUE2-Refined-Engine) | YuE2選択時 | YuE2音楽生成APIサーバ。BF16対応NVIDIA GPU、VRAM実測9〜15GB |
| OpenAI互換LLM API | 必須 | 作詞用。Gemma系で動作確認(gemma-4-31B / gemma-4-E4B) |
| 背景画像生成 | 任意 | `off` / PNG対応リモートAPI / ローカル（SDXL＋LCM-LoRA または Iris-3B Turbo、UIで切替）。無効・失敗時は選択中の初期背景を維持 |
| faster-whisper入りvenv | 任意 | インスト生成のASR検査(`MOMO_ASR_PYTHON`) |
| SheetSage2レンダラ | 任意 | 楽譜PDF出力。`tools/setup_score_renderer.sh`で取得(**CC BY-NC 4.0**) |

## セットアップ

WindowsでACE Music V1 Flashを使う場合は、下の[Windows（Flash）](#windowsflash)を参照してください。

YuE 2を使う場合は、先にYUE2-Refined-Engineを取得し、[エンジン側のセットアップ](https://github.com/animede/YUE2-Refined-Engine#セットアップ)を完了してください。
次の配置なら `./start.sh yue2` が自動で見つけます。

```bash
cd ..
git clone https://github.com/animede/YUE2-Refined-Engine.git
cd momo_song-v5
```

エンジン側ではYuE本体の取得、Python環境と依存パッケージの導入が必要です。
モデルの重みはエンジンの初回リクエスト時に取得されます。
別の場所へ配置する場合は `.env` の `YUE2_DIR` に絶対パスを設定してください。
ACE Music V1 Flashだけを使う場合、YUE2-Refined-Engineの取得は不要です。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# .env のLLM/YuE2接続先を環境に合わせて編集
```

`start.sh`は`.env`があれば自動的に読み込みます。Pythonプロセス内で
`llama-cpp-python`を使う任意のローカルLLMバックエンドが必要な場合は、次をインストールします。
後述の独立した`llama-server`を使う構成では、Momo Songのvenvへの追加導入は不要です。

```bash
.venv/bin/pip install -r requirements-local-llm.txt
```

背景画像を同じGPUでローカル生成する場合（任意）:

```bash
.venv/bin/pip install -r requirements-image.txt
# .envで IMAGE_BACKEND=local を設定
```

画像エンジンは`IMAGE_ENGINE`で切り替えます。既定の`sdxl`はSDXL＋LCM-LoRA、`iris`は
Iris-3B＋4-step Turbo LoRAです。`iris`では作詞LLMへの画像プロンプト指示も英語の説明文向けに切り替わり、
UIの縦横比のまま約1MP（16:9なら1344×768）で生成します。導入は`tools/setup_iris.sh`です。
画像生成が有効なら、UIの「表示パラメータ → 画像エンジン」で曲ごとに切り替えられます（`IMAGE_ENGINE`は既定値）。

画像を生成しない場合は`IMAGE_BACKEND=off`のままで構いません。リモート画像APIのPNG仕様、
ローカル画像エンジン（SDXL／Iris）の設定、LLM要件は
[外部サービス要件](docs/EXTERNAL_SERVICES.md)にまとめています。
RTX PRO 4000 Blackwellでは、YuE2待機中との共存状態で896×512をウォーム平均約3.72秒、
GPU使用量の増分約5.8GiBで生成できました。詳細は
[画像生成の実測](docs/IMAGE_PERFORMANCE.md)を参照してください。

LLM作詞、YuE2音楽生成、背景画像、レスポンス化を含む全フローは、完成音声に対して約2.24倍速、
3分曲換算で約80〜81秒でした。計測条件と内訳は
[全生成フローの実測](docs/FULL_FLOW_PERFORMANCE.md)を参照してください。

Gemma 4 E2BをCPU版`llama-server`のOpenAI互換APIとして使うこともできます。i5-12400Fの
CPU native buildではprompt 146 token/s、生成21 token/s、実作詞フロー約31秒を確認しています。
[CPU LLM実測](docs/CPU_LLM_PERFORMANCE.md)も参照してください。

外部LLMが停止している場合だけCPU版へ切り替えるには、`.env`で
`LLM_FALLBACK_ENABLED=true`、`LLM_FALLBACK_SERVER_BIN`、`LLM_FALLBACK_MODEL_PATH`を設定します。
設定例と動作条件は[外部サービス構成](docs/EXTERNAL_SERVICES.md)を参照してください。

楽譜PDF出力を使う場合(任意):

```bash
./tools/setup_score_renderer.sh   # SheetSage2レンダラ取得 + Playwright/Chromium導入
```

## 1台のPCで全機能を動かす構成

音楽生成、作詞LLM、背景画像生成、Web UIはすべて1台のPCで実行できます。
検証時はRTX PRO 4000 Blackwell 24GBを使い、次の構成で動作させました。

```text
ブラウザ
  └─ Momo Song v5                  http://127.0.0.1:64654
       ├─ Gemma 4 E4B llama-server   http://127.0.0.1:64651/v1
       ├─ YUE2-Refined-Engine        http://127.0.0.1:8002
       └─ ローカルDiffusers          Momo Songプロセス内（ポートなし）

任意の障害時経路
  └─ Gemma 4 E2B CPU fallback     http://127.0.0.1:64650/v1
```

### 1. ローカルLLMを起動

検証では、`llama.cpp`の`llama-server`とGemma 4 E4B Q4_K_Mを使用しました。
パスとGPU番号は環境に合わせて変更してください。`CUDA_VISIBLE_DEVICES=1`を指定すると、
その物理GPUは各プロセス内で`cuda:0`として見えます。

```bash
LLAMA_SERVER_BIN=/path/to/llama.cpp/build/bin/llama-server
GEMMA_MODEL_PATH=/path/to/gemma-4-E4B-it-Q4_K_M.gguf

CUDA_VISIBLE_DEVICES=1 "$LLAMA_SERVER_BIN" \
  --model "$GEMMA_MODEL_PATH" \
  --host 127.0.0.1 \
  --port 64651 \
  --n-gpu-layers 999 \
  --main-gpu 0 \
  --ctx-size 8192 \
  --parallel 1 \
  --cache-type-k q4_0 \
  --reasoning off \
  --jinja
```

LLMをGPUに常駐させない場合は、[CPU LLM実測](docs/CPU_LLM_PERFORMANCE.md)の
Gemma 4 E2B構成を通常のLLMまたはフォールバックとして利用できます。

### 2. 1台構成用の`.env`

次の設定で、LLMとYUE2-Refined-Engineはループバック経由、画像はローカル推論になります。

```dotenv
MOMO_HOST=127.0.0.1
MOMO_PORT=64654

LLM_API_URL=http://127.0.0.1:64651/v1
LLM_API_KEY=local-not-required
LLM_MODEL=unsloth/gemma-4-E4B-it-GGUF:Q4_K_M
LLM_REQUEST_TIMEOUT=120

YUE2_API_URL=http://127.0.0.1:8002
# YUE2_DIR=/absolute/path/to/YUE2-Refined-Engine

# 検証機で使用した物理GPU番号。利用環境に合わせて変更する。
CUDA_VISIBLE_DEVICES=1

IMAGE_BACKEND=local
# UIの画像エンジン既定値。irisを使う場合は tools/setup_iris.sh で導入
IMAGE_ENGINE=sdxl
IMAGE_MODEL_ID=Linaqruf/animagine-xl-2.0
IMAGE_LCM_LORA_ID=latent-consistency/lcm-lora-sdxl
IMAGE_CPU_OFFLOAD=true
IMAGE_STEPS=4
IMAGE_GUIDANCE_SCALE=1.0
```

CPUフォールバックも同時に有効化する場合は、上記に次を追加します。

```dotenv
LLM_FALLBACK_ENABLED=true
LLM_FALLBACK_SERVER_BIN=/path/to/llama.cpp/build-cpu-native/bin/llama-server
LLM_FALLBACK_MODEL_PATH=/path/to/gemma-4-E2B-it-Q4_K_M.gguf
LLM_FALLBACK_API_URL=http://127.0.0.1:64650/v1
LLM_FALLBACK_MODEL=local-gemma
LLM_FALLBACK_THREADS=6
```

Gemma 4 E4Bを起動せず、CPU版Gemma 4 E2Bだけを使う場合は、上記の
`LLM_API_URL`と`LLM_MODEL`も次の値へ置き換えます。この構成では、初回接続時に
CPU版`llama-server`が自動起動します。

```dotenv
LLM_API_URL=http://127.0.0.1:64650/v1
LLM_MODEL=local-gemma
LLM_FALLBACK_ENABLED=true
```

### 3. Gemma 4 E2BをCPU実行する最小VRAM構成

Gemma 4 E4BをGPUで動かさず、Gemma 4 E2B Q4_K_MをCPUフォールバックとして
使用する場合、LLMのVRAM使用量はほぼ0にできます。この場合の設計上の最小GPUは
**12GB級**です。

| 処理 | VRAM目安 |
|---|---:|
| Gemma 4 E2B CPU | ほぼ0GB |
| YuE2 `fast-lowvram` | ピーク約9GB |
| ローカル画像生成（SDXL） | 画像生成フェーズの増分約5.8GB |
| ローカル画像生成（Iris int8） | 画像生成フェーズのピーク約7.8GB |
| 設計上の最小GPU | 12GB級 |
| 安全余裕を含む推奨 | 16GB以上 |
| 全フロー実測済み | 24GB |

YuE2と画像生成は直列実行するため、上記の約9GBと画像生成分を同時に
確保するわけではありません。ただし、12GB GPUでの音楽・画像を含む全フローは未実測です。
IrisのCPU offloadは重みのピン留めコピー約7.2GiBをシステムRAMに常駐させます。
実運用ではドライバメモリや一時バッファを考慮し、16GB以上を推奨します。
また、CPU LLMと画像モデルのCPU offloadには別途システムRAMが必要です。

12GB級GPUを使う場合は、`.env`で次を指定します。

```dotenv
YUE2_PROFILE=fast-lowvram
YUE2_MEMORY_BUDGET_GIB=12

IMAGE_BACKEND=local
IMAGE_CPU_OFFLOAD=true
IMAGE_STEPS=4
IMAGE_GUIDANCE_SCALE=1.0
```

既定の`YUE2_PROFILE=fast`は音楽生成だけでVRAMピークが約15GBに達するため、
12GB級GPUでは使用せず、`fast-lowvram`へ切り替えてください。

### 4. 音楽・画像・Web UIを起動

別ターミナルで次を実行します。この節のYuE2構成では `yue2` を明示します。
`start.sh yue2` はYUE2-Refined-Engineを自動起動し、モデルの準備完了後に
Momo Songを起動します。背景画像モデルは初回の画像生成時に遅延ロードされます。

```bash
./start.sh yue2
```

検証した実行順序は「LLMによる作詞→YuE2による音楽生成→ローカル画像エンジンによる背景画像生成」です。
YuE2と画像生成を直列化することでVRAMピークの重なりを避け、画像生成後はCPU offloadで
画像モデルをCPU側へ戻します。検証時の処理時間とVRAM使用量は
[全生成フローの実測](docs/FULL_FLOW_PERFORMANCE.md)と[ローカル背景画像生成の実測](docs/IMAGE_PERFORMANCE.md)を参照してください。

## 起動

### Windows（Flash）

Windows では Python 3.12 と PowerShell を用意し、リポジトリのルートで次を実行します。
セットアップはMomo SongのPython環境と、公式Windowsインストーラーによる
ACE Music V1 Flash本体・モデルの導入を行います。

```powershell
.\setup_flash_windows.ps1
# .env の LLM_API_URL / LLM_API_KEY / LLM_MODEL を設定
.\start_flash_windows.ps1
```

既にFlashを導入済みなら、`-SkipFlashDownload` を指定できます。
背景画像生成も使えます。既定は `.env` の `IMAGE_BACKEND=off` です。
リモート画像APIを使う場合は `IMAGE_BACKEND=remote` と `IMAGE_API_URL` を設定します。
この場合、追加のPythonパッケージは不要です。
ローカルSDXL画像生成を使う場合は `.\setup_flash_windows.ps1 -WithLocalImages` で
画像依存パッケージを導入し、`.env` で `IMAGE_BACKEND=local` と `IMAGE_ENGINE=sdxl` を設定します。
画像モデルは初回生成時に取得されます。Windowsでのローカル画像生成は実機未検証です。
Windowsの起動スクリプトはFlash専用です。YuE2の起動処理は含みません。
PowerShellのスクリプト実行が禁止されている環境では、実行ポリシーを確認してください。

### Linux（YuE2 / Flash）

YUE2-Refined-Engineだけをバックグラウンドで起動する場合:

```bash
./start_yue2_server.sh
# ログの確認
tail -f yue2_api_server.log
```

YUE2-Refined-Engineの起動からMomo Songの起動まで一括で行う場合:

```bash
./start.sh          # 引数・MOMO_MUSIC_BACKENDがなければ対話端末で選択、非対話ではYuE 2
./start.sh yue2     # YuE 2を直接選択
./start.sh flash    # ACE Music V1 Flashを直接選択
# ブラウザで http://localhost:64654
```

選択するのは起動時です。Web UI上では音楽サーバーを切り替えません。
切り替えるにはMomo Songを停止し、別の引数で再起動してください。
既に使用中の `MOMO_PORT` では2つ目のWeb UIを起動できません。

環境変数は [.env.example](.env.example) を参照してください。
Webアプリ自身の生存確認は `http://localhost:64654/health` で行えます。

`MOMO_MUSIC_BACKEND=yue2` または `flash` を `.env` に設定して既定の選択を固定できます。
Flashを選ぶと、起動済みの互換APIを再利用します。ローカル既定の接続先では、必要に応じて
公式の `acemusic service start` と ACE-Music-V1-refine を起動し、準備完了後にWeb UIを起動します。
Flash本体と重みを自動導入するには、初回だけ `./setup_flash.sh` を実行してください。
公式インストーラーが本体・Python実行環境・GPUに合う重みを取得します。
取得先はリポジトリ内の `.flash-runtime/` で、数GBの空き容量とネット接続が必要です。
導入後は `./start.sh flash` で起動します。起動時に未導入ならエラーを表示します。
`MOMO_FLASH_BIN` で実行ファイル、`MOMO_FLASH_GPU` でGPU（既定は1）、
`MOMO_FLASH_REFINE_DIR` と `MOMO_FLASH_PYTHON` で互換APIの場所とPython、
`MOMO_FLASH_START_SCRIPT` でFlash本体の起動スクリプト、
`MOMO_FLASH_API_URL` で起動済みの互換API接続先を指定できます。
互換APIは `flash_adapter/` に同梱しています。
YuE 2の既存ジョブや固有の中間データを扱う場合はYuE 2を選択してください。

`start_yue2_server.sh`とYuE 2選択時の`start.sh`は、既にYuE2 APIが動いていればそのまま利用します。動いていない場合は、`YUE2_DIR`または
`YUE2_RUN_SCRIPT`で指定した起動スクリプトを実行します。未指定時は、このリポジトリと同じ階層にある
`YUE2-Refined-Engine/`を探索します。

## テスト

外部APIやGPUを使用しない基本テストは次のコマンドで実行できます。

```bash
.venv/bin/python -m unittest discover -s tests -v
```

実際の楽曲生成を含む確認には、別途YuE2 APIと作詞LLM APIが必要です。

## セキュリティ上の注意

このアプリにはユーザー認証や生成回数制限がありません。既定では`127.0.0.1`だけで待ち受けます。
インターネットへ直接公開せず、必要な場合は認証・アクセス制限を備えたリバースプロキシの内側で運用してください。

## YuE2向けプロンプトについて

- styleは「言語, ジャンル形容, ボーカルの性格, 楽器の質感, フレージング, BPM」の**記述文**
  (タグ羅列ではない)をLLMに生成させ、サーバ側でBPM/キー/言語を合成します
- 歌詞は `[Verse]/[Chorus]/[Bridge]/[Outro]` タグ付き。**行数がほぼ曲の長さ**になります(1行≒8秒)
- インストゥルメンタルは「ボーカル関連語を一切含まない肯定形の器楽記述+`[Instrumental]`歌詞」方式
  (否定形の"no vocals"より安定することをASR検証で確認)。さらに`MOMO_ASR_PYTHON`設定時は
  生成後に歌声を自動検査し、検出時は再生成します

## ライセンス

本リポジトリのソースコードの著作権者: © 2026 YUZUKI (animede)。著作権表示と [NOTICE](NOTICE) の内容は、Apache-2.0 第4条に基づき再配布時も保持してください。

- 本リポジトリのコード: [Apache License 2.0](LICENSE)
- `static/*.png`: 本プロジェクトの配布用画像素材（再配布確認済み）
- 同梱の abcjs: MIT。その他は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照
- YuE2/SheetSage2のモデル重みは本リポジトリに含まれません(CC BY-NC 4.0、各上流の条件に従ってください)

変更履歴は [CHANGELOG.md](CHANGELOG.md)、v5.0.0の公開文面は
[リリースノート案](docs/RELEASE_NOTES_v5.0.0.md)、脆弱性の連絡方法は
[SECURITY.md](SECURITY.md)を参照してください。
公開前の確認状況は [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md) にまとめています。
