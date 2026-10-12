# Momo Song v5 公開前チェックリスト

最終更新: 2026-10-12

## 完了

- [x] Apache License 2.0と第三者ライセンス通知を同梱
- [x] `.env`、ログ、仮想環境、取得したレンダラをGit管理から除外
- [x] リポジトリ内の秘密情報らしき文字列を確認（実キーの混入なし）
- [x] `.env`の自動読み込みとYuE2接続先の設定を整理
- [x] 任意のローカルLLM依存を基本インストールから分離
- [x] 外部サービス不要の単体テストとCIを追加
- [x] 未認証のままインターネットへ直接公開しない注意をREADMEへ記載
- [x] `static/*.png`は再配布可能であることをプロジェクト管理者が確認
- [x] 公開用のメイン画面スクリーンショットをREADMEへ追加
- [x] 画像生成失敗時は単色プレースホルダではなく選択中の初期背景を維持
- [x] リモート画像応答のpickle復元を廃止し、PNG/JPEG/WebPに限定
- [x] 任意のローカルSDXL＋LCM-LoRA依存を基本インストールから分離
- [x] NVIDIA GPU/VRAM、Python、CUDAなどの実測環境を記録
- [x] 初回公開バージョンをv5.0.0に決定し、CHANGELOGを作成
- [x] セキュリティ連絡方法と公開時の配置条件を記載
- [x] 新規Python 3.12 venvへ基本依存を導入し、構文検査・単体テスト・Web起動を確認
- [x] 歌詞生成、通常曲、インスト曲、ローカル画像、楽譜編集、別テイク、履歴ZIPを一巡
- [x] SheetSage2レンダラでPDF/SVG/PNG出力を確認
- [x] `HF_HUB_OFFLINE=1`でローカルSDXLのLCM-LoRAを読み込めることを確認（修正前は失敗を再現）
- [x] 画像エンジン切替（`IMAGE_ENGINE`、UI選択、`GET /image_engines`）を単体テストと実サーバで確認

## 公開前に確認すること

- [ ] YUE2-Refined-Engineのプラン編集修正を公開し、対応コミットをREADMEに固定
- [ ] モデル未取得の別環境でREADMEどおりの全セットアップを再現
- [ ] `v5.0.0`タグとGitHub Releaseを作成
- [ ] 公開先リポジトリの説明、トピック、問い合わせ先を設定

## 任意機能の確認

- [x] 背景画像API停止時に選択中の初期背景を維持することを単体テストで確認
- [ ] PNG対応リモート画像APIとの実生成を確認
- [x] RTX PRO 4000 BlackwellでローカルSDXL＋LCM-LoRAの速度とVRAMを計測
- [x] RTX PRO 5000 BlackwellでローカルIris-3B Turboの速度とVRAMを計測
- [ ] 24GB GPUでYuE2 `fast`とIris-3B Turboを同居させた全フローを計測
- [ ] モデル未取得の環境で`tools/setup_iris.sh --download`からIrisの初回生成までを再現
- [ ] `MOMO_ASR_PYTHON`設定時のインストゥルメンタルASR検査を確認
- [ ] ローカルLLM用`requirements-local-llm.txt`とGGUFモデル設定を確認

## GitHub公開時の設定案

- Description: `Local-first AI songwriting UI for lyrics, YuE2 music generation, editable ABC scores, and background art.`
- Topics: `music-generation`, `yue2`, `generative-ai`, `local-ai`, `abc-notation`, `fastapi`
- Release title: `Momo Song v5.0.0`
- Release本文: [RELEASE_NOTES_v5.0.0.md](RELEASE_NOTES_v5.0.0.md)

公開順序は、YUE2-Refined-Engineの修正公開、READMEの互換コミット更新、
Momo Songの公開コミット、`v5.0.0`タグ、GitHub Releaseの順とします。
