import json
import os
import re
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

BASE = os.getenv("FLASH_URL", "http://127.0.0.1:23765")
DB = Path(os.getenv("REFINE_DB", Path(__file__).with_name("jobs.sqlite3")))
FORMATS = {"mp3", "wav", "flac"}


@asynccontextmanager
async def lifespan(app):
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, ids TEXT, format TEXT)")
    async with httpx.AsyncClient(base_url=BASE, timeout=60, trust_env=False) as client:
        app.state.flash = client
        yield


app = FastAPI(title="ACE-Music-V1-refine", lifespan=lifespan)


def valid_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        raise HTTPException(422, "Invalid task ID")
    return value


async def upstream(method, path, *, body=None, params=None, stream=False, headers=None):
    client = app.state.flash
    try:
        response = await client.send(client.build_request(method, path, json=body, params=params, headers=headers),
                                     stream=stream)
    except httpx.RequestError as exc:
        raise HTTPException(503, "Flash backend is unavailable") from exc
    if not response.is_success and response.status_code != 416:
        await response.aclose()
        code = response.status_code if 400 <= response.status_code < 500 else 502
        raise HTTPException(code, f"Flash returned HTTP {response.status_code}")
    if stream:
        forwarded = {key: response.headers[key] for key in
                     ("content-type", "content-length", "content-range", "accept-ranges")
                     if key in response.headers}
        return StreamingResponse(response.aiter_raw(), status_code=response.status_code,
                                 headers=forwarded, background=BackgroundTask(response.aclose))
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(502, "Invalid Flash JSON response") from exc


def envelope(data):
    return {"code": 200, "data": data, "error": None}


def session_path(job):
    return "/api/sessions/" + valid_id(job)


async def submit(options, fmt):
    if fmt not in FORMATS:
        raise HTTPException(422, "Supported audio formats: mp3, wav, flac")
    session = await upstream("POST", "/api/sessions", body=options)
    task = valid_id(session["id"])
    ids = [valid_id(item) for item in session.get("batch") or [task]]
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("INSERT INTO jobs VALUES (?, ?, ?)", (task, json.dumps(ids), fmt))
    return envelope({"task_id": task, "status": 0})


def translate(payload, *, momo=False, plan=False):
    caption = payload.get("style" if momo else "prompt") or payload.get("caption")
    if not isinstance(caption, str) or not caption.strip():
        raise HTTPException(422, "A style or prompt is required")
    if payload.get("task_type", "text2music") not in ("text2music", "", None):
        raise HTTPException(422, "Use ACE-Step for cover/repaint and other audio editing tasks")
    if any(payload.get(key) for key in ("reference_audio", "src_audio", "reference_audio_path", "src_audio_path")):
        raise HTTPException(422, "Reference audio requires the original ACE-Step server")
    options = {"caption": caption, "lyrics": payload.get("lyrics") or ""}
    if payload.get("instrumental") or payload.get("no_vocal") or options["lyrics"] == "[Instrumental]":
        options["lyrics"] = ""
    if payload.get("vocal_language") not in (None, "", "auto", "unknown"):
        options["caption"] += f", vocal language: {payload['vocal_language']}"
    for source, target in (("audio_duration", "duration"), ("duration", "duration"), ("seed", "seed"),
                           ("bpm", "bpm"), ("batch_size", "batch")):
        value = payload.get(source)
        if value not in (None, ""):
            try:
                number = float(value) if target == "duration" else int(value)
            except (ValueError, TypeError, OverflowError) as exc:
                raise HTTPException(422, f"Invalid {source}") from exc
            if target == "duration" and not 0 < number <= 600:
                if number == -1:
                    continue
                raise HTTPException(422, "Duration must be between 0 and 600 seconds")
            options[target] = number
    if not 1 <= options.get("batch", 1) <= 8 or (momo and options.get("batch", 1) != 1):
        raise HTTPException(422, "Batch must be 1–8 for Easy Music and 1 for MOMO")
    if payload.get("use_random_seed") is True:
        options.pop("seed", None)
    if payload.get("key_scale"):
        options["keyscale"] = payload["key_scale"]
    if payload.get("time_signature") not in (None, "", "auto"):
        try:
            options["timesignature"] = int(str(payload["time_signature"]).split("/")[0])
        except ValueError as exc:
            raise HTTPException(422, "Invalid time signature") from exc
    if payload.get("abc"):
        options["score"] = payload["abc"]
    elif plan or (momo and payload.get("cot", "full") != "off"):
        options["abc"] = True
    if plan:
        options["music"] = False
    return options


