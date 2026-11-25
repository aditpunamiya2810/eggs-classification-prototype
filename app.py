import os
from pathlib import Path
from dataclasses import replace

for variable, directory in [
    ("YOLO_CONFIG_DIR", "/tmp/eggscope-yolo"),
    ("MPLCONFIGDIR", "/tmp/eggscope-matplotlib"),
]:
    os.environ.setdefault(variable, directory)
    Path(os.environ[variable]).mkdir(parents=True, exist_ok=True)

from eggscope.app import create_app
from eggscope.config import Settings

settings = replace(
    Settings.from_env(),
    device="cpu",
    cpu_threads=1,
    max_body_bytes=4 * 1024**2,
    max_image_bytes=3 * 1024**2,
    max_video_bytes=3 * 1024**2,
    max_image_pixels=2_100_000,
    max_video_seconds=10,
    max_video_frames=120,
    max_job_seconds=180,
)

app = create_app(settings=settings)
