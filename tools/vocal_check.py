"""音声ファイルに歌声が含まれるかをASR(faster-whisper small)で判定する。

インストゥルメンタル生成のゲートとして music.py からサブプロセス実行される。
標準出力にJSON {"vocal": bool, "chars": int, "voiced_seconds": float} を返す。
faster-whisper が入った別venvのpythonで実行すること(MOMO_ASR_PYTHON)。
"""
import json
import sys

from faster_whisper import WhisperModel


def main() -> None:
    path = sys.argv[1]
    model = WhisperModel("small", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(path, vad_filter=True)
    text, voiced = "", 0.0
    for seg in segments:
        text += seg.text
        voiced += seg.end - seg.start
    chars = len(text.strip())
    # 幻聴対策: ある程度の文字数と有声時間が両方ある場合のみ「歌声あり」
    print(json.dumps({"vocal": chars > 10 and voiced > 5.0,
                      "chars": chars, "voiced_seconds": round(voiced, 1)}))


if __name__ == "__main__":
    main()