@app.post("/easy/release_task")
async def easy_submit(request: Request):
    if "multipart/form-data" in request.headers.get("content-type", ""):
        raise HTTPException(422, "Multipart editing requires the original ACE-Step server")
    try:
        payload = await request.json()
    except ValueError as exc:
        raise HTTPException(422, "Expected a JSON request") from exc
    if not isinstance(payload, dict):
        raise HTTPException(422, "Expected a JSON object")
    return await submit(translate(payload), payload.get("audio_format", "mp3"))


@app.post("/momo/release_task")
async def momo_submit(payload: dict):
    return await submit(translate(payload, momo=True), "flac")


@app.post("/momo/plan")
async def momo_plan(payload: dict):
    return await submit(translate(payload, momo=True, plan=True), "flac")


async def score(job):
    data = await upstream("POST", session_path(job) + "/score", body={})
    return data.get("abc")


@app.post("/momo/edit_task")
@app.post("/momo/regenerate_task")
async def momo_edit(request: Request, payload: dict):
    task = valid_id(payload.get("task_id"))
    parent = await upstream("GET", session_path(task))
    options = {k: v for k, v in parent["options"].items()
               if k in {"caption", "lyrics", "duration", "max_duration", "bpm", "keyscale", "timesignature"}}
    abc = payload.get("abc") if request.url.path.endswith("/edit_task") else await score(task)
    if not isinstance(abc, str) or not abc.strip():
        raise HTTPException(422, "An ABC score is required")
    return await submit({**options, "score": abc}, "flac")


@app.post("/{profile}/query_result")
async def query(profile: Literal["easy", "momo"], payload: dict):
    ids = payload.get("task_id_list")
    if isinstance(ids, str):
        try:
            ids = json.loads(ids)
        except ValueError as exc:
            raise HTTPException(422, "Invalid task_id_list") from exc
    if not isinstance(ids, list) or len(ids) > 32:
        raise HTTPException(422, "Expected at most 32 task IDs")
    tasks = []
    for raw_id in ids:
        task = valid_id(raw_id)
        with closing(sqlite3.connect(DB)) as db:
            entry = db.execute("SELECT ids, format FROM jobs WHERE id=?", (task,)).fetchone()
        if entry is None:
            tasks.append({"task_id": task, "status": 2, "result": "Unknown Flash task"})
            continue
        fmt = entry[1]
        sessions = [await upstream("GET", session_path(job)) for job in json.loads(entry[0])]
        states = {item["status"] for item in sessions}
        status = 2 if states & {"failed", "stopped"} else 1 if states == {"complete"} else 0
        result = "Flash generation failed or stopped" if status == 2 else ({} if profile == "momo" else "[]")
        if status == 1:
            if profile == "momo":
                item = sessions[0]
                opts = item.get("options", {})
                result = {"abc_score": await score(item["id"]) if opts.get("abc") or opts.get("score") or opts.get("music") is False else None}
                if opts.get("music") is not False:
                    result["first_audio_path"] = f"/v1/audio?path={item['id']}.{fmt}"
            else:
                result = json.dumps([
                    {"file": f"/v1/audio?path={item['id']}.{fmt}", "status": 1,
                     "seed_value": str(item.get("options", {}).get("seed", ""))}
                    for item in sessions
                ])
        tasks.append({"task_id": task, "status": status, "result": result})
    return envelope(tasks)


@app.get("/{profile}/v1/audio")
async def compatible_audio(profile: Literal["easy", "momo"], path: str, request: Request):
    job, _, fmt = path.rpartition(".")
    if fmt not in FORMATS:
        raise HTTPException(422, "Unsupported audio format")
    headers = {"range": request.headers["range"]} if "range" in request.headers else None
    return await upstream("GET", session_path(job) + "/" + fmt, stream=True, headers=headers)


@app.get("/{profile}/health")
@app.get("/health")
async def health(profile: Literal["easy", "momo"] | None = None):
    info = await upstream("GET", "/api/info")
    return {"status": "ok", "ready": info.get("readiness") == "ready", "backend": "flash"}


@app.get("/easy/v1/models")
async def models():
    return envelope([{"id": "ace-music-v1-flash", "name": "ACE Music V1 Flash"}])


@app.post("/flash/sessions")
async def native_submit(payload: dict):
    return await upstream("POST", "/api/sessions", body=payload)


@app.get("/flash/sessions/{job}")
async def native_status(job: str):
    return await upstream("GET", session_path(job))


@app.get("/flash/sessions/{job}/{resource}")
async def native_read(job: str, resource: Literal["events", "pcm", "flac", "wav", "mp3"], request: Request):
    return await upstream("GET", session_path(job) + "/" + resource,
                          params=request.query_params, stream=resource != "events")


@app.post("/flash/sessions/{job}/{action}")
async def native_control(job: str, action: Literal["pause", "resume", "stop", "retake", "score"],
                         payload: dict | None = None):
    return await upstream("POST", session_path(job) + "/" + action, body=payload or {})
