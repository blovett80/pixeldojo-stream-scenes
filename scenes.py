"""Generate local stills or loops and stage them in a new OBS scene."""

import argparse
import logging
import os
import re
import sys
import tempfile
import uuid
from pathlib import Path

from pixeldojo_client import PixelDojo

DEFAULT_DIR = Path.home() / "PixelDojo" / "OBS"
JOB = re.compile(r"job_[A-Za-z0-9_-]{1,150}")


class UsageError(Exception):
    pass


def media_type(path):
    with path.open("rb") as stream:
        header = stream.read(16)
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return ".webp"
    if header[4:8] == b"ftyp":
        return ".mp4"
    raise UsageError("Expected a local PNG, JPEG, WebP or MP4.")


def generate(args):
    api = PixelDojo()
    if args.command == "resume":
        job_id = args.job_id
        if not JOB.fullmatch(job_id):
            raise UsageError("Expected a PixelDojo job ID.")
        job = {"jobId": job_id}
    else:
        video = args.command == "video"
        model = "p-video" if video else "p-image"
        if not args.prompt.strip():
            raise UsageError("Provide a prompt.")
        payload = {"prompt": args.prompt.strip(), "aspect_ratio": "16:9"}
        if video:
            payload.update(resolution="720p", duration=args.seconds)
            if args.image:
                ref = args.image.expanduser().resolve(strict=True)
                if media_type(ref) == ".mp4" or ref.stat().st_size > 50 * 1024**2:
                    raise UsageError("Choose a still image up to 50 MB.")
                print(f"Starting image to upload: {ref}", flush=True)
        # Read the catalog before uploading anything or submitting a paid request.
        rate = api.model(model)["creditCost"]
        if video and rate["type"] == "per_second":
            cost = rate["resolutionCosts"]["720p"] * args.seconds
        elif not video and rate["type"] in ("fixed", "per_image"):
            cost = rate["amount"]
        else:
            raise UsageError("Unknown pricing. Check the PixelDojo model catalog.")
        print(f"{model} estimate: {cost:g} PixelDojo credits", flush=True)
        if not args.confirm:
            print("Preview only. Add --confirm to submit.")
            return None
        args.output_dir.mkdir(parents=True, exist_ok=True)
        if video and args.image:
            payload["image"] = api.upload(ref)
        job = api.submit(model, **payload)
        job_id = job.get("jobId")
        if not isinstance(job_id, str) or not JOB.fullmatch(job_id):
            raise UsageError(
                "Missing valid job ID. Check PixelDojo before resubmitting."
            )
    print(f"Job: {job_id}", flush=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    # Exclusive directories keep previously staged files intact, even on resume.
    folder = Path(tempfile.mkdtemp(prefix=job_id + "-", dir=args.output_dir))
    (folder / "job.txt").write_text(job_id + "\n", encoding="ascii")
    url = api.wait(job)
    media = folder / "download"
    try:
        api.download(url, media)
        return media.rename(folder / ("background" + media_type(media)))
    finally:
        media.unlink(missing_ok=True)


def stage(obs, path):
    video = media_type(path) == ".mp4"
    size = obs.get_video_settings()
    width, height = size.base_width, size.base_height
    name = f"PixelDojo {'Loop' if video else 'Still'} {uuid.uuid4().hex[:8]}"
    source = name + " media"
    if video:
        kind = "ffmpeg_source"
        settings = {
            "is_local_file": True,
            "local_file": str(path),
            "looping": True,
            # Studio Mode preview does not activate a source. Keep the muted loop running.
            "restart_on_activate": False,
        }
    else:
        kind, settings = "image_source", {"file": str(path)}

    # Never select a scene, move an existing item or change stream state.
    obs.create_scene(name)
    print(f"Created scene: {name}", flush=True)
    item = obs.create_input(name, source, kind, settings, False).scene_item_id
    if video:
        obs.set_input_mute(source, True)
    obs.set_scene_item_transform(
        name,
        item,
        {
            "alignment": 0,
            "positionX": width / 2,
            "positionY": height / 2,
            "boundsType": "OBS_BOUNDS_SCALE_INNER",
            "boundsWidth": width,
            "boundsHeight": height,
            "boundsAlignment": 0,
        },
    )
    obs.set_scene_item_enabled(name, item, True)
    print("Ready. Preview in OBS Studio Mode before switching scenes.")


def connect(port):
    try:
        import obsws_python
    except ImportError:
        raise UsageError("Install the OBS client with pip install -r requirements.txt.")
    password = os.environ.get("OBS_WEBSOCKET_PASSWORD")
    if not password:
        raise UsageError("Set OBS_WEBSOCKET_PASSWORD for local scene staging.")
    # obsws-python logs connection parameters (including the password) at INFO.
    logging.getLogger("obsws_python").setLevel(logging.CRITICAL)
    client = obsws_python.ReqClient(
        host="127.0.0.1", port=port, password=password, timeout=10
    )
    if "authentication" not in client.base_client.server_hello["d"]:
        client.disconnect()
        raise UsageError("Enable password authentication in OBS WebSocket settings.")
    return client


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for cmd in ("image", "video", "resume", "stage"):
        p = commands.add_parser(cmd)
        p.add_argument(
            "--port", type=int, default=4455, help="Local OBS WebSocket port"
        )
        if cmd == "stage":
            p.add_argument("file", type=Path)
            continue
        p.add_argument(
            "--output-dir", type=lambda s: Path(s).expanduser(), default=DEFAULT_DIR
        )
        p.add_argument("--download-only", action="store_true", help="Skip OBS")
        if cmd == "resume":
            p.add_argument("job_id")
            continue
        p.add_argument("prompt")
        p.add_argument(
            "--confirm", action="store_true", help="Upload inputs and spend credits"
        )
        if cmd == "video":
            p.add_argument("--image", type=Path, help="Starting image to upload")
            p.add_argument("--seconds", type=int, default=3, choices=range(1, 21))
    return parser.parse_args(argv)


def main(argv=None):
    args = parse(argv)
    phase = "local file"
    try:
        if args.command == "stage":
            path = args.file.expanduser().resolve(strict=True)
        else:
            phase = "PixelDojo"
            if not os.environ.get("PIXELDOJO_API_KEY", "").strip():
                raise UsageError("Set PIXELDOJO_API_KEY for generation or resume.")
            path = generate(args)
            if path is None:
                return 0
            path = path.resolve(strict=True)
            print(f"Saved: {path}", flush=True)
            if args.download_only:
                return 0
        phase = "OBS"
        with connect(args.port) as obs:
            stage(obs, path)
        return 0
    except UsageError as exc:
        print(exc, file=sys.stderr)
    except KeyboardInterrupt:
        print("Interrupted. Resume any submitted job by ID.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - redact third-party exceptions at the CLI boundary
        # Provider errors can include signed media URLs. Never echo the raw response.
        advice = {
            "PixelDojo": "Check your key, credits and output folder. Resume a submitted job by ID.",
            "local file": "Check the file path.",
            "OBS": "Check OBS, port and password. Inspect any partial scene and use stage with the local file.",
        }
        print(f"{phase} error ({type(exc).__name__}). {advice[phase]}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
