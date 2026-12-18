"""Supported printers. One bridge instance drives one printer, picked with T02_PRINTER.

To add a model that speaks an existing protocol, add a Profile here, a PPD in
tools/gen_ppd.py and a `case` entry in printer.env.sh.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Profile:
    key: str                # value of T02_PRINTER
    name: str               # shown to the user
    short: str              # used inside sentences
    family: str             # wire protocol: "phomemo" | "niimbot"
    head_px: int            # printhead width, dots
    dpi: int
    data_dir: str           # folder name in ~/Library/{Application Support,Logs}
    queue: str              # CUPS queue
    ble_names: tuple[str, ...]  # normalised prefixes accepted by `scan`
    max_density: int
    defaults: dict = field(default_factory=dict)  # Config fields that differ


PROFILES = {
    "t02": Profile(
        key="t02", name="Phomemo T02", short="T02", family="phomemo",
        head_px=384, dpi=203, data_dir="PhomemoT02", queue="Phomemo_T02",
        ble_names=("T02", "Q02", "C02"), max_density=4,
    ),
    "b21pro": Profile(
        key="b21pro", name="NIIMBOT B21 Pro", short="B21 Pro", family="niimbot",
        head_px=576, dpi=300, data_dir="NiimbotB21Pro", queue="NIIMBOT_B21_Pro",
        ble_names=("B21PRO",), max_density=5,
        defaults={
            "printer_name": "B21 Pro", "port": 9101, "density": 3,
            "trim": False,              # die-cut labels: the page *is* the label
            "delay_ms": 10,
            "keepalive_seconds": 15,    # the phone app can't connect while we hold the link
        },
    ),
}


def current() -> Profile:
    key = os.environ.get("T02_PRINTER", "t02").lower()
    if key not in PROFILES:
        raise SystemExit(f"T02_PRINTER={key} : imprimante inconnue ({', '.join(PROFILES)})")
    return PROFILES[key]


def normalise(name: str) -> str:
    """'B21_Pro-H613040618' → 'B21PROH613040618'."""
    return re.sub(r"[^A-Z0-9]", "", name.upper())
