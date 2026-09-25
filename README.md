# Momo Song v5

歌詞生成(LLM)、**YuE2による作曲**、楽譜(ABC)の表示・編集・再生成、背景演出を統合したWebアプリケーションです。
[Momo Song v4](https://github.com/animede/momo-song-v4)(ACE-Step 1.5バックエンド)の後継で、バックエンドを
[YuE2](https://github.com/multimodal-art-projection/YuE) に置き換え、YuE2の「ホワイトボックス作曲」
(音声化前に楽譜を確認・編集できる)を活かした楽譜ワークフローを追加しています。

## 主な機能

- ローカル/リモートLLM(OpenAI互換API)による歌詞・曲解説の生成
- YuE2による作曲(48kHz FLAC)。作曲モード `full`(楽譜+コード) / `melody` / `off` を選択可能
- **楽譜パネル**: ABC記譜のテキスト編集とビジュアル五線譜表示(abcjs)の切り替え、
  「この楽譜で再生成」「同じ楽譜で別テイク」「楽譜のみ生成→確認して音声化」、楽譜PDF出力(任意機能)
- 生成が長さ上限で切り詰められた場合の警告表示、ABC方言(YuE2ネイティブ)の編集ルールチートシート
- インストゥルメンタル生成(検証済みのプロンプト戦略+任意のASR自動検査)
- 曲に合う背景画像の生成(任意)・音量/周波数連動の演出・ループ生成・履歴と一括ダウンロード

## 必要なもの

| 依存 | 必須/任意 | 備考 |
|---|---|---|
| [YuE2 APIサーバ](https://github.com/multimodal-art-projection/YuE) | 必須 | ACE-Step互換REST(このリポジトリと組で公開しているサーバ実装)。BF16対応NVIDIA GPU、VRAM実測9〜15GB |
| OpenAI互換LLM API | 必須 | 作詞用。Gemma系で動作確認(gemma-4-31B / gemma-4-E4B) |
| 画像生成API | 任意 | 未設定時はプレースホルダ画像 |
| faster-whisper入りvenv | 任意 | インスト生成のASR検査(`MOMO_ASR_PYTHON`) |
| SheetSage2レンダラ | 任意 | 楽譜PDF出力。`tools/setup_score_renderer.sh`で取得(**CC BY-NC 4.0**) |

## セットアップ

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # 接続先を編集して起動前に export するなど
```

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

## YuE2向けプロンプトについて

- styleは「言語, ジャンル形容, ボーカルの性格, 楽器の質感, フレージング, BPM」の**記述文**
  (タグ羅列ではない)をLLMに生成させ、サーバ側でBPM/キー/言語を合成します
- 歌詞は `[Verse]/[Chorus]/[Bridge]/[Outro]` タグ付き。**行数がほぼ曲の長さ**になります(1行≒8秒)
- インストゥルメンタルは「ボーカル関連語を一切含まない肯定形の器楽記述+`[Instrumental]`歌詞」方式
  (否定形の"no vocals"より安定することをASR検証で確認)。さらに`MOMO_ASR_PYTHON`設定時は
  生成後に歌声を自動検査し、検出時は再生成します

## ライセンス

- 本リポジトリのコード: [Apache License 2.0](LICENSE)
- 同梱の abcjs: MIT。その他は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照
- YuE2/SheetSage2のモデル重みは本リポジトリに含まれません(CC BY-NC 4.0、各上流の条件に従ってください)
