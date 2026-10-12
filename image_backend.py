"""Optional background-image backends for Momo Song v5.

The public remote protocol accepts ordinary PNG/JPEG bytes.  It deliberately
does not deserialize pickle data received over the network.
"""

from __future__ import annotations

import asyncio
import os
import threading
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image


_LOCAL_PIPELINE = None
_LOCAL_PIPELINE_LOCK = threading.Lock()


def image_backend() -> str:
    backend = os.getenv("IMAGE_BACKEND", "off").strip().lower()
    if backend not in {"off", "remote", "local"}:
        raise ValueError("IMAGE_BACKEND must be off, remote, or local")
    return backend


def _decode_image(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    image.load()
    return image.convert("RGB")


def _request_remote(url: str, data: dict) -> Image.Image:
    response = requests.post(
        f"{url.rstrip('/')}/generate/",
        data=data,
        timeout=float(os.getenv("IMAGE_API_TIMEOUT", "120")),
    )
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
    if content_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise ValueError(
            "image server must return image/png, image/jpeg, or image/webp "
            f"(received {content_type or 'no content type'})"
        )
    return _decode_image(response.content)


def _load_local_pipeline():
    global _LOCAL_PIPELINE
    if _LOCAL_PIPELINE is not None:
        return _LOCAL_PIPELINE

    with _LOCAL_PIPELINE_LOCK:
        if _LOCAL_PIPELINE is not None:
            return _LOCAL_PIPELINE
        try:
            import torch
            from diffusers import DiffusionPipeline, LCMScheduler
        except ImportError as error:
            raise RuntimeError(
                "local image generation requires requirements-image.txt"
            ) from error

        model = os.getenv("IMAGE_MODEL_ID", "Linaqruf/animagine-xl-2.0")
        load_options = {"dtype": torch.float16, "use_safetensors": True}
        if Path(model).is_file():
            pipe = DiffusionPipeline.from_single_file(model, **load_options)
        else:
            pipe = DiffusionPipeline.from_pretrained(model, **load_options)

        pipe.scheduler = LCMScheduler.from_config(pipe.scheduler.config)
        lcm_lora = os.getenv(
            "IMAGE_LCM_LORA_ID", "latent-consistency/lcm-lora-sdxl"
        ).strip()
        if lcm_lora:
            # Diffusers guesses the weight file by listing the Hub repo, which fails offline
            # even with a complete cache; naming the file skips the listing.
            lora_options = {}
            if not Path(lcm_lora).is_file():
                lora_options["weight_name"] = os.getenv(
                    "IMAGE_LCM_LORA_WEIGHT_NAME", "pytorch_lora_weights.safetensors"
                ).strip()
            pipe.load_lora_weights(lcm_lora, adapter_name="lcm", **lora_options)
            pipe.set_adapters(["lcm"], adapter_weights=[1.0])

        if os.getenv("IMAGE_CPU_OFFLOAD", "true").lower() in {"1", "true", "yes", "on"}:
            pipe.enable_model_cpu_offload()
        else:
            pipe.to(os.getenv("IMAGE_DEVICE", "cuda"))
        pipe.set_progress_bar_config(disable=True)
        _LOCAL_PIPELINE = pipe
        return pipe


def _generate_local(data: dict) -> Image.Image:
    pipe = _load_local_pipeline()
    prompt = ", ".join(filter(None, [data.get("prompt"), data.get("prompt_2")]))
    negative = ", ".join(
        filter(None, [data.get("negative_prompt"), data.get("negative_prompt_2")])
    )
    with _LOCAL_PIPELINE_LOCK:
        result = pipe(
            prompt=prompt,
            negative_prompt=negative or None,
            width=int(data["width"]),
            height=int(data["height"]),
            num_inference_steps=int(data["num_inference_steps"]),
            guidance_scale=float(data["guidance_scale"]),
        )
    return result.images[0].convert("RGB")


async def generate_background(url: str, data: dict) -> Image.Image | None:
    backend = image_backend()
    if backend == "off":
        return None
    if backend == "remote":
        return await asyncio.to_thread(_request_remote, url, data)
    return await asyncio.to_thread(_generate_local, data)
