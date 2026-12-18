"""NIIMBOT wire protocol, as spoken by the B21 Pro (print task "D110M_V4").

Unlike the T02 (a one-way byte stream), NIIMBOT is a request/response protocol:

    55 55 <cmd> <len> <data…> <xor of cmd, len, data> AA AA

Print job:
    23 label type · 21 density · 01 print start (9 bytes)
    per page:  A3 status (no reply awaited) · 13 page size (13 bytes) · rows · E3 page end
    A3 status, polled until every page is out · F3 print end

Written from the documentation and behaviour of niimbluelib (MultiMote, MIT);
tests/test_niimbot.py compares our bytes with that library's output.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image

from .imaging import pack_rows

HEAD, TAIL = b"\x55\x55", b"\xaa\xaa"

CONNECT, HEARTBEAT, PAPER_INFO, PRINTER_INFO = 0xC1, 0xDC, 0x59, 0x40
SET_LABEL_TYPE, SET_DENSITY, PRINT_START = 0x23, 0x21, 0x01
SET_PAGE_SIZE, PAGE_END, PRINT_END, PRINT_STATUS = 0x13, 0xE3, 0xF3, 0xA3
ROW_BITMAP, ROW_INDEXED, ROW_EMPTY = 0x85, 0x83, 0x84

NOT_SUPPORTED, PRINT_ERROR = 0x00, 0xDB
REPLY = {
    CONNECT: 0xC2, HEARTBEAT: 0xD9, PAPER_INFO: 0x69, PRINTER_INFO: 0x48,
    SET_LABEL_TYPE: 0x33, SET_DENSITY: 0x31, PRINT_START: 0x02,
    SET_PAGE_SIZE: 0x14, PAGE_END: 0xE4, PRINT_END: 0xF4, PRINT_STATUS: 0xB3,
}

MODEL_B21_PRO = 785
LABEL_GAPS, LABEL_BLACK_MARK, LABEL_CONTINUOUS, LABEL_TRANSPARENT = 1, 2, 3, 5

ERRORS = {
    0x01: "Capot ouvert",
    0x02: "Plus de papier",
    0x03: "Batterie faible",
    0x04: "Problème de batterie",
    0x05: "Impression annulée sur l'imprimante",
    0x07: "Tête d'impression en surchauffe",
    0x08: "Plus de papier",
    0x09: "Imprimante occupée",
    0x0B: "Imprimante trop froide",
    0x10: "Rouleau incompatible",
    0x14: "Rouleau non reconnu : il faut un rouleau NIIMBOT d'origine (avec sa puce)",
    0x1D: "Rouleau non reconnu : il faut un rouleau NIIMBOT d'origine (avec sa puce)",
}
# Trying again won't help with these.
FATAL_ERRORS = {0x05, 0x10, 0x14, 0x1D}


@dataclass
class Packet:
    cmd: int
    data: bytes


def packet(cmd: int, data: bytes = b"\x01") -> bytes:
    if len(data) > 255:
        raise ValueError("packet too long")
    body = bytes([cmd, len(data)]) + data
    checksum = 0
    for b in body:
        checksum ^= b
    raw = HEAD + body + bytes([checksum]) + TAIL
    return b"\x03" + raw if cmd == CONNECT else raw


def parse(buf: bytearray) -> list[Packet]:
    """Take every complete packet out of buf; what's left is an unfinished one."""
    out = []
    while True:
        start = buf.find(HEAD)
        if start < 0:
            del buf[:max(0, len(buf) - 1)]  # maybe half a header
            return out
        del buf[:start]
        if len(buf) < 4 or len(buf) < 7 + buf[3]:
            return out
        end = 7 + buf[3]
        raw = bytes(buf[:end])
        checksum = 0
        for b in raw[2:-3]:
            checksum ^= b
        if raw[-2:] != TAIL or raw[-3] != checksum:
            del buf[:1]  # not a real header: resynchronise
            continue
        del buf[:end]
        out.append(Packet(raw[2], raw[4:-3]))


def _u16(n: int) -> bytes:
    return n.to_bytes(2, "big")


@dataclass
class Page:
    rows: int
    cols: int
    packets: list[bytes]


