"""OpenAI互換LLMクライアントと、任意のローカルCPUフォールバック。"""

import atexit
import asyncio
import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import openai
from openai import AsyncOpenAI


_fallback_lock = threading.Lock()
_fallback_process = None
_fallback_client = None


def _fallback_settings():
    binary = os.getenv("LLM_FALLBACK_SERVER_BIN", "").strip()
    model_path = os.getenv("LLM_FALLBACK_MODEL_PATH", "").strip()
    base_url = os.getenv("LLM_FALLBACK_API_URL", "http://127.0.0.1:64650/v1").rstrip("/")
    return binary, model_path, base_url


def _fallback_command(binary, model_path, base_url):
    from urllib.parse import urlparse

    parsed = urlparse(base_url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("LLM_FALLBACK_API_URLはローカルアドレスを指定してください")
    port = parsed.port or 64650
    threads = os.getenv("LLM_FALLBACK_THREADS", str(max(1, (os.cpu_count() or 2) // 2)))
    return [
        binary, "-m", model_path, "-ngl", "0",
        "-t", threads, "-tb", threads,
        "-c", os.getenv("LLM_FALLBACK_CONTEXT", "8192"),
        "-np", "1", "-n", os.getenv("LLM_FALLBACK_MAX_TOKENS", "2048"),
        "--reasoning", "off", "--reasoning-budget", "0",
        "--host", parsed.hostname or "127.0.0.1", "--port", str(port), "--jinja",
    ]


def _health_url(base_url):
    return f"{base_url.removesuffix('/v1')}/health"


def _is_ready(base_url):
    try:
        with urllib.request.urlopen(_health_url(base_url), timeout=1) as response:
            return response.status == 200
    except Exception:
        return False


def _ensure_fallback_server():
    global _fallback_process
    binary, model_path, base_url = _fallback_settings()
    if not binary or not model_path:
        raise RuntimeError(
            "ローカルLLMフォールバックが未設定です。"
            "LLM_FALLBACK_SERVER_BINとLLM_FALLBACK_MODEL_PATHを設定してください"
        )
    if not Path(binary).is_file() or not os.access(binary, os.X_OK):
        raise FileNotFoundError(f"llama-serverがありません: {binary}")
    if not Path(model_path).is_file():
        raise FileNotFoundError(f"フォールバックGGUFがありません: {model_path}")

    with _fallback_lock:
        if _is_ready(base_url):
            return base_url
        if _fallback_process is None or _fallback_process.poll() is not None:
            log_path = os.getenv("LLM_FALLBACK_LOG", "llm_fallback.log")
            log_file = open(log_path, "a", encoding="utf-8")
            _fallback_process = subprocess.Popen(
                _fallback_command(binary, model_path, base_url),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            log_file.close()

        timeout = float(os.getenv("LLM_FALLBACK_STARTUP_TIMEOUT", "30"))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if _is_ready(base_url):
                return base_url
            if _fallback_process.poll() is not None:
                raise RuntimeError(
                    f"ローカルLLMサーバが起動に失敗しました。ログ: "
                    f"{os.getenv('LLM_FALLBACK_LOG', 'llm_fallback.log')}"
                )
            time.sleep(0.25)
        raise TimeoutError(f"ローカルLLMサーバが{timeout:g}秒以内に起動しませんでした")


def _stop_fallback_server():
    global _fallback_process
    if _fallback_process is not None and _fallback_process.poll() is None:
        _fallback_process.terminate()
        try:
            _fallback_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _fallback_process.kill()
    _fallback_process = None


atexit.register(_stop_fallback_server)


async def _fallback_completion(messages):
    global _fallback_client
    base_url = await asyncio.to_thread(_ensure_fallback_server)
    if _fallback_client is None:
        _fallback_client = AsyncOpenAI(
            base_url=base_url,
            api_key=os.getenv("LLM_FALLBACK_API_KEY", "local-not-required"),
            max_retries=0,
        )
    completion = await _fallback_client.chat.completions.create(
        model=os.getenv("LLM_FALLBACK_MODEL", "local-gemma"),
        messages=messages,
    )
    return completion.choices[0].message.content


async def chat_req(client, user_msg, role):
    messages = [
        {"role": "system", "content": role},
        {"role": "user", "content": user_msg},
    ]
    try:
        completion = await client.chat.completions.create(
            model=os.getenv("LLM_MODEL", "unsloth/gemma-4-31B-it-GGUF:Q4_K_M"),
            messages=messages,
        )
        return completion.choices[0].message.content
    except (openai.APIConnectionError, openai.APITimeoutError) as primary_error:
        if os.getenv("LLM_FALLBACK_ENABLED", "false").lower() not in {"1", "true", "yes"}:
            raise
        print(f"LLMサーバへ接続できないためCPUフォールバックへ切り替えます: {primary_error}")
        return await _fallback_completion(messages)
