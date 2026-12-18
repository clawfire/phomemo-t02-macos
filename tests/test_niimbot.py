"""NIIMBOT B21 Pro: protocol bytes, rendering, and a simulated printer dialogue."""

from __future__ import annotations

import asyncio
import hashlib

import pytest
from PIL import Image, ImageDraw

from t02bridge import ble, niimbot as nb, niimbot_ble, pipeline, server
from t02bridge.config import Config
from t02bridge.printers import PROFILES
from t02bridge.testpage import make_testpage
from test_pipeline import header_bytes

# sha256 of the job niimbluelib (D110M_V4 print task) builds for picture()
REFERENCE_SHA256 = "0ea5d12453614644bd23baace62d189afdc84010ceba6e8ac4ed8f709635047f"


def b21(**kw) -> Config:
    return Config.for_model("b21pro", **kw)


def picture(w=472, h=420) -> Image.Image:
    """Exercises every row type: blank, repeated, sparse, unique, across the 200-row split."""
    img = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 20, w - 1, 24], fill=0)
    d.point([(3, 40), (200, 40), (w - 1, 40)], fill=0)
    d.line([(0, 60), (w - 1, 330)], fill=0, width=9)
    d.rectangle([10, 380, 60, h - 1], fill=0)
    return img


def stream(*pages: Image.Image, ints=(), dpi=300) -> bytes:
    return b"RaS3" + b"".join(
        header_bytes(">", p.width, p.height, ints=ints, dpi=dpi) + p.tobytes() for p in pages)


# ---------------------------------------------------------------- bytes
def test_job_is_byte_identical_to_niimbluelib():
    job = pipeline.prepare(stream(picture()), b21(dither="threshold"))
    assert hashlib.sha256(bytes(job.payload)).hexdigest() == REFERENCE_SHA256


def test_packet_framing():
    assert nb.packet(nb.CONNECT).hex() == "035555c10101c1aaaa"
    assert nb.packet(nb.HEARTBEAT, b"\x04").hex() == "5555dc0104d9aaaa"


def test_parser_handles_fragments_and_garbage():
    raw = b"\x99\x12" + nb.packet(0xB3, bytes(4)) + nb.packet(0xE4)
    buf, got = bytearray(), []
    for i in range(0, len(raw), 5):
        buf += raw[i:i + 5]
        got += nb.parse(buf)
    assert [p.cmd for p in got] == [0xB3, 0xE4] and not buf


def test_replies_recorded_on_a_real_b21_pro():
    # dumps published in niimbluelib (firmware 3.13, 40 × 60 mm roll)
    health = nb.parse_health(bytes.fromhex("1dc7024d0000010000"))
    assert health == nb.Health(battery=50, lid_closed=True, paper=True, tag_ok=True)
    assert nb.parse_roll(bytes.fromhex("0046030b01003c029401d801900000000000")) == (40.0, 60.0)
    assert nb.parse_roll(bytes.fromhex("00230023")) is None  # firmware 3.09: short answer


# ---------------------------------------------------------------- rendering
def test_50mm_label_is_cropped_evenly_not_scaled():
    page = Image.new("L", (591, 354), 255)
    ImageDraw.Draw(page).rectangle([295, 0, 295, 353], fill=0)  # centre line
    job = pipeline.prepare(stream(page), b21(dither="threshold")).payload
    assert (job.pages[0].cols, job.pages[0].rows) == (576, 354)
    assert job.pages[0].packets[-1][-5:-3] == (295 - 8).to_bytes(2, "big")


def test_narrow_label_keeps_its_size_and_blank_rows():
    job = pipeline.prepare(stream(Image.new("L", (354, 236), 255)), b21()).payload
    assert (job.pages[0].cols, job.pages[0].rows) == (360, 236)  # padded to whole bytes, no trim


def test_ppd_options():
    job = pipeline.prepare(stream(picture(), ints=(5, 2, 3)), b21()).payload
    assert (job.density, job.label_type) == (5, nb.LABEL_CONTINUOUS)
    assert pipeline.prepare(stream(picture()), b21()).payload.density == 3


def test_test_page_is_one_50x30_label():
    job = pipeline.prepare(make_testpage(PROFILES["b21pro"]), b21()).payload
    assert [(p.cols, p.rows) for p in job.pages] == [(576, 354)]


def test_name_matching():
    p = PROFILES["b21pro"]
    assert ble.name_matches("B21_Pro-H613040618", "B21 Pro", p)
    assert not ble.name_matches("B21-C2B", "B21 Pro", p)
    assert not ble.name_matches("T02-1234", "T02", PROFILES["t02"])  # T02 stays strict


