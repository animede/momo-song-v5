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
    _validate_generated_song,
    build_music_description,
    build_style_text,
    convert_lyrics_dict_to_text,
    extract_truncated,
    gen_lyrics,
)
from music_server import _safe_song_filename, generate_music, health
from create_image_world import build_image_prompt_request, parse_image_prompt
from image_backend import (
    _decode_image,
    _request_remote,
    image_backend,
    image_engine,
    iris_render_size,
)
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

    def test_rejects_instruction_echo_as_lyrics(self):
        with self.assertRaisesRegex(ValueError, "応答文"):
            _validate_generated_song({
                "title": "承知いたしました。",
                "lyrics": {
                    "verse": "JSONデータに基づいて、ユーザーの作曲の意図を判断します。",
                    "chorus": "title、lyrics、genreを生成します。",
                    "bridge": "指定された形式にします。",
                    "outro": "atmosphereも生成します。",
                },
                "genre": "pop",
            }, min_lyrics_lines=1)

    def test_rejects_schema_description_inside_lyrics(self):
        with self.assertRaisesRegex(ValueError, "説明文"):
            _validate_generated_song({
                "title": "未来の設計図",
                "lyrics": {
                    "verse": "JSONデータに基づいて処理します。",
                    "chorus": "ユーザーの作曲の意図を判断します。",
                    "bridge": "titleとlyricsを指定された形式にします。",
                    "outro": "genreとatmosphereを生成します。",
                },
                "genre": "pop",
            }, min_lyrics_lines=1)

    def test_accepts_complete_song_payload(self):
        sections = {
            "verse": "朝焼けを見上げて歩く\n新しい風が頬をなでる\n昨日の涙をそっと拭う\n小さな一歩を踏み出す",
            "chorus": "光の先へ手を伸ばそう\n重なる声を胸に抱こう\n迷いながらも進んでゆく\n明日の空へ歌を届ける",
            "bridge": "遠回りした道も宝物\n出会えた笑顔を忘れない\n静かな勇気が目を覚まして\n心の扉を開いてゆく",
            "outro": "夕暮れの街に灯りがともる\n続いてゆく道を照らしている\nまた会う日まで歌い続けよう\n新しい一歩を信じている",
        }
        song = _validate_generated_song({
            "title": "新しい一歩", "lyrics": sections, "genre": "warm piano pop"
        })
        self.assertEqual(song["lyrics"], sections)

    def test_gen_lyrics_retries_semantically_invalid_json(self):
        invalid = {
            "title": "承知いたしました。",
            "lyrics": {"verse": "JSONデータに基づいて生成します。"},
            "genre": "pop",
        }
        valid = {
            "title": "朝の向こうへ",
            "lyrics": {
                name: "\n".join(f"{name}の歌詞{i}" for i in range(1, 5))
                for name in ("verse", "chorus", "bridge", "outro")
            },
            "genre": "uplifting piano pop, expressive vocal, warm piano, lyrical melody",
            "theme": "希望",
            "atmosphere": "明るい",
        }
        llm_json = AsyncMock(side_effect=[invalid, valid])
        with patch("music.llm_json", new=llm_json):
            result, song, _, _ = asyncio.run(
                gen_lyrics(None, None, "pop", "希望", None, "piano", {}, "remote")
            )
        self.assertTrue(result)
        self.assertEqual(song["title"], "朝の向こうへ")
        self.assertEqual(llm_json.await_count, 2)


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
                    image_engine_name="",
                )
            )
        payload = json.loads(response.body)
        self.assertIsNone(payload["image_base64"])

    @staticmethod
    def _generate(image_engine_name):
        song = {"title": "test", "lyrics": {"verse": "hello"}, "genre": "pop"}
        return generate_music(
            None, lyrics_dict=json.dumps(song), music_world="{}", height=512, width=896,
            no_vocal=False, vocal_language="ja", bpm="", key_scale="", seed="", cot="full",
            cfg_scale="", abc="", image_engine_name=image_engine_name,
        )

    def test_requested_image_engine_reaches_image_generation(self):
        create_image = AsyncMock(return_value=None)
        with (
            patch.dict(os.environ, {"IMAGE_BACKEND": "remote"}),
            patch("music_server.generate_song", return_value=(b"flac", "task-1", "X:1", {})),
            patch("music_server._safe_create_image", new=create_image),
        ):
            asyncio.run(self._generate(" Iris "))
        self.assertEqual(create_image.await_args.args[-1], "iris")

    def test_unknown_image_engine_is_rejected_before_generation(self):
        with patch("music_server.generate_song") as generate_song:
            response = asyncio.run(self._generate("flux"))
        self.assertEqual(response.status_code, 422)
        generate_song.assert_not_called()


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


