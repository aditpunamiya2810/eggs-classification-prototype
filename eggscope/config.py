from dataclasses import dataclass
import os


def integer(name, default, low, high):
    value = int(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}.")
    return value


@dataclass(frozen=True)
class Settings:
    password: str = ""
    username: str = "reviewer"
    public_demo: bool = False

    max_body_bytes: int = 33 * 1024**2
    max_image_bytes: int = 10 * 1024**2
    max_video_bytes: int = 32 * 1024**2
    max_image_pixels: int = 8_000_000

    # Large videos remain in the browser.
    # Only individual JPEG samples are sent to the server.
    browser_video_max_bytes: int = 500_000_000
    browser_video_max_seconds: int = 90
    browser_video_max_samples: int = 450

    max_video_pixels: int = 1920 * 1080
    max_video_frames: int = 600
    max_video_seconds: int = 30
    max_job_seconds: int = 300

    requests_per_minute: int = 180
    device: str = "cpu"
    cpu_threads: int = 2
    allowed_origins: tuple = ()

    @classmethod
    def from_env(cls):
        video_mb = integer("EGGSCOPE_MAX_VIDEO_MB", 32, 1, 128)

        return cls(
            password=os.getenv("EGGSCOPE_PASSWORD", ""),
            username=os.getenv("EGGSCOPE_USERNAME", "reviewer"),
            public_demo=(
                os.getenv("EGGSCOPE_PUBLIC_DEMO", "false").lower()
                == "true"
            ),
            max_body_bytes=(video_mb + 1) * 1024**2,
            max_video_bytes=video_mb * 1024**2,
            max_image_bytes=integer(
                "EGGSCOPE_MAX_IMAGE_MB",
                min(10, video_mb),
                1,
                video_mb,
            ) * 1024**2,
            max_video_frames=integer(
                "EGGSCOPE_MAX_VIDEO_FRAMES", 600, 1, 3000
            ),
            max_video_seconds=integer(
                "EGGSCOPE_MAX_VIDEO_SECONDS", 30, 1, 120
            ),
            max_job_seconds=integer(
                "EGGSCOPE_MAX_JOB_SECONDS", 300, 10, 1800
            ),
            requests_per_minute=integer(
                "EGGSCOPE_REQUESTS_PER_MINUTE", 180, 10, 1200
            ),
            device=os.getenv("EGGSCOPE_DEVICE", "cpu"),
            cpu_threads=integer(
                "EGGSCOPE_CPU_THREADS", 2, 1, 16
            ),
            allowed_origins=tuple(
                origin.strip().rstrip("/")
                for origin in os.getenv(
                    "EGGSCOPE_ALLOWED_ORIGINS", ""
                ).split(",")
                if origin.strip()
            ),
        )

    def validate(self):
        if not self.public_demo and len(self.password) < 16:
            raise ValueError(
                "Set EGGSCOPE_PASSWORD to a random password of "
                "at least 16 characters, or explicitly set "
                "EGGSCOPE_PUBLIC_DEMO=true for an unauthenticated demo."
            )

        if self.device not in {"cpu", "auto", "cuda"}:
            raise ValueError("Invalid EGGSCOPE_DEVICE.")
