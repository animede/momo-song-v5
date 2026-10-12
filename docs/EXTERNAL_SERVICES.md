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
| `local` | 同じマシンでDiffusersのSDXL＋LCM-LoRAを実行します。 |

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

### local Diffusers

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

モデルおよびLoRAのライセンスはコードとは別です。公開・再配布前に各配布元の条件を確認してください。
RTX PRO 4000 Blackwellでの速度・VRAM・使用バージョンは
[ローカル背景画像生成の実測](IMAGE_PERFORMANCE.md)を参照してください。

## 障害時の動作

画像APIへの接続、画像プロンプト生成、ローカル推論のいずれかが失敗しても音楽生成結果は破棄せず、
`image_base64`を`null`として返します。フロントエンドは選択中の初期背景をそのまま使用します。
