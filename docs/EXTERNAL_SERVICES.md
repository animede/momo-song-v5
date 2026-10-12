# 外部サービス要件

Momo Song v5は、音楽生成サーバ
[YUE2-Refined-Engine](https://github.com/animede/YUE2-Refined-Engine)とOpenAI互換LLMを
必須サービスとして使用します。背景画像生成は任意です。

## OpenAI互換LLM

次のOpenAI互換エンドポイントが必要です。

- `POST /v1/chat/completions`
- system/userメッセージを受け付けること
- `choices[0].message.content`にUTF-8テキストを返すこと
- JSON形式を指示した場合に、JSONまたはMarkdownのJSONコードブロックを返せること

接続先は`LLM_API_URL`、モデルは`LLM_MODEL`、必要なら認証キーを`LLM_API_KEY`に設定します。
Gemma 4 31BおよびGemma 4 E4BのOpenAI互換サーバで動作確認しています。
Gemma 4 E2B Q4_K_MをCPU native buildの`llama-server`で実行すると、i5-12400Fで
prompt 146 token/s、生成21 token/s、実作詞フロー約31秒を確認しています。詳細は
[Gemma 4 E2B CPU LLMの実測](CPU_LLM_PERFORMANCE.md)を参照してください。

`LLM_FALLBACK_ENABLED=true`とし、`LLM_FALLBACK_SERVER_BIN`および
`LLM_FALLBACK_MODEL_PATH`を設定すると、通常のLLM APIが接続不能またはタイムアウトした場合だけ、
CPU版`llama-server`を自動起動して同じリクエストを再送します。認証エラーや不正リクエストでは
フォールバックしません。自動起動したプロセスはMomo Song終了時に停止します。

## 背景画像

`IMAGE_BACKEND`で動作を選びます。

| 値 | 動作 |
|---|---|
| `off` | 画像を生成せず、UIで選択中の初期背景を維持します。公開版の既定値です。 |
| `remote` | `IMAGE_API_URL`の画像APIを利用します。 |
| `local` | 同じマシンで`IMAGE_ENGINE`の画像エンジンを実行します。 |

### 画像エンジン (`IMAGE_ENGINE`)

画像エンジンは、生成に使うモデルと、作詞LLMに画像プロンプトを書かせる形式の両方を決めます。
Momo Songは、エンジンに合わせてLLMへの指示文とプロンプトの受け取り方を切り替えます。

| 値 | モデル | LLMが書くプロンプト | 生成サイズ（`local`時） |
|---|---|---|---|
| `sdxl`（既定） | SDXL＋LCM-LoRA | SDタグ列（`prompt`、`prompt_2`、`negative_prompt`）。品質語`masterpiece, best quality`を含む | UIの要求サイズそのまま（16:9は896×512） |
| `iris` | Iris-3B＋4-step Turbo LoRA | 画風指定（`IMAGE_ART_STYLE`）で始まる英語の説明文1〜3文。negativeなし | UIの縦横比を保ち約1MP、16の倍数（16:9は1344×768、4:3は1152×864） |

`iris`は説明文を読むテキストエンコーダ（Qwen3-VL、最大300トークン）を使うため、構図や人物の位置の指示が
SDXL（CLIP、77トークンで切り捨て）より正確に反映されます。Turbo LoRAはガイダンスを重みに焼き込んでいるため、
`IMAGE_STEPS`、`IMAGE_GUIDANCE_SCALE`、negative promptは`iris`では使いません。

`remote`でも`IMAGE_ENGINE`はプロンプト形式を決めます。リモートサーバのモデルに合わせて設定してください。

#### UIでの切り替え

`IMAGE_ENGINE`は既定値です。画像生成が有効な場合、UIの「生成パラメータ → 表示パラメータ → 画像エンジン」で
曲ごとにエンジンを選べます。選択はブラウザに記憶されます。

- UIは`GET /image_engines`で選択肢を取得します。応答は`backend`、`default`（`IMAGE_ENGINE`）、
  `engines`（`key`、`label`、`available`）です。`local`では導入済みのエンジンだけが`available`になり、
  `remote`ではプロンプト形式の選択として全エンジンを出します。`IMAGE_BACKEND=off`では選択欄を表示しません。
- `POST /generate_music`の`image_engine`（`sdxl`／`iris`、空なら既定値）が、その曲の画像エンジンです。
  それ以外の値は422を返し、音楽生成も行いません。
- `local`のエンジンは初回使用時に読み込み、以後はプロセス内に保持します。両方を使うと両方のメモリを使います
  （`IMAGE_CPU_OFFLOAD=true`ならGPU上には生成中のエンジンだけが載ります）。

### remote API

`POST {IMAGE_API_URL}/generate/`へmultipart formで以下を送ります。

- `pipeline=t2i`
- `prompt`、`prompt_2`、`negative_prompt`、`negative_prompt_2`
- `width`、`height`
- `num_inference_steps`、`guidance_scale`
- `freeu=false`、`auto_seed=false`

成功時は画像本体を返してください。対応するContent-Typeは`image/png`、`image/jpeg`、`image/webp`です。
公開版はネットワークから受信したpickleを復元しません。旧サーバの
`application/octet-stream`＋pickle応答は、任意コード実行を防ぐため非対応です。

### local SDXL (`IMAGE_ENGINE=sdxl`)

最初に任意依存を導入します。

```bash
.venv/bin/pip install -r requirements-image.txt
```

既定値は`Linaqruf/animagine-xl-2.0`と`latent-consistency/lcm-lora-sdxl`、4 steps、
guidance scale 1.0です。モデルは初回生成時に遅延ロードされます。`IMAGE_MODEL_ID`には
Hugging FaceのモデルIDまたはローカルの単一`.safetensors`ファイルを指定できます。
`IMAGE_LCM_LORA_ID`にHugging FaceのIDを指定した場合は、リポジトリ内の重みファイル名
`IMAGE_LCM_LORA_WEIGHT_NAME`（既定`pytorch_lora_weights.safetensors`）を明示して読み込みます。
これにより、取得済みキャッシュから`HF_HUB_OFFLINE=1`で起動できます。

RTX PRO 4000 BlackwellのようにYuE2と画像生成が同じGPUを共有する場合、Momo Song v5は
YuE2の音声生成完了後に画像を生成し、推論時のVRAMピークを重ねません。さらに既定では
CPU offloadを有効にします。標準画像サイズは16:9が896×512、4:3が768×576です。

### local Iris (`IMAGE_ENGINE=iris`)

最初に任意依存とiris3bパッケージを導入します。`--download`を付けるとモデル重み
（Iris-3B本体約12GB、Turbo LoRA約0.5GB、Qwen3-VL-4B-Instruct約8GB）も事前取得します。

```bash
tools/setup_iris.sh --download
```

```dotenv
IMAGE_BACKEND=local
IMAGE_ENGINE=iris
IMAGE_CPU_OFFLOAD=true
```

| 変数 | 既定値 | 意味 |
|---|---|---|
| `IRIS_CHECKPOINT` | `speridlabs/iris-3b` | Hugging Face IDまたは`model.safetensors`と`config.yaml`のあるディレクトリ。IDの場合はT2I本体だけを取得 |
| `IRIS_LORA` | `pentacoxian-dev/iris-3b-turbo-lora` | Turbo LoRA。`owner/repo[:name]`またはローカルの`.safetensors` |
| `IRIS_QUANTIZE` | `int8` | `int8`はDiT幹とテキストエンコーダを重みint8化（VRAMほぼ半減、約15%遅い）。`none`はbf16 |
| `IRIS_IMAGE_AREA` | `1048576` | 目標画素数。Turbo LoRAの蒸留解像度（1024²）付近を推奨 |
| `IRIS_TEXT_ENCODER` | （チェックポイントの設定） | Qwen3-VL-4B-Instructの差し替え先。fp8版や単一ファイル版は使用不可 |
| `IRIS_CODE_DIR` | （なし） | iris3bをpip導入せず、iris-3b-turboのチェックアウトから読む場合のパス |
| `IMAGE_ART_STYLE` | `anime-style illustration` | LLMに書かせる説明文の書き出し（画風） |

`IMAGE_CPU_OFFLOAD=true`では、重みのピン留めコピーをCPUメモリに保持し、生成時だけGPUへ転送します。
推論中に重みは変化しないため、生成後はGPU上の重みを解放するだけで、GPUからCPUへの転送は行いません。
このためシステムRAMを約7.2GiB（int8時）使用します。モデルは初回生成時に遅延ロードされます。
実測は[ローカル背景画像生成の実測](IMAGE_PERFORMANCE.md#iris-3b-turbo)を参照してください。

モデルおよびLoRAのライセンスはコードとは別です。公開・再配布前に各配布元の条件を確認してください。
RTX PRO 4000 Blackwellでの速度・VRAM・使用バージョンは
[ローカル背景画像生成の実測](IMAGE_PERFORMANCE.md)を参照してください。

## 障害時の動作

画像APIへの接続、画像プロンプト生成、ローカル推論のいずれかが失敗しても音楽生成結果は破棄せず、
`image_base64`を`null`として返します。フロントエンドは選択中の初期背景をそのまま使用します。
