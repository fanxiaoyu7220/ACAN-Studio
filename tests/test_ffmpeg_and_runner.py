import sys
import tempfile
import threading
import unittest
from pathlib import Path

from acan_studio.core.downloader import build_subtitle_attempts
from acan_studio.core.ffmpeg_ops import (
    build_compress_pass_commands,
    build_edit_ready_mp4_command,
    build_enhance_ffmpeg_command,
    is_edit_ready_stream_info,
    parse_ffmpeg_progress,
)
from acan_studio.core.process_runner import parse_ytdlp_progress, run_streaming_command
from acan_studio.core.settings_store import load_settings, save_settings


class FFmpegOpsTests(unittest.TestCase):
    def test_parse_ffmpeg_progress_tracks_out_time_speed_and_eta(self):
        state = {}
        self.assertIsNone(parse_ffmpeg_progress("out_time_us=15000000", 60.0, state))
        self.assertIsNone(parse_ffmpeg_progress("speed=2.0x", 60.0, state))
        progress = parse_ffmpeg_progress("progress=continue", 60.0, state)
        self.assertIsNotNone(progress)
        self.assertAlmostEqual(progress["percent"], 25.0, places=1)
        self.assertEqual(progress["speed"], "2.0x")
        self.assertEqual(progress["eta"], "00:22")

        done = parse_ffmpeg_progress("progress=end", 60.0, state)
        self.assertEqual(done["percent"], 100.0)
        self.assertEqual(done["eta"], "00:00")

    def test_is_edit_ready_stream_info(self):
        self.assertTrue(
            is_edit_ready_stream_info(
                {"codec_name": "h264", "pix_fmt": "yuv420p"},
                {"codec_name": "aac"},
            )
        )
        self.assertTrue(is_edit_ready_stream_info({"codec_name": "h264", "pix_fmt": "yuv420p"}, None))
        self.assertFalse(
            is_edit_ready_stream_info(
                {"codec_name": "vp9", "pix_fmt": "yuv420p"},
                {"codec_name": "opus"},
            )
        )
        self.assertFalse(
            is_edit_ready_stream_info(
                {"codec_name": "h264", "pix_fmt": "yuv420p"},
                {"codec_name": "mp3"},
            )
        )

    def test_build_edit_ready_mp4_variants(self):
        copy_cmd = build_edit_ready_mp4_command(
            "/tools/ffmpeg",
            "/in/a.mp4",
            "/out/a_fixed.mp4",
            stream_copy=True,
            include_progress=True,
        )
        self.assertEqual(copy_cmd[1:5], ["-progress", "pipe:1", "-nostats", "-y"])
        self.assertIn("copy", copy_cmd)

        hw_cmd = build_edit_ready_mp4_command(
            "/tools/ffmpeg",
            "/in/a.webm",
            "/out/a_fixed.mp4",
            hardware_accel=True,
        )
        self.assertIn("h264_videotoolbox", hw_cmd)

        sw_cmd = build_edit_ready_mp4_command(
            "/tools/ffmpeg",
            "/in/a.webm",
            "/out/a_fixed.mp4",
            hardware_accel=False,
        )
        self.assertIn("libx264", sw_cmd)

    def test_build_enhance_and_compress_commands(self):
        hw_4k = build_enhance_ffmpeg_command(
            "ffmpeg",
            "in.mp4",
            "out.mp4",
            "4K增强",
            hardware_accel=True,
            include_progress=True,
        )
        self.assertIn("h264_videotoolbox", hw_4k)
        self.assertIn("scale=3840:-2:flags=lanczos,hqdn3d=1.5:1.5:6:6,unsharp=5:5:0.8:3:3:0.4", hw_4k)
        self.assertIn("-progress", hw_4k)

        pass1, pass2 = build_compress_pass_commands(
            "ffmpeg",
            "in.mp4",
            "out.mp4",
            800,
            64,
            "/tmp/pass",
            "/dev/null",
            include_progress=True,
        )
        self.assertIn("1", pass1)
        self.assertIn("2", pass2)
        self.assertIn("-progress", pass1)
        self.assertIn("-progress", pass2)


class SubtitleAndRunnerTests(unittest.TestCase):
    def test_douyin_subtitle_attempts_do_not_read_cookies_by_default(self):
        attempts = build_subtitle_attempts(
            {"name": "抖音"},
            "https://www.douyin.com/video/123",
            Path("/tmp/subs"),
        )
        self.assertEqual(len(attempts), 1)
        self.assertNotIn("--cookies-from-browser", attempts[0][1])

        opt_in = build_subtitle_attempts(
            {"name": "抖音"},
            "https://www.douyin.com/video/123",
            Path("/tmp/subs"),
            cookie_args=["--cookies-from-browser", "chrome"],
        )
        self.assertEqual(len(opt_in), 2)
        self.assertNotIn("--cookies-from-browser", opt_in[0][1])
        self.assertIn("--cookies-from-browser", opt_in[1][1])

    def test_parse_ytdlp_progress(self):
        parsed = parse_ytdlp_progress("[download]  42.5% of   10.00MiB at  2.50MiB/s ETA 00:02")
        self.assertEqual(parsed, {"percent": 42.5, "speed": "2.50MiB/s", "eta": "00:02"})

    def test_run_streaming_command_supports_cancellation(self):
        cancel_event = threading.Event()
        timer = threading.Timer(0.15, cancel_event.set)
        timer.start()
        try:
            result = run_streaming_command(
                [sys.executable, "-u", "-c", "import time; print('started', flush=True); time.sleep(5)"],
                cancel_event=cancel_event,
            )
        finally:
            timer.cancel()
        self.assertTrue(result.cancelled)

    def test_settings_store_migrates_v1_and_saves_hardware_accel(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            settings_path.write_text('{"settings_version": 1, "use_browser_cookie": true, "cookie_source": "浏览器"}', encoding="utf-8")
            loaded = load_settings(settings_path, Path(tmp) / "Creator", settings_version=2, is_macos=True)
            self.assertFalse(loaded["use_browser_cookie"])
            self.assertEqual(loaded["cookie_source"], "不使用")
            self.assertTrue(loaded["use_hardware_accel"])

            loaded["use_hardware_accel"] = False
            save_settings(settings_path, loaded)
            reloaded = load_settings(settings_path, Path(tmp) / "Creator", settings_version=2, is_macos=True)
            self.assertFalse(reloaded["use_hardware_accel"])


if __name__ == "__main__":
    unittest.main()
