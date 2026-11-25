---
title: EggScope Prototype
emoji: 🥚
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
---

# EggScope deployment prototype

A simple password-protected web demo with your trained egg detector and fertility classifier already bundled. Choose Single egg or Tray, choose Image / Camera / Video, then Analyze. No model upload or manual model selection is needed.

This package is prepared for deployment; it has not been published to a live host. Docker and real model inference could not be executed in the build workspace. The included Docker build runs an actual detector/classifier smoke check and fails if either cannot load or predict. Local automated tests use injected model predictions and a stub decoder; they verify application behavior, not accuracy or real codec support.

## Deploy on Hugging Face Spaces

1. Extract this archive. Create a new Space with **Docker → Blank** at https://huggingface.co/new-space . Choose a private Space if the code/weights should not be public; the app password does not make a public repository private.
2. In the Space's **Settings → Variables and secrets**, add a **Secret** named `EGGSCOPE_PASSWORD`, with a random password at least 16 characters long. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(24))"`. The username defaults to `reviewer`. Never commit the password in a file.
3. Upload the **contents** of this folder to the repository root, including `Dockerfile`, `README.md`, `requirements.txt`, `run.py`, `eggscope/`, `scripts/`, `models/`, and `CAPTURE_SETUP.md`. Upload the actual `.pt` weights, not Git LFS pointer text. Do not upload the ZIP as the app, or wrap everything in an extra folder. Preserve the README's YAML block.
4. Wait for the Docker build and model smoke check. The log should show `Bundled detector and classifier inference smoke checks passed.` Startup then loads the fixed models again. Readiness is `/readyz`.
5. Open the app's direct **https://YOUR-SPACE.hf.space** URL. Enter `reviewer` and your secret in the browser sign-in prompt. Use the direct app URL for camera permission and sign-in, rather than an embedded preview.
6. Test an image, then a short video. Select Tray to count multiple eggs. Download the CSV before refreshing the tab.

CPU hosting is the default; no GPU is needed to run the demo, but inference may be slow. A host may sleep or enforce request/time limits. Start with a 2–5 second, low-frame-rate clip; a 30-second clip is an upload limit, not a performance promise. Keep streaming responses unbuffered on your proxy.

Hugging Face Docker documentation: https://huggingface.co/docs/hub/spaces-sdks-docker

## Run with Docker locally

