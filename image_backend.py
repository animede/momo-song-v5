"""Optional background-image backends for Momo Song v5.

The public remote protocol accepts ordinary PNG/JPEG bytes.  It deliberately
does not deserialize pickle data received over the network.

``IMAGE_BACKEND`` chooses where images are made (off / remote / local) and
``IMAGE_ENGINE`` chooses which model family makes them (sdxl / iris).  The
engine also decides how the LLM writes the image prompt (see
``create_image_world.py``) and, for local generation, the render size.
"""

from __future__ import annotations

import asyncio
import importlib.util
import math
import os
import sys
import threading
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image


_LOCAL_ENGINES: dict[str, object] = {}
_LOCAL_ENGINE_LOCK = threading.Lock()

IMAGE_ENGINES = ("sdxl", "iris")


def _env_flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def image_backend() -> str:
    backend = os.getenv("IMAGE_BACKEND", "off").strip().lower()
    if backend not in {"off", "remote", "local"}:
        raise ValueError("IMAGE_BACKEND must be off, remote, or local")
    return backend


IMAGE_ENGINE_LABELS = {"sdxl": "SDXL + LCM", "iris": "Iris-3B Turbo"}


def image_engine(requested: str | None = None) -> str:
    """The engine for one generation: ``requested`` (from the UI) or the IMAGE_ENGINE default."""
    engine = (requested or "").strip().lower() or os.getenv("IMAGE_ENGINE", "sdxl").strip().lower()
    if engine not in IMAGE_ENGINES:
        raise ValueError(f"IMAGE_ENGINE must be one of {', '.join(IMAGE_ENGINES)}")
    return engine


def _engine_installed(engine: str) -> bool:
    if engine == "sdxl":
        return importlib.util.find_spec("diffusers") is not None
    if os.getenv("IRIS_CODE_DIR", "").strip():
        return (Path(os.environ["IRIS_CODE_DIR"]) / "src" / "iris3b").is_dir()
    return importlib.util.find_spec("iris3b") is not None


def image_engine_options() -> dict:
    """What the UI may offer: the default engine and, per engine, whether it can run.

    A remote server runs whatever model it has, so the engine there only picks the
    prompt style and every engine is offered; locally an engine needs its package.
    """
    backend = image_backend()
    return {
        "backend": backend,
        "default": image_engine(),
        "engines": [
            {
                "key": engine,
                "label": IMAGE_ENGINE_LABELS[engine],
                "available": backend == "remote" or _engine_installed(engine),
            }
            for engine in IMAGE_ENGINES
        ],
    }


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