class ImageEngineTest(unittest.TestCase):
    def test_default_engine_is_sdxl(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(image_engine(), "sdxl")

    def test_requested_engine_overrides_env_default(self):
        with patch.dict(os.environ, {"IMAGE_ENGINE": "sdxl"}):
            self.assertEqual(image_engine("iris"), "iris")
            self.assertEqual(image_engine(""), "sdxl")

    def test_engine_options_offer_only_installed_local_engines(self):
        import image_backend

        env = {"IMAGE_BACKEND": "local", "IMAGE_ENGINE": "iris"}
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(image_backend, "_engine_installed", side_effect=lambda e: e == "sdxl"),
        ):
            options = image_backend.image_engine_options()
        self.assertEqual(options["default"], "iris")
        self.assertEqual(
            {e["key"]: e["available"] for e in options["engines"]}, {"sdxl": True, "iris": False}
        )

    def test_remote_offers_every_engine_as_prompt_style(self):
        import image_backend

        with (
            patch.dict(os.environ, {"IMAGE_BACKEND": "remote"}, clear=True),
            patch.object(image_backend, "_engine_installed", return_value=False),
        ):
            options = image_backend.image_engine_options()
        self.assertTrue(all(e["available"] for e in options["engines"]))

    def test_invalid_engine_is_rejected(self):
        with patch.dict(os.environ, {"IMAGE_ENGINE": "flux"}):
            with self.assertRaises(ValueError):
                image_engine()

    def test_iris_render_size_keeps_ui_aspect_at_one_megapixel(self):
        # UIの要求サイズ(16:9=896x512、4:3=768x576、各縦向き)と同じ比率で、16の倍数・約1MPにする
        self.assertEqual(iris_render_size(896, 512), (1344, 768))
        self.assertEqual(iris_render_size(512, 896), (768, 1344))
        self.assertEqual(iris_render_size(768, 576), (1152, 864))
        self.assertEqual(iris_render_size(576, 768), (864, 1152))

    def test_prompt_request_follows_engine(self):
        with patch.dict(os.environ, {}, clear=True):
            sdxl = build_image_prompt_request("sdxl", "text2image", "夏の海")
            iris = build_image_prompt_request("iris", "text2image", "夏の海")
        self.assertIn("StableDiffusion", sdxl)
        self.assertIn("negative_prompt", sdxl)
        self.assertIn("英語の説明文", iris)
        self.assertIn("anime-style illustration", iris)
        self.assertNotIn("negative_prompt", iris)
        self.assertTrue(iris.endswith("文章=夏の海"))

    def test_iris_prompt_drops_tag_fields(self):
        response = json.dumps({"prompt": " A quiet beach. ", "negative_prompt": "blurry"})
        self.assertEqual(parse_image_prompt("iris", response), ("A quiet beach.", "", "", ""))

    def test_sdxl_prompt_keeps_all_fields(self):
        response = json.dumps({"prompt": "sea", "prompt_2": "1girl", "negative_prompt": "blurry"})
        self.assertEqual(parse_image_prompt("sdxl", response), ("sea", "1girl", "blurry", ""))

    def test_sdxl_names_lcm_lora_file_for_offline_loading(self):
        # Hub上のファイル名推測はオフラインで失敗するため、weight_nameを明示して読む
        from unittest.mock import MagicMock
        import sys
        import image_backend

        diffusers = MagicMock()
        pipe = diffusers.DiffusionPipeline.from_pretrained.return_value
        env = {"IMAGE_CPU_OFFLOAD": "true"}
        # CIは基本依存だけを入れるため、torchとdiffusersの両方を差し替える
        stubs = {"diffusers": diffusers, "torch": MagicMock()}
        with patch.dict(sys.modules, stubs), patch.dict(os.environ, env, clear=True):
            image_backend._SdxlEngine()
        pipe.load_lora_weights.assert_called_once_with(
            "latent-consistency/lcm-lora-sdxl",
            adapter_name="lcm",
            weight_name="pytorch_lora_weights.safetensors",
        )

    def test_empty_prompt_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_image_prompt("iris", json.dumps({"prompt": "  "}))


if __name__ == "__main__":
    unittest.main()
