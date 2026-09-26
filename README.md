# Momo Song v5

> 現在の段階: 生成可能な初期完成版。公開に向けてセットアップ再現性と検証を整備中です。

歌詞生成(LLM)、**YuE2による作曲**、楽譜(ABC)の表示・編集・再生成、背景演出を統合したWebアプリケーションです。
[Momo Song v4](https://github.com/animede/momo-song-v4)(ACE-Step 1.5バックエンド)の後継で、バックエンドを
[YuE2](https://github.com/multimodal-art-projection/YuE) に置き換え、YuE2の「ホワイトボックス作曲」
(音声化前に楽譜を確認・編集できる)を活かした楽譜ワークフローを追加しています。

![Momo Song v5で生成曲を再生している画面](docs/images/momo-song-v5-playing.png)

## 主な機能

- ローカル/リモートLLM(OpenAI互換API)による歌詞・曲解説の生成
- YuE2による作曲(48kHz FLAC)。作曲モード `full`(楽譜+コード) / `melody` / `off` を選択可能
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
| [YuE2](https://github.com/multimodal-art-projection/YuE)対応APIサーバ | 必須 | ACE-Step互換REST。このアプリと組み合わせるAPIサーバ実装は公開準備中。BF16対応NVIDIA GPU、VRAM実測9〜15GB |
| OpenAI互換LLM API | 必須 | 作詞用。Gemma系で動作確認(gemma-4-31B / gemma-4-E4B) |
| 背景画像生成 | 任意 | `off` / PNG対応リモートAPI / ローカルDiffusers。無効・失敗時は選択中の初期背景を維持 |
| faster-whisper入りvenv | 任意 | インスト生成のASR検査(`MOMO_ASR_PYTHON`) |
| SheetSage2レンダラ | 任意 | 楽譜PDF出力。`tools/setup_score_renderer.sh`で取得(**CC BY-NC 4.0**) |

## セットアップ

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# .env のLLM/YuE2接続先を環境に合わせて編集
```

`start.sh`は`.env`があれば自動的に読み込みます。ローカルLLMを使う場合だけ、通常の依存関係の代わりに
次をインストールしてください。

```bash
.venv/bin/pip install -r requirements-local-llm.txt
```

背景画像を同じGPUでローカル生成する場合（任意）:

```bash
.venv/bin/pip install -r requirements-image.txt
# .envで IMAGE_BACKEND=local を設定
```

画像を生成しない場合は`IMAGE_BACKEND=off`のままで構いません。リモート画像APIのPNG仕様、
ローカルSDXL＋LCM-LoRAの設定、LLM要件は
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

## 起動

```bash
./start.sh    # YuE2サーバの起動確認→model_ready待ち→UI起動
# ブラウザで http://localhost:64654
```

環境変数は [.env.example](.env.example) を参照してください。
Webアプリ自身の生存確認は `http://localhost:64654/health` で行えます。

`start.sh`は、既にYuE2 APIが動いていればそのまま利用します。動いていない場合は、`YUE2_DIR`または
`YUE2_RUN_SCRIPT`で指定した起動スクリプトを実行します。未指定時は、このリポジトリと同じ階層にある
`yue2-api-server/`または`yue-2/`を探索します。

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

- 本リポジトリのコード: [Apache License 2.0](LICENSE)
- `static/*.png`: 本プロジェクトの配布用画像素材（再配布確認済み）
- 同梱の abcjs: MIT。その他は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照
- YuE2/SheetSage2のモデル重みは本リポジトリに含まれません(CC BY-NC 4.0、各上流の条件に従ってください)

公開前の確認状況は [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md) にまとめています。
