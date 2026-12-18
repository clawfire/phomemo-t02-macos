"""Spooled bytes → printer bytes. Pure CPU work, no Bluetooth (easy to test)."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

from . import niimbot, raster
from .config import Config
from .imaging import RenderOptions, fit_label, load_image_file, render_page, to_bilevel, trim_blank
from .protocol import JobSettings, build_job, estimated_print_seconds

# cupsInteger slots written by the PPD options (see tools/gen_ppd.py)
OPT_DENSITY, OPT_DITHER, OPT_FEED, OPT_TRIM = 0, 1, 2, 3
OPT_LABEL = 2  # B21 Pro: label type instead of paper feed
DITHER_CODES = {1: "floyd", 2: "threshold", 3: "atkinson"}


@dataclass
class PreparedJob:
    payload: bytes | niimbot.NiimbotJob
    pages: int
    seconds: float
    settings: JobSettings


def _options_from_header(h: raster.PageHeader, cfg: Config) -> tuple[JobSettings, RenderOptions]:
    ints = h.integers + [0] * 16
    density = ints[OPT_DENSITY] if 1 <= ints[OPT_DENSITY] <= cfg.profile.max_density else cfg.density
    dither = DITHER_CODES.get(ints[OPT_DITHER], cfg.dither)
    if cfg.profile.family == "niimbot":
        return (
            JobSettings(density=density, label_type=ints[OPT_LABEL] or cfg.label_type),
            RenderOptions(dither=dither, photo_dither=cfg.photo_dither, threshold=cfg.threshold, trim=cfg.trim),
        )
    feed = ints[OPT_FEED] if ints[OPT_FEED] else cfg.extra_feed
    trim = {1: True, 2: False}.get(ints[OPT_TRIM], cfg.trim)
    return (
        JobSettings(density=density, extra_feed=feed),
        RenderOptions(dither=dither, photo_dither=cfg.photo_dither, threshold=cfg.threshold, trim=trim),
    )


def prepare(blob: bytes, cfg: Config, override: dict | None = None) -> PreparedJob:
    """Decode a CUPS/PWG raster stream (or a plain image) into a printer job."""
    override = override or {}
    if raster.is_raster(blob):
        pages = raster.pages_from_bytes(blob)
        if not pages:
            raise ValueError("flux raster vide")
        settings, ropts = _options_from_header(pages[0].header, cfg)
        sources = [(p.image, p.header.hw_resolution[0]) for p in pages]
    elif blob[:5] == b"%PDF-":
        raise ValueError(f"PDF : imprime-le via ⌘P ou « lp -d {cfg.profile.queue} fichier.pdf » (macOS fait le rendu)")
    else:
        try:
            img = load_image_file(io.BytesIO(blob))  # type: ignore[arg-type]
        except Exception as exc:
            raise ValueError("format non reconnu (ni raster CUPS, ni image)") from exc
        settings = JobSettings(density=cfg.density, extra_feed=cfg.extra_feed, label_type=cfg.label_type)
        ropts = RenderOptions(dither=cfg.dither, photo_dither=cfg.photo_dither, threshold=cfg.threshold, trim=cfg.trim)
        sources = [(img, None)]

    for k, v in override.items():  # CLI flags win
        if hasattr(settings, k):
            setattr(settings, k, v)
        if hasattr(ropts, k):
            setattr(ropts, k, v)

    if cfg.profile.family == "niimbot":
        return _prepare_niimbot(sources, settings, ropts, cfg)

    bw_pages: list[Image.Image] = [render_page(img, ropts, dpi) for img, dpi in sources]
    return PreparedJob(
        payload=build_job(bw_pages, settings),
        pages=len(bw_pages),
        seconds=estimated_print_seconds(bw_pages),
        settings=settings,
    )


def _prepare_niimbot(sources, settings: JobSettings, ropts: RenderOptions, cfg: Config) -> PreparedJob:
    prof = cfg.profile
    pages = []
    for img, dpi in sources:
        img = fit_label(img, prof.head_px, prof.dpi, dpi)
        if ropts.trim:
            img = trim_blank(img, ropts.min_height)
        pages.append(niimbot.encode_page(to_bilevel(img, ropts), prof.head_px))
    return PreparedJob(
        payload=niimbot.NiimbotJob(pages, density=settings.density, label_type=settings.label_type),
        pages=len(pages),
        seconds=sum(p.rows for p in pages) * 25.4 / prof.dpi / 25 + 2,  # rough: 25 mm/s
        settings=settings,
    )