# ---------------------------------------------------------------- simulated printer
class FakePrinter:
    """Answers like a B21 Pro, including its habit of dropping the packet after 'print start'."""

    def __init__(self, health="1dc7024d0000010000", roll="0046030b01003c029401d801900000000000",
                 page_error=None, fail_after_pages=None):
        self.health, self.roll = bytes.fromhex(health), bytes.fromhex(roll)
        self.page_error, self.fail_after_pages = page_error, fail_after_pages
        self.is_connected, self.notify = False, None
        self.buf, self.log = bytearray(), []
        self.pages, self.drop_next = 0, False
        self.sizes: list[tuple[int, int]] = []

        class Char:
            properties = ["notify", "write-without-response"]

        class Service:
            uuid, characteristics = niimbot_ble.SERVICE_UUID, [Char()]
        self.services = [Service()]

    async def connect(self): self.is_connected = True
    async def disconnect(self): self.is_connected = False
    async def start_notify(self, _c, cb): self.notify = cb

    async def write_gatt_char(self, _c, data, response):
        self.buf += data
        for p in nb.parse(self.buf):
            self.log.append(p.cmd)
            if self.drop_next:
                self.drop_next = False
                continue
            for cmd, body in self.answer(p):
                raw = nb.packet(cmd, body)
                self.notify(None, bytearray(raw[:6]))  # BLE may split replies
                self.notify(None, bytearray(raw[6:]))

    def answer(self, p):
        if p.cmd == nb.HEARTBEAT:
            return [(0xD9, self.health)]
        if p.cmd == nb.PAPER_INFO:
            return [(0x69, self.roll)]
        if p.cmd == nb.PRINTER_INFO:
            return [(0x48, b"\x03\x11")]
        if p.cmd == nb.PRINT_START:
            self.drop_next, self.pages = True, 0
            return [(0x02, b"\x01")]
        if p.cmd == nb.SET_PAGE_SIZE:
            self.sizes.append((int.from_bytes(p.data[2:4], "big"), int.from_bytes(p.data[:2], "big")))
            if self.page_error:
                return [(nb.PRINT_ERROR, bytes([self.page_error]))]
        if p.cmd == nb.PAGE_END:
            self.pages += 1
        if p.cmd == nb.PRINT_STATUS:
            if self.fail_after_pages is not None and self.pages > self.fail_after_pages:
                done, self.fail_after_pages = self.fail_after_pages, None
                return [(0xB3, done.to_bytes(2, "big") + bytes(4) + b"\x02" + bytes(3))]
            return [(0xB3, self.pages.to_bytes(2, "big") + b"\x64\x64")]
        if p.cmd in (nb.ROW_BITMAP, nb.ROW_EMPTY, nb.ROW_INDEXED):
            return []
        return [(nb.REPLY[p.cmd], b"\x01")]


def run(printer: FakePrinter, blob: bytes, monkeypatch, tmp_path):
    """Whole bridge, only BleakClient is fake. Returns (bridge, notifications)."""
    notes = []

    class Dev:
        address, name = "UUID-B21", "B21_Pro-TEST"

    async def find(*_a, **_k):
        return Dev()

    monkeypatch.setattr(ble, "find_printer", find)
    monkeypatch.setattr(niimbot_ble, "BleakClient", lambda *_a, **_k: printer)
    monkeypatch.setattr(Config, "save", lambda self: None)
    monkeypatch.setattr(server, "BACKOFF", [0])
    monkeypatch.setattr(server, "FAILED_DIR", tmp_path / "failed")
    monkeypatch.setattr(server, "notify", lambda _cfg, msg, sub="": notes.append(msg))
    (tmp_path / "failed").mkdir()
    job = tmp_path / "x.job"
    job.write_bytes(blob)

    async def scenario():
        b = server.Bridge(b21(delay_ms=0, max_attempts=2))
        await b._process(job, asyncio.get_running_loop())
        if b._idle_task:
            b._idle_task.cancel()
        return b

    return asyncio.run(scenario()), notes


def label(w=472, h=709):
    return picture(w, h)  # 40 × 60 mm, like the simulated roll


def test_print_dialogue(monkeypatch, tmp_path):
    printer = FakePrinter()
    b, notes = run(printer, stream(label(), label()), monkeypatch, tmp_path)
    steps = [c for c in printer.log if c not in (nb.ROW_BITMAP, nb.ROW_EMPTY, nb.ROW_INDEXED)]
    assert steps == [
        nb.CONNECT, nb.PRINTER_INFO, nb.HEARTBEAT, nb.PAPER_INFO,
        nb.SET_LABEL_TYPE, nb.SET_DENSITY, nb.PRINT_START,
        nb.PRINT_STATUS, nb.SET_PAGE_SIZE, nb.PAGE_END,
        nb.PRINT_STATUS, nb.SET_PAGE_SIZE, nb.PAGE_END,
        nb.PRINT_STATUS, nb.PRINT_END, nb.HEARTBEAT,
    ]
    assert b.status["last_job_ok"] and b.status["battery"] == 50 and b.status["roll"] == "40 × 60 mm"
    assert notes == []


def test_wrong_paper_size_prints_but_warns(monkeypatch, tmp_path):
    b, notes = run(FakePrinter(), stream(picture(591, 421)), monkeypatch, tmp_path)
    assert b.status["last_job_ok"]
    assert len(notes) == 1 and "40 × 60" in notes[0]


def test_untagged_roll_is_refused_once_with_a_clear_message(monkeypatch, tmp_path):
    printer = FakePrinter(page_error=0x14)
    b, notes = run(printer, stream(label()), monkeypatch, tmp_path)
    assert printer.log.count(nb.PRINT_START) == 1  # no pointless retry
    assert printer.log.count(nb.PRINT_END) == 1    # the printer is not left waiting
    assert b.status["last_job_ok"] is False and "NIIMBOT d'origine" in notes[-1]


def test_lid_open_is_reported_and_retried(monkeypatch, tmp_path):
    printer = FakePrinter(health="1dc7024d0100010000")
    _, notes = run(printer, stream(label()), monkeypatch, tmp_path)
    assert notes[:2] == ["Capot ouvert", "Capot ouvert"] and nb.PRINT_START not in printer.log


def test_retry_does_not_print_finished_pages_twice(monkeypatch, tmp_path):
    printer = FakePrinter(fail_after_pages=2)  # paper runs out after 2 labels out of 3
    b, _ = run(printer, stream(label(), label(), label()), monkeypatch, tmp_path)
    assert b.status["last_job_ok"] and len(printer.sizes) == 3 + 1
