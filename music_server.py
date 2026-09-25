# music_server.py — Momo Song v5 (YuE2 backend)
from fastapi import FastAPI, Request, Form
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles
import io, base64, json
from openai_chat import  AsyncOpenAI
from create_image_world import create_image
from music import (
    music_generation, generate_song,
    yue2_run_task, YUE2_PLAN_ENDPOINT, YUE2_EDIT_ENDPOINT, YUE2_REGENERATE_ENDPOINT,
    extract_truncated,
    build_style_text,
)
from local_llm import release_local_model_async
import asyncio
import os
import re
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

app = FastAPI()
PROJECT_DIR = Path(__file__).resolve().parent
app.mount('/static', StaticFiles(directory=PROJECT_DIR / 'static'), name='static')


class HistorySong(BaseModel):
    title: str
    lyrics: str
    audio_base64: str
    abc: str | None = None


class HistoryDownload(BaseModel):
    songs: list[HistorySong]

a_client =AsyncOpenAI(
    base_url=os.getenv("LLM_API_URL", "http://127.0.0.1:64650/v1"),
    api_key=os.getenv("LLM_API_KEY", "local-not-required"),
    )
sdxl_url = os.getenv("IMAGE_API_URL", "http://127.0.0.1:64656")

# genre_tags.json を読み込む
with (PROJECT_DIR / "genre_tags.json").open("r", encoding="utf-8") as f:
    genre_tags = json.load(f)


@app.get('/')
async def read_index():
    return FileResponse(PROJECT_DIR / 'templates' / 'index.html')


