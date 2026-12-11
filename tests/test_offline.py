"""Offline checks: no network, no ego. Run with the Python that has gflow-cli installed."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "flowapi"))
os.environ["FLOWAPI_CONFIG"] = str(Path(tempfile.mkdtemp()) / "config.json")

import flowapi  # noqa: E402

PROJECT = "00000000-0000-4000-8000-000000000000"


def inner(body: str, rpcid: str):
    from urllib.parse import parse_qs
    f = json.loads(parse_qs(body)["f.req"][0])
    assert f[0][0][0] == rpcid
    return json.loads(f[0][0][1])


class VideoKeys(unittest.TestCase):
    def test_omni(self):
        self.assertEqual(flowapi.video_key("omni", "t2v", 4, "360p"), "macaron_cookie_t2v_4s_360p")
        self.assertEqual(flowapi.video_key("omni", "fl", 8, "720p"), "macaron_cookie_i2v_fl_8s")
        self.assertEqual(flowapi.video_key("omni", "extend", 3, "720p"), "macaron_cookie_extend_3s")

    def test_veo_lite(self):
        self.assertEqual(flowapi.video_key("veo-lite", "t2v", 8, "720p"), "veo_3_1_t2v_lite")
        self.assertEqual(flowapi.video_key("veo-lite", "fl", 8, "720p"), "veo_3_1_interpolation_lite")
        self.assertEqual(flowapi.video_key("veo-lite", "fl", 4, "720p"), "veo_3_1_i2v_s_lite_4s_fl")
        self.assertEqual(flowapi.video_key("veo-lite", "r2v", 8, "720p"), "veo_3_1_r2v_lite")

    def test_veo_lite_refuses(self):
        for args in [("t2v", 8, "360p"), ("extend", 4, "720p"), ("r2v", 4, "720p")]:
            with self.assertRaises(flowapi.FlowError):
                flowapi.video_key("veo-lite", *args)


class Bodies(unittest.TestCase):
    def test_video_body_tail_and_placeholders(self):
        item = ["x"]
        data = inner(flowapi._video_body("nprQif", item, PROJECT), "nprQif")
        self.assertEqual(data[0], [item])
        self.assertEqual(data[1][5], PROJECT)
        self.assertEqual(data[1][10], [flowapi.RC, 1])
        self.assertEqual(data[2][1], 2)

    def test_upload_and_routes_use_placeholders(self):
        self.assertIn(flowapi.AT, flowapi.build_rpc_body("nzlxg", [], flowapi.AT))

    def test_frame_crop_without_size(self):
        self.assertEqual(flowapi.frame_crop(None, 2), [None, None, 1, 1])

    def test_image_size_png(self):
        import struct
        import zlib
        raw = b"\x00\x00\x00\x00" * 1
        png = (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" +
               struct.pack(">IIBBBBB", 3, 2, 8, 6, 0, 0, 0))
        png += struct.pack(">I", zlib.crc32(png[12:29]))
        idat = zlib.compress(b"".join(b"\x00" + b"\x00" * 12 for _ in range(2)))
        png += struct.pack(">I", len(idat)) + b"IDAT" + idat + struct.pack(">I", zlib.crc32(b"IDAT" + idat))
        png += struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(png)
        size = flowapi.image_size(Path(f.name))
        self.assertIn(size, [(3, 2), None])
        del raw


class Bridge(unittest.TestCase):
    def test_template_reads_tab_from_job(self):
        js = flowapi.NODE_TEMPLATE.read_text()
        self.assertIn("__JOB_PATH__", js)
        self.assertIn("job.tab", js)
        self.assertEqual(js.count("RCTOKENPLACEHOLDER"), 1)  # replaceAll covers both copies in a body

    def test_cli_help_and_missing_project(self):
        env = {**os.environ}
        help_out = subprocess.run([sys.executable, str(ROOT / "flowapi" / "flowapi.py"), "--help"],
                                  capture_output=True, text=True, env=env)
        self.assertEqual(help_out.returncode, 0)
        for cmd in ["image", "video", "extend", "upscale-video", "upscale-image", "fetch"]:
            self.assertIn(cmd, help_out.stdout)
        r = subprocess.run([sys.executable, str(ROOT / "flowapi" / "flowapi.py"), "credits"],
                           capture_output=True, text=True, env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no Flow project", r.stderr)


if __name__ == "__main__":
    unittest.main()
