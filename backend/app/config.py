import logging
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

log = logging.getLogger("iot")

THRESHOLD_MODES = ("auto", "dynamic", "static", "either", "both")


def load_env_file(path=".env"):
    # tiny .env reader so no extra package is needed; real environment variables win
    p = Path(path)
    if not p.is_file():
        return
    # Windows PowerShell may write a UTF-8 BOM; ignore it on read so the first
    # setting (usually SECRET_KEY) is parsed like every other line.
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass
class Settings:
    artifact_dir: Path = Path("artifacts")
    smd_dir: Path = Path("data/ServerMachineDataset")
    db_path: str = "data/monitor.db"
    secret_key: str = ""
    jwt_algorithm: str = "HS256"
    token_ttl_minutes: int = 480
    admin_username: str = "admin"
    admin_password: str = "admin123"

    # which threshold decides an alert: dynamic, static, either (OR), both (AND),
    # or auto = whatever each machine's artifact was tuned with (falls back to dynamic)
    threshold_mode: str = "auto"
    # cap a score at the current threshold before it goes into the rolling history, so a long
    # anomaly can't drag its own threshold up. None = use the artifact's setting (default off)
    dyn_clip_history: Optional[bool] = None

    max_rows_per_request: int = 5000
    sample_interval_seconds: float = 60.0
    incident_gap_rows: int = 5
    incident_scan_limit: int = 20000
    torch_threads: int = 2

    cors_origins: list = field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"]
    )
    cors_origin_regex: str = r"http://(localhost|127\.0\.0\.1):\d+"   # any local dev port

    def __post_init__(self):
        self.artifact_dir = Path(self.artifact_dir)
        self.smd_dir = Path(self.smd_dir)
        if self.threshold_mode not in THRESHOLD_MODES:
            raise ValueError(f"THRESHOLD_MODE must be one of {THRESHOLD_MODES}")
        if not self.secret_key:
            self.secret_key = secrets.token_urlsafe(32)
            log.warning("SECRET_KEY not set, using a random one. Logins reset on every restart.")
        elif self.secret_key in {"change-me-to-a-long-random-string", "change-me"}:
            log.warning("SECRET_KEY is still an example value. Set a private random key in .env.")
        if self.admin_password in {"admin123", "change-me-too", "change-me"}:
            log.warning("ADMIN_PASSWORD is still a demo/example value. Set a private password in .env.")

    @classmethod
    def from_env(cls, env_file=".env"):
        load_env_file(env_file)
        kw = {}

        def put(key, name, cast=str):
            value = os.environ.get(name)
            if value not in (None, ""):
                kw[key] = cast(value)

        def truthy(v):
            return v.strip().lower() in ("1", "true", "yes", "on")

        def csv(v):
            return [p.strip() for p in v.split(",") if p.strip()]

        put("artifact_dir", "ARTIFACT_DIR", Path)
        put("smd_dir", "SMD_DIR", Path)
        put("db_path", "DB_PATH")
        put("secret_key", "SECRET_KEY")
        put("token_ttl_minutes", "TOKEN_TTL_MINUTES", int)
        put("admin_username", "ADMIN_USERNAME")
        put("admin_password", "ADMIN_PASSWORD")
        put("threshold_mode", "THRESHOLD_MODE")
        put("dyn_clip_history", "DYN_CLIP_HISTORY", truthy)   # unset = use the artifact's setting
        put("max_rows_per_request", "MAX_ROWS_PER_REQUEST", int)
        put("sample_interval_seconds", "SAMPLE_INTERVAL_SECONDS", float)
        put("torch_threads", "TORCH_THREADS", int)
        put("cors_origins", "CORS_ORIGINS", csv)
        put("cors_origin_regex", "CORS_ORIGIN_REGEX")
        return cls(**kw)