Install Docker with Compose. In this folder:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(24))"
```

Paste the generated value after `EGGSCOPE_PASSWORD=` in `.env`, then:

```bash
docker compose up --build -d
docker compose logs -f
```

Open http://localhost:7860 and sign in as `reviewer`. The Compose port binds to localhost. For a remote server, put an HTTPS reverse proxy in front of that port. Camera access needs HTTPS except on localhost. If hosting through a trusted reverse proxy, configure `FORWARDED_ALLOW_IPS` to its exact address/range so per-client rate limiting uses the intended client IP; never blindly trust arbitrary forwarded headers. Use one worker/replica for this small demo's in-memory admission limits.

Stop with `docker compose down`. Update by rebuilding and recreating the container. Rotation of the password requires a restart. HTTP Basic sign-in is browser-managed; use a private window for separate reviewer sessions. Secrets protect the app, not repository contents.

## What works

| Mode/source | Behavior |
| --- | --- |
| Single egg | Detects eggs; classifies an eligible crop after candling confirmation and capture checks. Multiple detections prevent a single-egg assessment. |
| Tray | Detects/counts multiple eggs. Fertility is unassessed by default. Optional experimental classification applies the single-egg classifier to eligible tray crops. |
| Image | Annotated result and one CSV row. |
| Live camera | Repeated snapshots at inference speed; analyzed frames are logged. This does not process every camera frame. |
| Video upload | Sequentially analyzes each frame returned by the decoder, including zero-egg frames. No intentional frame skipping. A count mismatch or interruption is explicit. |
| CSV | UTC processing time, camera capture time where available, video time and its timing basis, egg count, class counts, and per-egg scores/boxes/reasons. Egg indices reset per frame; no unique-egg tracking across frames. |

“Uncandeled” in the source means **not candled**, with unknown fertility. It is not an Infertile label. “Unable to assess” includes unconfirmed candling, inadequate image quality, multiple eggs in single mode, ambiguous scores, and unsupported tray classification. Detection and fertility scores are separate. The confirmation checkbox records your statement; it cannot verify your physical setup.

The classifier was evaluated on single eggs only. The saved exploratory test reports 30/30 on ground-truth crops but only 21/30 correct localized-and-classified single images end to end, with nine extra detections. The app adds provisional quality rejection checks, so these figures are not its measured operational accuracy. No target-camera accuracy or independent tray fertility accuracy has been measured. See `models/evaluation.json`, `models/dataset_audit.json` and `CAPTURE_SETUP.md`.

No camera orientation makes the model flawless. Use transmitted candling light, stable exposure/focus, a repeatable mount, complete visible eggs, and sufficient pixels per egg. A camera roughly perpendicular to the tray helps repeatability. Validate each actual station and incubation-stage range using independently verified egg labels before making fertility claims.

## Deployment controls and limits

- Password authentication runs before multipart parsing, including for static files and the capture guide. Only minimal liveness/readiness endpoints are unauthenticated.
- Fixed local model weights have SHA-256 checks before load. No checkpoint upload, filesystem import, model reload, shell command or arbitrary URL endpoint exists.
- One image/video inference job at a time; additional jobs receive 429. At most two active POST requests and bounded request bodies, including chunked uploads. Default per-IP API rate limit: 180 requests/minute. These are single-process controls for a reviewer demo, not a distributed traffic protection service.
- Default image limit: 10 MiB and 8 megapixels. Video: 32 MiB, 1920×1080 pixels, 30 seconds and 600 frames; whichever limit is reached first applies. Metadata is checked when available; actual frames are checked during decode. A job time budget of 300 seconds is checked between frames; an individual native decode/inference operation cannot be forcibly interrupted mid-call.
- Partial video results stay in the browser log on errors or cancellation. Stop waits for an in-flight frame on the server before releasing resources. Upload spools and video files are deleted after completion, cancellation or handled failure; abnormal process termination relies on container ephemeral storage cleanup. No uploaded media or CSV is saved as an application database.
- Browser logs belong to the current tab. Download before closing/refreshing. Media is transmitted to the host for processing. Host/proxy access logs and retention remain under the hosting operator's control.
- Docker runs as UID 1000; Compose uses a read-only filesystem with bounded temporary storage. Runtime caches are under `/tmp`. Model files are not writable by the app user.

Environment settings: `EGGSCOPE_USERNAME` (reviewer), `EGGSCOPE_PASSWORD` (required), `EGGSCOPE_CPU_THREADS` (2), `EGGSCOPE_DEVICE` (cpu), `EGGSCOPE_MAX_IMAGE_MB` (10), `EGGSCOPE_MAX_VIDEO_MB` (32), `EGGSCOPE_MAX_VIDEO_FRAMES` (600), `EGGSCOPE_MAX_VIDEO_SECONDS` (30), `EGGSCOPE_MAX_JOB_SECONDS` (300), `EGGSCOPE_REQUESTS_PER_MINUTE` (180), `PORT` (7860). The image byte limit must not exceed the video byte limit. Advanced `EGGSCOPE_ALLOWED_ORIGINS` is a comma-separated explicit origin allowlist; normally leave unset. `EGGSCOPE_PUBLIC_DEMO=true` deliberately removes authentication and is not the default. This CPU Docker image does not enable CUDA merely by changing the device setting.

## Development and checks

Python 3.12, with dependencies installed in a virtual environment:

```bash
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0 torchvision==0.26.0
pip install -r requirements.txt
pip install httpx==0.28.1
python -m unittest discover -s tests -v
node --test tests/test_ui.cjs
python scripts/smoke_models.py
```

For local non-Docker serving set `EGGSCOPE_PASSWORD` in the shell environment before `python run.py`; `.env` is consumed by Docker Compose, not automatically by Python. Do not add workers without redesigning admission controls. Runtime dependencies are pinned directly; transitive packages and the base image may receive updates.

## Files

`eggscope/`: API, inference, media processing, authentication, simple UI. `models/`: trained detector/classifier, original evaluation/provenance, checksum manifest. `scripts/smoke_models.py`: real inference build check. `tests/`: behavioral and browser-logic tests. `Dockerfile` / `compose.yaml`: deployment configuration. `THIRD_PARTY.md`: dataset and dependency attribution.
