"""Config & paths. Everything lives in the user's Library — no root daemons."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .printers import PROFILES, Profile, current

PROFILE = current()  # T02_PRINTER: each printer has its own folders, port and queue
APP_DIR = Path(os.environ.get("T02_HOME", Path.home() / "Library/Application Support" / PROFILE.data_dir))
SPOOL_DIR = APP_DIR / "spool"
FAILED_DIR = APP_DIR / "failed"
CONFIG_FILE = APP_DIR / "config.json"
STATUS_FILE = APP_DIR / "status.json"   # published by the bridge, read by the menu-bar app
LOG_DIR = Path(os.environ.get("T02_LOG_DIR", Path.home() / "Library/Logs" / PROFILE.data_dir))


@dataclass
class Config:
    model: str = "t02"                 # key in printers.PROFILES
    printer_name: str = "T02"          # BLE advertised name
    address: str | None = None         # CoreBluetooth UUID, cached after first success
    host: str = "127.0.0.1"            # only ever listen on loopback
    port: int = 9100                   # CUPS queue points at socket://127.0.0.1:9100
    chunk_size: int = 128
    delay_ms: int = 20
    density: int = 2                   # 1 light … 4 (T02) or 5 (B21 Pro) darkest (PPD can override per job)
    dither: str = "auto"               # auto | floyd | atkinson | threshold
    photo_dither: str = "atkinson"     # grey areas in "auto" mode: atkinson | floyd
    threshold: int = 160
    trim: bool = True
    extra_feed: int = 0
    label_type: int = 1                # B21 Pro: 1 gaps, 2 black mark, 3 continuous, 5 transparent
    max_attempts: int = 6              # BLE attempts before a job lands in failed/
    notify: bool = True                # macOS notifications on errors
    keepalive_seconds: int = 60        # keep BLE link open between jobs (0 = disconnect each time)
    failed_retention_days: int = 7     # failed/ jobs older than this are purged

    @property
    def profile(self) -> Profile:
        return PROFILES[self.model]

    @classmethod
    def for_model(cls, model: str, **overrides) -> "Config":
        return cls(model=model, **{**PROFILES[model].defaults, **overrides})

    @classmethod
    def load(cls) -> "Config":
        cfg = cls.for_model(PROFILE.key)
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text())
            known = {f.name for f in fields(cls)}
            for k, v in data.items():
                if k in known and k != "model":
                    setattr(cfg, k, v)
        return cfg

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n")
        tmp.replace(CONFIG_FILE)


def ensure_dirs() -> None:
    for d in (APP_DIR, SPOOL_DIR, FAILED_DIR):
        d.mkdir(parents=True, exist_ok=True)