def _safe_song_filename(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', title).strip().strip('.')
    return name[:120] or '無題'


@app.post('/download_history_zip')
async def download_history_zip(payload: HistoryDownload):
    if not payload.songs:
        return JSONResponse({'err': '生成済みの曲がありません'}, status_code=400)
    archive = io.BytesIO()
    used_names: dict[str, int] = {}
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as output:
        for song in payload.songs:
            base_name = _safe_song_filename(song.title)
            used_names[base_name] = used_names.get(base_name, 0) + 1
            suffix = '' if used_names[base_name] == 1 else f'_{used_names[base_name]}'
            filename = f'{base_name}{suffix}'
            try:
                encoded = song.audio_base64.split(',', 1)[-1]
                audio = base64.b64decode(encoded, validate=True)
            except (ValueError, base64.binascii.Error):
                return JSONResponse(
                    {'err': f'{song.title}の音声データが不正です'}, status_code=400
                )
            # YuE2はFLACを生成する
            output.writestr(f'{filename}.flac', audio)
            output.writestr(f'{filename}.txt', song.lyrics.encode('utf-8'))
            # 楽譜(ABC)があれば同梱する
            if song.abc:
                output.writestr(f'{filename}.score.abc', song.abc.encode('utf-8'))
    archive.seek(0)
    return StreamingResponse(
        archive,
        media_type='application/zip',
        headers={'Content-Disposition': "attachment; filename*=UTF-8''%E7%94%9F%E6%88%90%E3%81%97%E3%81%9F%E6%9B%B2.zip"},
    )

@app.post('/generate_lyrics')
async def generate(
    request: Request,
    user_input: str = Form(""),
    previouse_title: str = Form(""),
    no_vocal: bool = Form(False),
    # v5はリモートLLM既定。UIにバックエンド選択はないため既定値がそのまま使われる
    music_backend: str = Form("remote"),
    vocal_language: str = Form("ja"),
):
    if user_input is None or user_input.strip() == "":
        user_input = "おまかせで音楽を生成してください"

    # ボーカルなしの場合は、プロンプトにinstrumentalを追加
    if no_vocal:
        user_input = f"instrumental music, no vocal, {user_input}"
        print(f"ボーカルなしモード: プロンプトを'{user_input}'に変更しました")

    try:
        success, lyrics_dict, music_world, _ = await music_generation(
            user_input, genre_tags, previouse_title, music_backend,
            vocal_language, no_vocal,
        )
    except Exception as error:
        print(f"作詞処理中の予期しないエラー: {error}")
        return JSONResponse(
            {'err': f'LLMでの作詞に失敗しました: {error}'},
            status_code=502,
        )
    finally:
        if music_backend == "local_cpp":
            # 生成後はGPUメモリを解放する。
            await release_local_model_async()
    if not success:
        return JSONResponse(
            {'err': 'LLMが有効な歌詞データを返しませんでした'},
            status_code=502,
        )
    print("music_world=",music_world)
    print("lyrics_dict=",lyrics_dict)
    result=True
    return JSONResponse({"result":result,"lyrics_dict": lyrics_dict, "music_world":music_world})


def _placeholder_image(width: int, height: int) -> Image.Image:
    """画像生成に失敗した場合のプレースホルダ画像を作る。"""
    pil_image = Image.new('RGB', (width, height), color=(100, 150, 200))
    draw = ImageDraw.Draw(pil_image)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    text = "♪ Generated Music ♪"
    if font:
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
    else:
        text_width = len(text) * 10
        text_height = 20
    draw.text(((width - text_width) // 2, (height - text_height) // 2),
              text, fill=(255, 255, 255), font=font)
    print("デフォルト画像を生成しました")
    return pil_image


async def _safe_create_image(music_world, height, width):
    """画像生成の失敗（LLM/画像API停止など）を握りつぶして None を返す。"""
    try:
        return await create_image(sdxl_url, a_client, music_world, "text2image", "t2i", height, width)
    except Exception as error:
        print(f"画像生成に失敗しました（プレースホルダを使用します）: {error}")
        return None


def _image_to_base64(pil_image) -> str:
    buf = io.BytesIO()
    pil_image.save(buf, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()


def _audio_to_base64(audio_bytes: bytes) -> str:
    # YuE2の出力はFLAC。<audio>タグはFLAC再生に対応している。
    return 'data:audio/flac;base64,' + base64.b64encode(audio_bytes).decode()


@app.post('/generate_music')
async def generate_music(request: Request,
                         lyrics_dict: str = Form(...),
                         music_world: str = Form("{}"),
                         height: int = Form(976),
                         width: int = Form(1296),
                         no_vocal: bool = Form(False),
                         vocal_language: str = Form("ja"),
                         bpm: str = Form(""),
                         key_scale: str = Form(""),
                         seed: str = Form(""),
                         cot: str = Form("full"),
                         cfg_scale: str = Form(""),
                         abc: str = Form("")):
    # 注: v4にあった .replace(" ", "") は英語のstyle記述文や歌詞のスペースを壊すため廃止
    music_world = json.loads(music_world) if music_world.strip() else {}
    print("music_world=",music_world)
    lyrics_dict = json.loads(lyrics_dict)
    print("lyrics_dict=",lyrics_dict)
    print(f"no_vocal parameter received: {no_vocal}")
    print(f"cot={cot}, seed={seed}, cfg_scale={cfg_scale}")
    try:
        audio_task = asyncio.to_thread(
            generate_song, lyrics_dict, no_vocal, vocal_language,
            int(bpm) if bpm else None, key_scale or None,
            int(seed) if seed else None, cot,
            float(cfg_scale) if cfg_scale else None, abc or None,
        )
        image_task = _safe_create_image(music_world, height, width)
        (audio_bytes, task_id, abc_score, truncated), pil_image = await asyncio.gather(audio_task, image_task)

        # 画像生成に失敗した場合のフォールバック処理
        if pil_image is None:
            pil_image = _placeholder_image(width, height)
        image_base64 = _image_to_base64(pil_image)

    except Exception as e:
        print(f"音楽・画像生成中にエラーが発生しました: {e}")
        return JSONResponse({'err': f'音楽・画像生成に失敗しました: {str(e)}'}, status_code=500)
    audio_base64 = _audio_to_base64(audio_bytes)
    print("generate_music_result:lyrics_dict =", lyrics_dict)
    return JSONResponse({
        'lyrics_json': json.dumps(lyrics_dict, ensure_ascii=False, indent=2),
        'image_base64': image_base64,
        'audio_base64': audio_base64,
        'task_id': task_id,
        'abc_score': abc_score,
        'truncated': truncated,
    })


# ---------------- YuE2 楽譜ワークフロー（フロントからのプロキシ。CORS回避） ----------------

RENDER_DIR = PROJECT_DIR / "vendor" / "sheetsage2-render"
RENDER_PYTHON = Path(os.getenv("MOMO_RENDER_PYTHON",
                               str(PROJECT_DIR / ".venv-render" / "bin" / "python")))


@app.post('/score_render')
async def score_render(abc: str = Form(...), fmt: str = Form("pdf")):
    """ABC楽譜をPDF/SVG/PNGの譜面に描画する(SheetSage2レンダラ、モデル不要)。"""
    from fastapi.responses import Response
    import subprocess
    import tempfile
    if fmt not in {"pdf", "svg", "png"}:
        return JSONResponse({'err': 'fmt は pdf / svg / png を指定してください'}, status_code=422)
    if not RENDER_PYTHON.is_file() or not (RENDER_DIR / "render.py").is_file():
        return JSONResponse({'err': '楽譜レンダラが未セットアップです(.venv-render)'}, status_code=501)
    with tempfile.TemporaryDirectory() as tmp:
        abc_path = Path(tmp) / "score.abc"
        abc_path.write_text(abc, encoding="utf-8")
        out_dir = Path(tmp) / "out"
        proc = await asyncio.to_thread(
            subprocess.run,
            [str(RENDER_PYTHON), str(RENDER_DIR / "render.py"),
             "--abc", str(abc_path), "--score", fmt, "--output", str(out_dir)],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0:
            print(f"score_render failed: {proc.stderr[-500:]}")
            return JSONResponse({'err': f'楽譜の描画に失敗しました: {proc.stderr.strip()[-200:]}'},
                                status_code=422)
        files = sorted(out_dir.rglob(f"*.{fmt}"))
        if not files:
            return JSONResponse({'err': '描画結果が見つかりません'}, status_code=500)
        media = {"pdf": "application/pdf", "svg": "image/svg+xml", "png": "image/png"}[fmt]
        return Response(content=files[0].read_bytes(), media_type=media,
                        headers={"Content-Disposition": f"attachment; filename=score.{fmt}"})


@app.post('/score_plan')
async def score_plan(style: str = Form(...),
                     lyrics: str = Form(...),
                     cot: str = Form("full"),
                     vocal_language: str = Form("ja"),
                     bpm: str = Form(""),
                     key_scale: str = Form("")):
    """楽譜(ABC)のみ生成する。音声化は /generate_music に abc 付きで投入する。"""
    if cot not in {"full", "melody"}:
        return JSONResponse({'err': 'cot は full または melody を指定してください'}, status_code=422)
    full_style = build_style_text(style, vocal_language, False,
                                  int(bpm) if bpm else None, key_scale or None)
    payload = {"style": full_style, "lyrics": lyrics, "cot": cot}
    try:
        outcome = await asyncio.to_thread(
            yue2_run_task, YUE2_PLAN_ENDPOINT, payload, False
        )
    except Exception as e:
        print(f"楽譜生成中にエラーが発生しました: {e}")
        return JSONResponse({'err': f'楽譜生成に失敗しました: {str(e)}'}, status_code=500)
    return JSONResponse({
        'task_id': outcome['task_id'],
        'abc_score': outcome['abc_score'],
        'style': full_style,
        'truncated': extract_truncated(outcome['result']),
    })


@app.post('/score_edit')
async def score_edit(task_id: str = Form(...),
                     abc: str = Form(...),
                     seed: str = Form(""),
                     cfg_scale: str = Form("")):
    """既存タスクの楽譜(ABC)を編集して新規生成する。"""
    payload = {"task_id": task_id, "abc": abc}
    if seed:
        payload["seed"] = int(seed)
    if cfg_scale:
        payload["cfg_scale"] = float(cfg_scale)
    try:
        outcome = await asyncio.to_thread(
            yue2_run_task, YUE2_EDIT_ENDPOINT, payload, True
        )
    except Exception as e:
        print(f"楽譜編集再生成中にエラーが発生しました: {e}")
        return JSONResponse({'err': f'楽譜編集での再生成に失敗しました: {str(e)}'}, status_code=500)
    return JSONResponse({
        'task_id': outcome['task_id'],
        'audio_base64': _audio_to_base64(outcome['audio_bytes']),
        'abc_score': outcome['abc_score'],
        'parent_task_id': task_id,
        'truncated': extract_truncated(outcome['result']),
    })


@app.post('/score_regenerate')
async def score_regenerate(task_id: str = Form(...),
                           seed: str = Form("")):
    """同じ楽譜(保存済みプラン)で別テイクを生成する。"""
    payload = {"task_id": task_id}
    if seed:
        payload["seed"] = int(seed)
    try:
        outcome = await asyncio.to_thread(
            yue2_run_task, YUE2_REGENERATE_ENDPOINT, payload, True
        )
    except Exception as e:
        print(f"別テイク生成中にエラーが発生しました: {e}")
        return JSONResponse({'err': f'別テイク生成に失敗しました: {str(e)}'}, status_code=500)
    return JSONResponse({
        'task_id': outcome['task_id'],
        'audio_base64': _audio_to_base64(outcome['audio_bytes']),
        'abc_score': outcome['abc_score'],
        'parent_task_id': task_id,
        'truncated': extract_truncated(outcome['result']),
    })


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(
        'music_server:app',
        host=os.getenv('MOMO_HOST', '127.0.0.1'),
        port=int(os.getenv('MOMO_PORT', '64654')),
        reload=os.getenv('MOMO_RELOAD', '0') == '1',
    )
