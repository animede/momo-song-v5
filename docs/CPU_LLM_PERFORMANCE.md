# Gemma 4 E2B CPU LLMの実測

計測日: 2026-09-27

## 構成

| 項目 | 値 |
|---|---|
| CPU | Intel Core i5-12400F（6コア12スレッド） |
| RAM | 94GiB |
| llama.cpp | build 10448 (`ad1de39e0`)、CPU native build |
| モデル | `gemma-4-E2B-it-Q4_K_M.gguf` |
| モデルサイズ | 約2.9GiB（配布ファイル3.11GB） |
| 実行 | `llama-server`、CPUのみ、6 threads、context 8192 |
| 接続 | OpenAI互換`/v1/chat/completions` |

起動例:

```bash
CUDA_VISIBLE_DEVICES='' /path/to/build-cpu-native/bin/llama-server \
  -m /path/to/gemma-4-E2B-it-Q4_K_M.gguf \
  -ngl 0 -t 6 -c 8192 --jinja \
  --host 127.0.0.1 --port 64650
```

モデルロードは約3.38秒でした。Momo Song側は
`LLM_API_URL=http://127.0.0.1:64650/v1`を指定するだけで接続でき、Python版llama.cpp専用経路は
使用していません。

## CPUネイティブ版の単体性能

最初に使用したbuild 9859は、CMake設定で`GGML_AVX`、`GGML_AVX2`、`GGML_FMA`、
`GGML_AVX_VNNI`、`GGML_NATIVE`がすべて`OFF`でした。これはCPU比較に使用できないため、
`GGML_NATIVE=ON`（`-march=native`）のCPU専用ビルドを別ディレクトリに作成しました。

同一モデル、CPUのみ、物理コア数と同じ6 threadsでの`llama-bench`結果です。

| 指標 | 汎用ビルド | CPU native build | 改善率 |
|---|---:|---:|---:|
| Prompt processing（pp128） | 5.76 token/s | 146.28 token/s | 25.4倍 |
| Token generation（tg32） | 4.52 token/s | 21.19 token/s | 4.7倍 |

CPU native buildの作成例:

```bash
cmake -S /path/to/llama.cpp -B /path/to/llama.cpp/build-cpu-native \
  -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=OFF -DGGML_NATIVE=ON
cmake --build /path/to/llama.cpp/build-cpu-native \
  --target llama-bench llama-server -j6
```

## 最初のMomo Song実プロンプト結果（無効な比較値）

曲の意図分類、歌詞・style JSON生成、曲説明生成まで、Momo Songの実際の作詞フローを実行しました。

| 指標 | 実測値 |
|---|---:|
| 全LLMフロー | 2,363.133秒（39分23秒） |
| Prompt processing | 約5.5〜5.7 token/s |
| Token generation | 約3.0〜4.0 token/s |
| JSONパース | 成功 |

生成結果には日本語タイトル、日本語歌詞、英語のYuE2 style、曲説明が含まれました。ただし、歌詞は
指定した16〜20行に対して23行となり、各行へ不要な`[[...]]`が付きました。接続互換性は確認できましたが、
指示追従上の課題に加え、CPU最適化が無効なバイナリだったため、この時間をi5-12400Fの性能値として
扱ってはいけません。

長時間化の主因は、SIMD最適化が無効なビルド、長いreasoning出力、1リクエストの再試行です。
## CPU native buildでのMomo Song実作詞フロー

`reasoning off`、reasoning budget 0、単一スロット、6 threadsで、意図分類、歌詞・style JSON生成、
曲解説生成の3リクエストを実行しました。

| 指標 | 実測値 |
|---|---:|
| 全LLMフロー | 51.982秒 |
| 意図分類 | 5.636秒（prompt 154.13、生成19.75 token/s） |
| 歌詞・style生成 | 26.644秒（prompt 145.53、生成19.41 token/s） |
| 曲解説生成 | 19.608秒（prompt 155.88、生成20.52 token/s） |
| 歌詞 | 20行、JSONパース成功 |

旧ビルドの39分23秒に対して約45倍高速化しました。曲解説では指示に反して曲データのJSONを再掲したため、
小型モデル向けの解説プロンプト調整余地があります。

その後、生成済みのtitle、theme、atmosphere、genreから解説を組み立てる方式へ変更し、解説用の
3回目のLLM呼び出しを廃止しました。同じ入力での再計測は30.505秒で、変更前より21.477秒短縮しました。

単体性能はprompt 146 token/s、生成21 token/s、実作詞フローは約31秒でした。GPU版E4Bの約11秒より
遅いものの、外部LLMなしで動かすCPUフォールバックとして実用可能な範囲です。