@dataclass
class NiimbotJob:
    """What the transport needs to run the dialogue. bytes(job) is for dry-run."""
    pages: list[Page]
    density: int = 3
    label_type: int = LABEL_GAPS
    done: int = 0  # pages already out, so a retry doesn't print them twice

    def init_packets(self, total: int) -> list[tuple[int, bytes]]:
        return [
            (SET_LABEL_TYPE, bytes([self.label_type])),
            (SET_DENSITY, bytes([self.density])),
            (PRINT_START, _u16(total) + bytes([0, 0, 0, 0, 0, 1, 0])),  # 1 colour, normal speed
        ]

    def __bytes__(self) -> bytes:
        out = b"".join(packet(c, d) for c, d in self.init_packets(len(self.pages)))
        for p in self.pages:
            out += packet(PRINT_STATUS) + packet(SET_PAGE_SIZE, page_size(p))
            out += b"".join(p.packets) + packet(PAGE_END)
        return out + packet(PRINT_END)

    def __len__(self) -> int:
        return len(bytes(self))


def page_size(p: Page) -> bytes:
    return _u16(p.rows) + _u16(p.cols) + _u16(1) + bytes(7)  # 1 copy, no cutter


def encode_page(bw: Image.Image, head_px: int) -> Page:
    """Rows → packets: blank runs, sparse rows (≤ 6 dots) as indexes, the rest as bitmap."""
    if bw.width > head_px:
        raise ValueError(f"page wider than the printhead ({bw.width} > {head_px} px)")
    stride = bw.width // 8
    third = head_px // 8 // 3
    data = pack_rows(bw)
    rows = [data[i:i + stride] for i in range(0, len(data), stride)]
    out: list[bytes] = []
    y = 0
    while y < len(rows):
        row = rows[y]
        limit = min(len(rows), (y // 200 + 1) * 200)  # same split as the reference encoder
        end = y + 1
        while end < limit and rows[end] == row:
            end += 1
        pos, repeat = _u16(y), bytes([end - y])
        if not any(row):
            out.append(packet(ROW_EMPTY, pos + repeat))
        else:
            # dots per third of the head: the firmware uses it to balance the heat
            counts = bytes(sum(b.bit_count() for b in row[i * third:(i + 1) * third]) for i in range(3))
            if sum(counts) <= 6:
                dots = b"".join(_u16(i * 8 + bit) for i, b in enumerate(row)
                                for bit in range(8) if b & (0x80 >> bit))
                out.append(packet(ROW_INDEXED, pos + counts + repeat + dots))
            else:
                out.append(packet(ROW_BITMAP, pos + counts + repeat + row))
        y = end
    return Page(rows=len(rows), cols=bw.width, packets=out)


# ---------------------------------------------------------------- replies
@dataclass
class Health:
    battery: int
    lid_closed: bool
    paper: bool
    tag_ok: bool  # the roll's NFC tag was read


def parse_health(d: bytes) -> Health | None:
    if len(d) < 9:
        return None
    battery = d[2] * 25 if d[2] <= 4 else d[2]
    return Health(battery=battery, lid_closed=d[4] == 0, paper=d[5] == 0, tag_ok=d[6] != 0)


def parse_roll(d: bytes) -> tuple[float, float] | None:
    """(width, height) in mm of the loaded label. Only recent firmware answers in full."""
    if len(d) != 18:
        return None
    u16 = lambda i: int.from_bytes(d[i:i + 2], "big")  # noqa: E731
    gap, total, width = u16(5) / 10, u16(7) / 10, u16(11) / 10
    height = total - gap  # the B21 Pro counts the gap in the total
    return (width, height) if width > 0 and height > 0 else None


def parse_status(d: bytes) -> tuple[int, int]:
    """(pages printed, error code)."""
    if len(d) < 4:
        raise ValueError("short status reply")
    return int.from_bytes(d[:2], "big"), d[6] if len(d) == 10 else 0


def size_mismatch(page: Page, roll: tuple[float, float], dpi: int) -> str | None:
    w, h = page.cols * 25.4 / dpi, page.rows * 25.4 / dpi
    rw, rh = roll
    # the head is ~1 mm narrower than a 50 mm label, hence the tolerance
    if abs(w - rw) <= 2.5 and abs(h - rh) <= 2.5:
        return None
    return f"Document en {w:.0f} × {h:.0f} mm, étiquettes de {rw:.0f} × {rh:.0f} mm : vérifie la taille du papier"