def iris_render_size(width: int, height: int, area: int | None = None) -> tuple[int, int]:
    """Iris render size with the requested aspect ratio at about ``area`` pixels.

    The UI sizes its frame from the requested width/height, so the aspect ratio
    must survive exactly where possible; the pixel count moves to the ~1 MP the
    Turbo adapter was distilled at.  Both sides are multiples of the 16 px patch.
    """
    if area is None:
        area = int(os.getenv("IRIS_IMAGE_AREA", str(1024 * 1024)))
    ratio = width / height
    ideal_h = math.sqrt(area / ratio)
    best = None
    for h in range(max(16, int(ideal_h * 0.9) // 16 * 16), int(ideal_h * 1.1) + 16, 16):
        w = max(16, round(h * ratio / 16) * 16)
        key = (abs(w / h - ratio), abs(w * h - area))
        if best is None or key < best[0]:
            best = (key, (w, h))
    return best[1]


class _SdxlEngine:
    """Diffusers SDXL + LCM-LoRA (the original Momo Song local path)."""

    def __init__(self):
        try:
            import torch
            from diffusers import DiffusionPipeline, LCMScheduler
        except ImportError as error:
            raise RuntimeError(
                "local SDXL image generation requires requirements-image.txt"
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

        if _env_flag("IMAGE_CPU_OFFLOAD", "true"):
            pipe.enable_model_cpu_offload()
        else:
            pipe.to(os.getenv("IMAGE_DEVICE", "cuda"))
        pipe.set_progress_bar_config(disable=True)
        self.pipe = pipe

    def generate(self, data: dict) -> Image.Image:
        prompt = ", ".join(filter(None, [data.get("prompt"), data.get("prompt_2")]))
        negative = ", ".join(
            filter(None, [data.get("negative_prompt"), data.get("negative_prompt_2")])
        )
        result = self.pipe(
            prompt=prompt,
            negative_prompt=negative or None,
            width=int(data["width"]),
            height=int(data["height"]),
            num_inference_steps=int(data["num_inference_steps"]),
            guidance_scale=float(data["guidance_scale"]),
        )
        return result.images[0].convert("RGB")


class _IrisEngine:
    """Iris-3B (pixel-space DiT) with the 4-step DMD2 Turbo LoRA merged in.

    Guidance is baked into the adapter, so ``num_inference_steps``,
    ``guidance_scale`` and negative prompts do not apply.  With
    ``IMAGE_CPU_OFFLOAD`` the image model and the text encoder stay in CPU
    memory between images and move to the GPU only while one is generated.
    """

    def __init__(self):
        code_dir = os.getenv("IRIS_CODE_DIR", "").strip()
        if code_dir:
            sys.path.insert(0, str(Path(code_dir) / "src"))
        try:
            import torch
            import iris3b.text  # noqa: F401  (registers the Qwen3-VL encoder)
            from huggingface_hub import snapshot_download
            from iris3b.config import inference_config
            from iris3b.lora import resolve_adapter
            from iris3b.registry import TEXT_ENCODERS
            from iris3b.sampling import load_model_streaming, read_config
        except ImportError as error:
            raise RuntimeError(
                "local Iris image generation requires the iris3b package "
                "(run tools/setup_iris.sh, or set IRIS_CODE_DIR to an iris-3b-turbo checkout)"
            ) from error

        self.torch = torch
        self.device = torch.device(os.getenv("IMAGE_DEVICE", "cuda"))
        self.offload = _env_flag("IMAGE_CPU_OFFLOAD", "true")

        checkpoint = os.getenv("IRIS_CHECKPOINT", "speridlabs/iris-3b").strip()
        if not Path(checkpoint).is_dir():
            # the repo also carries the depth and upscaler fine-tunes; only T2I is needed
            checkpoint = snapshot_download(
                checkpoint, allow_patterns=["model.safetensors", "config.yaml"]
            )
        adapter = resolve_adapter(
            os.getenv("IRIS_LORA", "pentacoxian-dev/iris-3b-turbo-lora").strip()
        )
        quantize = os.getenv("IRIS_QUANTIZE", "int8").strip().lower()
        if quantize not in {"none", "int8"}:
            raise ValueError("IRIS_QUANTIZE must be none or int8")

        cfg = inference_config(read_config(checkpoint), [])
        text_encoder_id = os.getenv("IRIS_TEXT_ENCODER", "").strip()
        if text_encoder_id:
            cfg.text_encoder.pretrained = text_encoder_id
        if quantize == "int8":
            cfg.text_encoder.quantize = "int8"
        self.text_encoder = TEXT_ENCODERS.build(
            cfg.text_encoder.name, cfg.text_encoder, device=self.device
        )
        # the pixel stage and the patch/timestep embedders are small; they stay bf16 under int8
        small = ("pixel_blocks", "pixel_embedder", "final_layer", "s_embedder", "t_embedder")
        keep = (lambda name: name.startswith(small)) if quantize == "int8" else None
        self.model, meta = load_model_streaming(
            cfg.model, checkpoint, self.device, torch.bfloat16, keep, str(adapter), 1.0
        )
        self.model.eval()
        if meta.get("turbo_steps") is None:
            raise ValueError(f"{adapter} is not a turbo adapter (no turbo_steps metadata)")
        self.steps = int(meta["turbo_steps"])
        self.shift = float(meta["shift"])
        self._host_copies = None
        if self.offload:
            # Inference never writes the weights, so one pinned host copy serves every
            # image: moving to the GPU is a fast async upload and "moving back" is just
            # re-pointing at the host copy, with no device-to-host transfer.
            tensors = self._weight_tensors()
            self._host_copies = [t.data.to("cpu").pin_memory() for t in tensors]
            self._place("cpu")

    def _weight_tensors(self) -> list:
        tensors = []
        for module in (self.model, self.text_encoder.decoder):
            tensors.extend(module.parameters())
            tensors.extend(module.buffers())
        return tensors

    def _place(self, device) -> None:
        to_host = str(device) == "cpu"
        for tensor, host in zip(self._weight_tensors(), self._host_copies, strict=True):
            tensor.data = host if to_host else host.to(device, non_blocking=True)
        if to_host:
            self.torch.cuda.empty_cache()

    def generate(self, data: dict) -> Image.Image:
        from iris3b.devices import inference_autocast
        from iris3b.distill import generate_turbo

        torch = self.torch
        width, height = iris_render_size(int(data["width"]), int(data["height"]))
        prompt = " ".join(filter(None, [data.get("prompt"), data.get("prompt_2")]))
        if self.offload:
            self._place(self.device)
        try:
            generator = torch.Generator(device=self.device)
            generator.seed()
            with inference_autocast(self.device):
                image = generate_turbo(
                    self.model, self.text_encoder, [prompt], height=height, width=width,
                    steps=self.steps, shift=self.shift, generator=generator, device=self.device,
                )
            pixels = ((image[0].float().clamp(-1, 1) + 1) * 127.5).round().to(torch.uint8)
            array = pixels.permute(1, 2, 0).cpu().numpy()
        finally:
            if self.offload:
                self._place("cpu")
        return Image.fromarray(array, "RGB")


_ENGINE_CLASSES = {"sdxl": _SdxlEngine, "iris": _IrisEngine}


def _local_engine(name: str):
    engine = _LOCAL_ENGINES.get(name)
    if engine is None:
        engine = _ENGINE_CLASSES[name]()
        _LOCAL_ENGINES[name] = engine
    return engine


def _generate_local(data: dict, engine: str | None = None) -> Image.Image:
    # Engines load lazily and stay loaded, so switching back and forth costs one load each.
    with _LOCAL_ENGINE_LOCK:
        return _local_engine(image_engine(engine)).generate(data)


async def generate_background(url: str, data: dict, engine: str | None = None) -> Image.Image | None:
    backend = image_backend()
    if backend == "off":
        return None
    if backend == "remote":
        return await asyncio.to_thread(_request_remote, url, data)
    return await asyncio.to_thread(_generate_local, data, engine)
