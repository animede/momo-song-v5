# Changelog

このプロジェクトの主な変更を記録します。

## [5.0.0] - Unreleased

Momo Song v5の初回公開候補版です。

### Added

- YUE2-Refined-Engineによる48kHz FLAC音楽生成
- ABC楽譜の表示、編集、再生成、別テイク生成
- OpenAI互換LLMによる作詞と、CPU版Gemmaへの任意フォールバック
- ローカルDiffusersまたはPNG/JPEG/WebP対応APIによる背景画像生成
- 背景画像エンジンの切替(`IMAGE_ENGINE=sdxl|iris`)。Iris-3B＋4-step Turbo LoRAでは、LLMが英語の説明文プロンプトを書き、UIの縦横比のまま約1MPで生成
- UIの画像エンジン選択（曲ごとに切替、ブラウザに記憶）と`GET /image_engines`
- 背景演出「音量リング十字」: 音量リングに、音量で明るさと太さが変わる照準線を重ねる
- インストゥルメンタル生成と任意のASR検査
- 生成履歴のFLAC・歌詞・ABC一括ZIPダウンロード
- 1台のPCでLLM・音楽・画像生成を動かす構成例
- YUE2-Refined-Engineを単独またはWebアプリと一括で起動するスクリプト

### Changed

- 音楽生成サーバの名称とセットアップ案内をYUE2-Refined-Engineへ統一
- Gemma 4 E2BをCPU実行する最小VRAM構成を文書化

### Fixed

- `HF_HUB_OFFLINE=1`でローカルSDXLのLCM-LoRA読み込みが失敗する問題を修正（重みファイル名を明示）

### Security

- 既定の待受先をループバックに限定
- リモート画像APIのpickle応答を廃止し、一般的な画像形式だけを受理
- 公開環境で認証なしに直接露出しないための運用上の注意を追加
