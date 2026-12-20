import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import scenes

JPEG = b"\xff\xd8\xff\xe0test"
MP4 = b"\x00\x00\x00\x20ftypisom"


class SceneTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.still = self.root / "background.jpg"
        self.still.write_bytes(JPEG)
        self.clip = self.root / "loop.mp4"
        self.clip.write_bytes(MP4)
        self.obs = MagicMock()
        self.obs.get_video_settings.return_value = SimpleNamespace(
            base_width=1920, base_height=1080
        )
        self.obs.create_input.return_value.scene_item_id = 17
        self.api = Mock()
        self.api.model.side_effect = lambda name: {
            "creditCost": (
                {"type": "per_second", "resolutionCosts": {"720p": 0.75}}
                if name == "p-video"
                else {"type": "fixed", "amount": 0.10}
            )
        }
        self.api.submit.return_value = {"jobId": "job_123"}
        self.api.wait.return_value = "https://media.example/private-url"
        self.api.download.side_effect = lambda url, path: path.write_bytes(MP4)
        self.api.upload.return_value = "https://media.example/private-input"
        self.log = StringIO()
        for manager in (
            patch.dict(os.environ, {"PIXELDOJO_API_KEY": "fixture"}, clear=True),
            patch.object(scenes, "PixelDojo", return_value=self.api),
            patch.object(scenes, "connect"),
            redirect_stdout(self.log),
            redirect_stderr(self.log),
        ):
            manager.__enter__()
            self.addCleanup(manager.__exit__, None, None, None)
        scenes.connect.return_value.__enter__.return_value = self.obs

    def run_cli(self, *args):
        return scenes.main([*args, "--output-dir", str(self.root / "assets")])

    def test_preview_spends_nothing_and_does_not_upload(self):
        self.assertEqual(self.run_cli("video", "sky", "--image", str(self.still)), 0)
        self.assertIn("2.25", self.log.getvalue())
        self.assertIn(str(self.still), self.log.getvalue())
        self.api.upload.assert_not_called()
        self.api.submit.assert_not_called()
        scenes.connect.assert_not_called()

    def test_p_image_and_separate_scene(self):
        self.api.download.side_effect = lambda url, path: path.write_bytes(JPEG)
        self.assertEqual(self.run_cli("image", "sky", "--confirm"), 0)
        self.api.submit.assert_called_once_with(
            "p-image", prompt="sky", aspect_ratio="16:9"
        )
        scene, _source, kind, settings, enabled = self.obs.create_input.call_args.args
        self.obs.create_scene.assert_called_once_with(scene)
        self.assertEqual(kind, "image_source")
        self.assertFalse(enabled)
        self.assertEqual(Path(settings["file"]).read_bytes(), JPEG)
        self.obs.set_input_mute.assert_not_called()
        self.obs.set_scene_item_enabled.assert_called_once_with(scene, 17, True)
        self.assertNotIn("private-url", self.log.getvalue())

    def test_animation_download_only(self):
        self.assertEqual(
            self.run_cli(
                "video",
                "waves",
                "--seconds",
                "2",
                "--image",
                str(self.still),
                "--confirm",
                "--download-only",
            ),
            0,
        )
        self.api.upload.assert_called_once_with(self.still)
        self.api.submit.assert_called_once_with(
            "p-video",
            prompt="waves",
            image=self.api.upload.return_value,
            duration=2,
            resolution="720p",
            aspect_ratio="16:9",
        )
        scenes.connect.assert_not_called()
        self.assertNotIn("private-input", self.log.getvalue())

    def test_video_uses_dedicated_scene_and_never_switches_program(self):
        os.environ.pop("PIXELDOJO_API_KEY")
        self.assertEqual(scenes.main(["stage", str(self.clip)]), 0)
        scenes.PixelDojo.assert_not_called()
        _scene, source, kind, settings, enabled = self.obs.create_input.call_args.args
        self.assertEqual(kind, "ffmpeg_source")
        self.assertEqual(settings["local_file"], str(self.clip.resolve()))
        self.assertTrue(settings["looping"])
        self.assertFalse(settings["restart_on_activate"])
        self.assertFalse(enabled)
        self.obs.set_input_mute.assert_called_once_with(source, True)
        transform = self.obs.set_scene_item_transform.call_args.args[2]
        self.assertEqual(transform["boundsType"], "OBS_BOUNDS_SCALE_INNER")
        self.assertEqual((transform["positionX"], transform["positionY"]), (960, 540))
        self.assertEqual(
            [c[0] for c in self.obs.method_calls],
            [
                "get_video_settings",
                "create_scene",
                "create_input",
                "set_input_mute",
                "set_scene_item_transform",
                "set_scene_item_enabled",
            ],
        )

    def test_bad_upload_rejected_before_submit(self):
        self.assertEqual(
            self.run_cli("video", "sky", "--image", str(self.clip), "--confirm"), 1
        )
        self.api.upload.assert_not_called()
        self.api.submit.assert_not_called()

    def test_failed_poll_saves_receipt_and_redacts_error(self):
        self.api.wait.side_effect = RuntimeError("https://example.invalid/secret")
        self.assertEqual(self.run_cli("video", "sky", "--confirm"), 1)
        self.api.submit.assert_called_once()
        (receipt,) = self.root.glob("assets/*/job.txt")
        self.assertEqual(receipt.read_text().strip(), "job_123")
        self.assertNotIn("secret", self.log.getvalue())
        scenes.connect.assert_not_called()

    def test_resume_never_submits_or_replaces_a_staged_file(self):
        for _ in range(2):
            self.assertEqual(self.run_cli("resume", "job_123", "--download-only"), 0)
        self.assertEqual(len(list(self.root.glob("assets/*/background.mp4"))), 2)
        self.api.wait.assert_called_with({"jobId": "job_123"})
        self.api.submit.assert_not_called()

    def test_invalid_receipt_never_polled(self):
        self.assertEqual(self.run_cli("resume", "../bogus"), 1)
        self.api.wait.assert_not_called()

    def test_bad_download_cannot_reach_obs(self):
        self.api.download.side_effect = lambda url, path: path.write_bytes(b"<html>")
        self.assertEqual(self.run_cli("resume", "job_123"), 1)
        self.assertFalse(list(self.root.glob("assets/*/download")))
        scenes.connect.assert_not_called()

    def test_obs_unavailable_preserves_media(self):
        scenes.connect.side_effect = ConnectionRefusedError("password")
        self.assertEqual(self.run_cli("video", "clouds", "--confirm"), 1)
        (clip,) = self.root.glob("assets/*/background.mp4")
        self.assertEqual(clip.read_bytes(), MP4)
        self.assertIn(str(clip.resolve()), self.log.getvalue())
        self.api.submit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
