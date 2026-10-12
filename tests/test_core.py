import asyncio
import io
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from PIL import Image
import requests

from music import (
    _extract_json,
    _normalize_lyrics_sections,
    _raise_for_yue2_status,
    build_music_description,
    build_style_text,
    convert_lyrics_dict_to_text,
    extract_truncated,
)
from music_server import _safe_song_filename, generate_music, health
import image_backend as image_backend_module
from image_backend import _decode_image, _request_remote, image_backend
from openai_chat import _fallback_command


class LyricsHelpersTest(unittest.TestCase):
    def test_extract_json_from_markdown_fence(self):
        self.assertEqual(
            _extract_json('```json\n{"title": "夜明け"}\n```'),
            {"title": "夜明け"},
        )

    def test_normalize_list_lines(self):
        self.assertEqual(
            _normalize_lyrics_sections({"verse": ["一行目", "", "二行目"]}),
            {"verse": "一行目\n二行目"},
        )

    def test_convert_lyrics_to_yue2_sections(self):
        self.assertEqual(
            convert_lyrics_dict_to_text({"verse": "空へ", "chorus": "歌おう"}),
            "[Verse]\n空へ\n[Chorus]\n歌おう",
        )

    def test_music_description_uses_generated_metadata(self):
        description = build_music_description({
            "title": "新しい一歩",
            "theme": "未来への希望",
            "atmosphere": "温かな",
            "genre": "warm piano pop",
        })
        self.assertIn("新しい一歩", description["message"])
        self.assertIn("未来への希望", description["message"])
        self.assertIn("warm piano pop", description["message"])


class Yue2HelpersTest(unittest.TestCase):
    def test_build_vocal_style(self):
        self.assertEqual(
            build_style_text("warm pop", "ja", False, 120, "C major"),
            "Japanese, warm pop, expressive vocal, 120 BPM, key of C major",
        )

    def test_instrumental_style_removes_vocal_phrases(self):
        style = build_style_text("ambient, female vocal, piano", "ja", True)
        self.assertNotIn("female vocal", style)
        self.assertNotIn("Japanese", style)
        self.assertIn("ambient", style)
        self.assertIn("piano", style)

    def test_extract_truncation_flags(self):
        result = {"generation_info": {"truncated": {"abc": True, "semantic": False}}}
        self.assertEqual(extract_truncated(result), {"abc": True, "semantic": False})
        self.assertEqual(extract_truncated({}), {})

    def test_yue2_http_error_keeps_server_detail(self):
        response = requests.Response()
        response.status_code = 422
        response._content = json.dumps({"detail": "ABC dialect is invalid"}).encode()
        with self.assertRaisesRegex(RuntimeError, "ABC dialect is invalid"):
            _raise_for_yue2_status(response, "task creation")


class ServerHelpersTest(unittest.TestCase):
    def test_safe_filename(self):
        self.assertEqual(_safe_song_filename('夜/空: "demo"'), "夜_空_ _demo_")
        self.assertEqual(_safe_song_filename("..."), "無題")

    def test_health_response(self):
        self.assertEqual(
            asyncio.run(health()),
            {"status": "ok", "service": "momo-song-v5", "version": "5.0.0"},
        )

    def test_cpu_fallback_command_disables_reasoning(self):
        with patch.dict(os.environ, {"LLM_FALLBACK_THREADS": "6"}):
            command = _fallback_command(
                "/opt/llama-server", "/models/gemma.gguf", "http://127.0.0.1:64650/v1"
            )
        self.assertIn("--reasoning", command)
        self.assertIn("off", command)
        self.assertEqual(command[command.index("-t") + 1], "6")

    def test_missing_generated_image_keeps_frontend_background(self):
        song = {"title": "test", "lyrics": {"verse": "hello"}, "genre": "pop"}
        with (
            patch.dict(os.environ, {"IMAGE_BACKEND": "off"}),
            patch(
                "music_server.generate_song",
                return_value=(b"flac", "task-1", "X:1", {}),
            ),
            patch(
                "music_server._safe_create_image",
                new=AsyncMock(return_value=None),
            ),
        ):
            response = asyncio.run(
                generate_music(
                    None,
                    lyrics_dict=json.dumps(song),
                    music_world="{}",
                    height=976,
                    width=1296,
                    no_vocal=False,
                    vocal_language="ja",
                    bpm="",
                    key_scale="",
                    seed="",
                    cot="full",
                    cfg_scale="",
                    abc="",
                )
            )
        payload = json.loads(response.body)
        self.assertIsNone(payload["image_base64"])


class ImageBackendTest(unittest.TestCase):
    @staticmethod
    def _png_bytes():
        data = io.BytesIO()
        Image.new("RGB", (8, 4), "purple").save(data, format="PNG")
        return data.getvalue()

    def test_default_backend_is_off(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(image_backend(), "off")

    def test_invalid_backend_is_rejected(self):
        with patch.dict(os.environ, {"IMAGE_BACKEND": "pickle"}):
            with self.assertRaises(ValueError):
                image_backend()

    def test_png_bytes_are_decoded(self):
        image = _decode_image(self._png_bytes())
        self.assertEqual(image.size, (8, 4))
        self.assertEqual(image.mode, "RGB")

    def test_remote_accepts_png_response(self):
        response = unittest.mock.Mock()
        response.headers = {"content-type": "image/png"}
        response.content = self._png_bytes()
        response.raise_for_status.return_value = None
        with patch("image_backend.requests.post", return_value=response):
            image = _request_remote("http://image.test", {})
        self.assertEqual(image.size, (8, 4))

    def test_remote_rejects_pickle_style_response(self):
        response = unittest.mock.Mock()
        response.headers = {"content-type": "application/octet-stream"}
        response.content = b"not-an-image"
        response.raise_for_status.return_value = None
        with patch("image_backend.requests.post", return_value=response):
            with self.assertRaisesRegex(ValueError, "must return image/png"):
                _request_remote("http://image.test", {})



class LocalSdxlTest(unittest.TestCase):
    def test_lcm_lora_file_is_named_for_offline_loading(self):
        # Hub上のファイル名推測はオフラインで失敗するため、weight_nameを明示して読む
        import sys
        from unittest.mock import MagicMock

        diffusers = MagicMock()
        pipe = diffusers.DiffusionPipeline.from_pretrained.return_value
        env = {"IMAGE_CPU_OFFLOAD": "true"}
        with (
            patch.dict(sys.modules, {"diffusers": diffusers}),
            patch.dict(os.environ, env, clear=True),
            patch.object(image_backend_module, "_LOCAL_PIPELINE", None),
        ):
            image_backend_module._load_local_pipeline()
        pipe.load_lora_weights.assert_called_once_with(
            "latent-consistency/lcm-lora-sdxl",
            adapter_name="lcm",
            weight_name="pytorch_lora_weights.safetensors",
        )


if __name__ == "__main__":
    unittest.main()
