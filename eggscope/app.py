"""Fixed-model, bounded demo service."""
import asyncio
import anyio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import io
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import warnings

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

from .bundle import load_bundled_model
from .config import Settings
from .engine import ModelService
from .security import SecurityMiddleware
from .video import video_packets

BASE = Path(__file__).resolve().parent
log = logging.getLogger("eggscope")


def mark_assumed_setup(result, assumed):
    """Distinguish automatic assumptions from operator confirmation."""
    if assumed:
        result["setup_assumed"] = True
        result["setup_confirmed"] = False

        for detection in result.get("detections", []):
            if detection.get("candling_status") == "operator_confirmed":
                detection["candling_status"] = "assumed_compatible"

    return result


def create_app(service=None, settings=None):
    settings = settings or Settings.from_env()
    settings.validate()

    injected = service is not None
    service = service or ModelService()
    lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(app):
        if not injected:
            await run_in_threadpool(
                load_bundled_model,
                service,
                BASE.parent / "models",
                settings,
            )

        app.state.ready = True
        yield
        app.state.ready = False

    app = FastAPI(
        title="EggScope",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    app.state.ready = False
    app.add_middleware(SecurityMiddleware, settings=settings)

    app.mount(
        "/static",
        StaticFiles(directory=BASE / "static"),
        name="static",
    )

    @app.get("/healthz")
    def health():
        return {"status": "alive"}

    @app.get("/readyz")
    def ready():
        if not app.state.ready:
            raise HTTPException(503, "Starting")

        return {"status": "ready"}

    @app.get("/")
    def index():
        return FileResponse(BASE / "static/index.html")

    @app.get("/capture-setup")
    def guide():
        return FileResponse(
            BASE.parent / "CAPTURE_SETUP.md",
            media_type="text/plain",
        )

    @app.get("/api/status")
    def status():
        loaded = (
            app.state.ready
            and service.status().get("loaded", False)
        )

        return {
            "loaded": loaded,
            "model": {
                "name": "EggScope bundled models",
                "pipeline": "egg_detection_then_fertility",
                "classifier_loaded": True,
                "profile": {"confidence": .25},
            } if loaded else None,
            "limits": {
                "image_max_bytes": settings.max_image_bytes,
                "image_max_pixels": settings.max_image_pixels,
                "browser_video_max_bytes": (
                    settings.browser_video_max_bytes
                ),
                "browser_video_max_seconds": (
                    settings.browser_video_max_seconds
                ),
                "browser_video_max_samples": (
                    settings.browser_video_max_samples
                ),
                "server_video_max_bytes": settings.max_video_bytes,
                "server_video_max_seconds": settings.max_video_seconds,
                "server_video_max_frames": settings.max_video_frames,
            },
        }

    def validate(mode, confidence):
        if not app.state.ready:
            raise HTTPException(503, "Models are starting.")

        if mode not in {"single", "tray"}:
            raise HTTPException(400, "Choose single or tray mode.")

        if confidence is not None and not .01 <= confidence <= .99:
            raise HTTPException(
                400,
                "Confidence must be between 0.01 and 0.99.",
            )

    @app.post("/api/predict")
    def predict(
        image: UploadFile = File(...),
        confidence: float | None = Form(None),
        return_image: bool = Form(True),
        capture_mode: str = Form("single"),
        setup_confirmed: bool = Form(False),
        experimental_tray: bool = Form(False),
        setup_assumed: bool = Form(False),
    ):
        acquired = False

        try:
            validate(capture_mode, confidence)

            acquired = lock.acquire(blocking=False)

            if not acquired:
                raise HTTPException(
                    429,
                    "Another analysis is running. Try again shortly.",
                )

            raw = image.file.read(settings.max_image_bytes + 1)

            if len(raw) > settings.max_image_bytes:
                raise HTTPException(413, "Image exceeds upload limit.")

            with warnings.catch_warnings():
                warnings.simplefilter(
                    "error", Image.DecompressionBombWarning
                )

                with Image.open(io.BytesIO(raw)) as source:
                    if (
                        source.width * source.height
                        > settings.max_image_pixels
                    ):
                        raise ValueError(
                            "Use an image of "
                            f"{settings.max_image_pixels / 1_000_000:g} "
                            "megapixels or smaller."
                        )

                    frame = ImageOps.exif_transpose(source).convert("RGB")
                    frame.load()

            result = service.predict(
                frame,
                confidence=confidence,
                return_image=return_image,
                capture_mode=capture_mode,
                setup_confirmed=(setup_confirmed or setup_assumed),
                experimental_tray=experimental_tray,
            )

            mark_assumed_setup(
                result,
                setup_assumed and not setup_confirmed,
            )

            result["processed_at_utc"] = (
                datetime.now(timezone.utc).isoformat()
            )

            return result

        except (
            ValueError,
            OSError,
            Image.DecompressionBombWarning,
            Image.DecompressionBombError,
        ) as exc:
            raise HTTPException(400, str(exc)) from exc

        except RuntimeError as exc:
            log.exception("Image inference failed")

            raise HTTPException(
                500,
                "Inference failed. Check server logs.",
            ) from exc

        finally:
            image.file.close()

            if acquired:
                lock.release()

    @app.post("/api/video/predict")
    async def video(
        request: Request,
        video: UploadFile = File(...),
        confidence: float | None = Form(None),
        capture_mode: str = Form("single"),
        setup_confirmed: bool = Form(False),
        experimental_tray: bool = Form(False),
        setup_assumed: bool = Form(False),
    ):
        path = None
        acquired = False

        try:
            validate(capture_mode, confidence)

            suffix = Path(video.filename or "").suffix.lower()

            if suffix not in {
                ".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"
            }:
                raise HTTPException(
                    400,
                    "Choose an MP4, MOV, AVI, MKV or WebM video.",
                )

            acquired = lock.acquire(blocking=False)

            if not acquired:
                raise HTTPException(
                    429,
                    "Another analysis is running. Try again shortly.",
                )

            fd, name = tempfile.mkstemp(
                suffix=suffix,
                prefix="eggscope-",
            )
            path = Path(name)

            with os.fdopen(fd, "wb") as target:
                total = 0

                while chunk := await video.read(1024**2):
                    total += len(chunk)

                    if total > settings.max_video_bytes:
                        raise HTTPException(
                            413,
                            "Video exceeds upload limit.",
                        )

                    target.write(chunk)

            if total == 0:
                raise HTTPException(400, "Video is empty.")

        except BaseException:
            if path:
                path.unlink(missing_ok=True)

            if acquired:
                lock.release()

            raise

        finally:
            await video.close()

        cancel = threading.Event()

        generator = video_packets(
            path,
            service,
            confidence,
            capture_mode,
            setup_confirmed or setup_assumed,
            experimental_tray,
            settings,
            cancel,
        )

        sentinel = object()

        async def stream():
            try:
                while True:
                    if await request.is_disconnected():
                        break

                    worker = asyncio.create_task(
                        run_in_threadpool(
                            next,
                            generator,
                            sentinel,
                        )
                    )

                    try:
                        packet = await asyncio.shield(worker)

                    except asyncio.CancelledError:
                        cancel.set()

                        with anyio.CancelScope(shield=True):
                            await worker

                        raise

                    if packet is sentinel:
                        break

                    if packet.get("type") == "frame":
                        mark_assumed_setup(
                            packet["frame"],
                            setup_assumed and not setup_confirmed,
                        )

                    yield json.dumps(
                        packet,
                        allow_nan=False,
                    ) + "\n"

            except asyncio.CancelledError:
                raise

            except Exception:
                log.exception("Video processing stopped")

                detail = (
                    "Video stopped: invalid codec or a processing "
                    "limit was reached. Server uploads allow "
                    f"{settings.max_video_bytes / 1024**2:g} MiB, "
                    f"{settings.max_video_seconds} seconds and "
                    f"{settings.max_video_frames} frames. "
                    "Use browser sampling for large videos. "
                    "Completed frames remain in the CSV."
                )

                yield json.dumps({
                    "type": "error",
                    "detail": detail,
                }) + "\n"

            finally:
                cancel.set()

                with anyio.CancelScope(shield=True):
                    try:
                        await run_in_threadpool(generator.close)
                    finally:
                        path.unlink(missing_ok=True)
                        lock.release()

        return StreamingResponse(
            stream(),
            media_type="application/x-ndjson",
            headers={"X-Accel-Buffering": "no"},
        )

    return app
