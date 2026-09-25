import openai
from   openai import OpenAI
from   openai import AsyncOpenAI
import asyncio
import os

# OpenAI APIから応答を取得する関数 ログなし（非同期版）
async def chat_req(client, user_msg, role):
    messages = [
        {"role": "system", "content": role},
        {"role": "user", "content": user_msg}
    ]
    # await を使って coroutine の実行結果を取得
    completion = await client.chat.completions.create(
        model=os.getenv(
            "LLM_MODEL",
            "unsloth/gemma-4-31B-it-GGUF:Q4_K_M",
        ),
        messages=messages,
    )
    return completion.choices[0].message.content
