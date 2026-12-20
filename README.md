# PixelDojo Stream Scenes

Create a holding slide or a looping break video and add it to OBS Studio as a new scene. The command-line companion saves a local file, fits it inside your canvas, and mutes video audio. It leaves the program and preview selections to you. It never starts a stream or recording.

This independent community tool uses PixelDojo API credits and the WebSocket server included with OBS Studio 28 and later. It was developed with AI assistance and tested with OBS 33.0.3 on macOS using Python 3.12.

## Set up

1. Download and extract the [release archive](https://github.com/blovett80/pixeldojo-stream-scenes/releases/latest) or clone this repository. Open a terminal in the extracted directory.
2. Use Python 3.10 or newer. Create a virtual environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on macOS or Linux, or `.venv\Scripts\Activate.ps1` in PowerShell. Run `python -m pip install -r requirements.txt`.
3. For generation, set `PIXELDOJO_API_KEY` in the process environment using a [PixelDojo API key](https://pixeldojo.ai/api-platform). Keep secrets out of prompts, scripts and command history.
4. For staging, open **Tools → WebSocket Server Settings** in OBS Studio. Enable the server and password authentication. Set `OBS_WEBSOCKET_PASSWORD` in the process environment. The companion only connects to 127.0.0.1. Keep the server private and restrict inbound connections with your firewall. The default port is 4455. Append `--port 4456` if your server uses 4456.

## Make a holding slide

Run the first command to read the current estimate. Without `--confirm`, the companion makes no paid request and uploads no files. Confirming sends your prompt and any selected starting image to PixelDojo and spends credits.

```sh
python scenes.py image "Empty podcast desk, brass microphone, teal light, space for a title"
python scenes.py image "Empty podcast desk, brass microphone, teal light, space for a title" --confirm
```

The terminal prints the job ID, saved file and new scene name. In OBS, enter **Studio Mode** and select the new scene in Preview. Add your own title, then transition when ready.

## Make a break loop

Use a text prompt or supply a local starting image. Replace the example path with the file printed above. Starting images may be JPEG, PNG or WebP up to 50 MB. The video model accepts 1–20 seconds and uses 720p. The model determines the actual frame size and how closely the first and last frames match.

```sh
python scenes.py video "Slow drifting clouds over a quiet desert at dusk" --seconds 5 --confirm
python scenes.py video "Fixed camera, warm bokeh pulses gently" --image "/path/to/background.jpg" --seconds 3 --confirm
```

Each command creates a distinct scene. Video loops remain active offscreen so Studio Mode can preview them before a transition. Remove unused scenes to release their playback resources. Stills and videos use a landscape 16:9 request. OBS preserves the actual aspect ratio, which can leave small borders.

## Save, resume or stage offline

- Append `--download-only` to generate without OBS. Files go to a fresh folder under `~/PixelDojo/OBS` by default. Use `--output-dir "/path/to/assets"` to change that. Keep the files in place while OBS references them.
- If polling stops, use the printed ID or the saved `job.txt` with `resume` while the job is available. This reads the existing job and downloads to a new directory. It never submits a new generation. If submission stopped before an ID appeared, check your PixelDojo history before trying again.
- If OBS is closed or the connection fails, the file is still saved. Check for a partially created scene. Use `stage` with an existing local PNG, JPEG, WebP or MP4 to add a new scene without a PixelDojo key, upload or charge.

```sh
python scenes.py resume job_REPLACE_WITH_YOUR_ID --download-only
python scenes.py stage "/path/to/background.mp4"
```

## Verification

Run `python -m unittest discover -s tests -v` after installing the requirements. These tests use fixtures and require no credentials.

The first release was also exercised with real P-Image, text-to-video and image-to-video jobs. We decoded the local files, resumed a job without resubmission and verified a byte-identical MP4. In an isolated OBS profile we checked preview frames, mute, looping, canvas placement and the unchanged program scene, including after reopening the scene collection with external network access blocked. No broadcast or recording was started.

MIT license. This project is independent of the OBS Project.
