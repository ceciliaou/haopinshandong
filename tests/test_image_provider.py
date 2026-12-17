"""image_provider 的离线单测：不联网，只验证请求构造与响应解析。"""

from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import image_provider as ip

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def json_response(body: dict) -> FakeResponse:
    return FakeResponse(json.dumps(body).encode("utf-8"))


class PayloadTests(unittest.TestCase):
    def test_siliconflow_payload(self):
        payload = ip.build_payload("siliconflow", "p", "960x1280", "Kwai-Kolors/Kolors")
        self.assertEqual(payload["image_size"], "960x1280")
        self.assertEqual(payload["num_inference_steps"], 20)
        self.assertEqual(payload["guidance_scale"], 7.5)
        self.assertIn("negative_prompt", payload)
        self.assertNotIn("batch_size", payload)

    def test_siliconflow_moss_payload(self):
        payload = ip.build_payload("siliconflow", "p", "896x1152", "OpenMOSS-Team/MOSS-Image")
        self.assertEqual(set(payload), {"model", "prompt", "image_size"})

    def test_siliconflow_qwen_payload(self):
        payload = ip.build_payload("siliconflow", "p", "1472x1140", "Qwen/Qwen-Image")
        self.assertEqual(payload["cfg"], 4.0)
        self.assertEqual(payload["num_inference_steps"], 50)
        self.assertNotIn("guidance_scale", payload)

    def test_model_size_tables(self):
        self.assertEqual(ip.resolve_size("siliconflow", "3:4", "", "Kwai-Kolors/Kolors"), "960x1280")
        self.assertEqual(ip.resolve_size("siliconflow", "3:4", "", "OpenMOSS-Team/MOSS-Image"), "896x1152")
        self.assertEqual(ip.resolve_size("siliconflow", "9:16", "", "Qwen/Qwen-Image"), "928x1664")
        self.assertEqual(ip.resolve_size("siliconflow", "3:4", "1024x1024", "Kwai-Kolors/Kolors"), "1024x1024")

    def test_model_options(self):
        opts = ip.model_options("siliconflow")
        self.assertEqual(opts[0], "Kwai-Kolors/Kolors")
        self.assertIn("OpenMOSS-Team/MOSS-Image", opts)
        self.assertEqual(ip.model_options("zhipu"), ["cogview-3-flash"])

    def test_ark_payload(self):
        payload = ip.build_payload("ark", "p", "864x1152", "doubao-seedream-3-0-t2i-250415")
        self.assertEqual(payload["size"], "864x1152")
        self.assertFalse(payload["watermark"])
        self.assertEqual(payload["response_format"], "url")

    def test_openai_payload(self):
        payload = ip.build_payload("openai", "p", "1024x1536", "gpt-image-1")
        self.assertEqual(payload, {"model": "gpt-image-1", "prompt": "p", "size": "1024x1536", "n": 1})

    def test_size_map_and_override(self):
        self.assertEqual(ip.resolve_size("ark", "3:4"), "864x1152")
        self.assertEqual(ip.resolve_size("openai", "9:16"), "1024x1536")
        self.assertEqual(ip.resolve_size("siliconflow", "2.35:1"), "1024x1024")
        self.assertEqual(ip.resolve_size("ark", "3:4", "1280x1280"), "1280x1280")


class GenerateTests(unittest.TestCase):
    def test_success_with_url(self):
        responses = [
            json_response({"data": [{"url": "https://cdn.example.com/a.jpg"}]}),
            FakeResponse(b"\xff\xd8\xff" + b"0" * 32),
        ]
        with mock.patch.object(ip.urlrequest, "urlopen", mock.Mock(side_effect=responses)) as fake:
            result = ip.generate("提示词", provider="ark", api_key="k", ratio="3:4")
        self.assertEqual(fake.call_count, 2)
        sent = fake.call_args_list[0].args[0]
        self.assertIn("/images/generations", sent.full_url)
        self.assertEqual(sent.get_header("Authorization"), "Bearer k")
        self.assertEqual(result["mime"], "image/jpeg")
        self.assertEqual(result["ext"], "jpg")
        self.assertEqual(result["size"], "864x1152")
        self.assertEqual(result["provider"], "ark")
        self.assertTrue(result["bytes"].startswith(b"\xff\xd8"))

    def test_success_with_base64(self):
        b64 = base64.b64encode(PNG_1PX).decode()
        with mock.patch.object(ip.urlrequest, "urlopen", mock.Mock(return_value=json_response({"images": [{"b64_json": b64}]}))):
            result = ip.generate("p", provider="siliconflow", api_key="k")
        self.assertEqual(result["mime"], "image/png")
        self.assertEqual(result["bytes"], PNG_1PX)

    def test_custom_base_url_override(self):
        with mock.patch.object(ip.urlrequest, "urlopen", mock.Mock(return_value=json_response({"data": [{"b64_json": base64.b64encode(PNG_1PX).decode()}]}))) as fake:
            ip.generate("p", provider="custom", api_key="k", base_url="https://gw.local/v1", model="my-model")
        sent = fake.call_args.args[0]
        self.assertEqual(sent.full_url, "https://gw.local/v1/images/generations")
        self.assertEqual(json.loads(sent.data.decode())["model"], "my-model")

    def test_missing_key(self):
        with self.assertRaises(ip.ImageProviderError) as ctx:
            ip.generate("p", provider="ark", api_key="  ")
        self.assertIn("IMAGE_API_KEY", str(ctx.exception))

    def test_custom_without_base_url(self):
        with self.assertRaises(ip.ImageProviderError) as ctx:
            ip.generate("p", provider="custom", api_key="k", model="my-model")
        self.assertIn("IMAGE_BASE_URL", str(ctx.exception))

    def test_http_401(self):
        err = ip.urlrequest.HTTPError("https://x/y", 401, "Unauthorized", {}, None)
        with mock.patch.object(ip.urlrequest, "urlopen", mock.Mock(side_effect=err)):
            with self.assertRaises(ip.ImageProviderError) as ctx:
                ip.generate("p", provider="zhipu", api_key="k")
        self.assertEqual(ctx.exception.code, 401)
        self.assertIn("401", str(ctx.exception))

    def test_empty_items(self):
        with mock.patch.object(ip.urlrequest, "urlopen", mock.Mock(return_value=json_response({"data": []}))):
            with self.assertRaises(ip.ImageProviderError) as ctx:
                ip.generate("p", provider="openai", api_key="k")
        self.assertIn("未返回图片", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
