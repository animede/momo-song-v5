# Momo Song v5.0.0

Momo Song v5の最初の公開版です。OpenAI互換LLMによる作詞、
[YUE2-Refined-Engine](https://github.com/animede/YUE2-Refined-Engine)による作曲、
背景画像生成、再生と履歴管理を1つのWeb UIにまとめました。

## 主な機能

- YuE2による48kHz FLACの音楽生成
- ABC楽譜のテキスト／五線譜表示、編集後の再生成、同じ楽譜での別テイク
- 楽譜だけを先に作り、確認・編集してから音声化するワークフロー
- OpenAI互換LLMによる作詞と、CPU版Gemma 4 E2Bへの任意フォールバック
- ローカルDiffusersまたはPNG/JPEG/WebP対応APIによる背景画像生成
- インストゥルメンタル生成と任意のASR検査
- FLAC、歌詞、ABC楽譜をまとめた履歴ZIPダウンロード
- LLM、音楽、画像、Web UIを1台のPCで動かす構成例

## 必要なもの

- Python 3.11または3.12
- YUE2-Refined-Engineと、YuE2を実行できるBF16対応NVIDIA GPU
- OpenAI互換LLM API
- 背景画像生成、楽譜PDF出力、ASR検査は任意

セットアップとVRAM構成は[README](../README.md)を参照してください。
YuE2およびSheetSage2のモデル重みには非商用条件を含む別ライセンスが適用されます。
利用前に[第三者ライセンス通知](../THIRD_PARTY_NOTICES.md)を確認してください。

## 確認済みの経路

- 歌詞生成
- 通常曲とインストゥルメンタル曲の生成
- ローカル背景画像生成
- ABC楽譜のプラン、編集、再生成、別テイク
- PDF／SVG／PNGの楽譜出力
- FLAC、歌詞、ABCを含む履歴ZIP

## セキュリティ

本アプリはローカル利用を前提としており、ユーザー認証やリクエスト回数制限を備えていません。
既定の`127.0.0.1`待受のまま利用し、インターネットへ直接公開しないでください。
詳細は[セキュリティポリシー](../SECURITY.md)を参照してください。
