"""BLE transport for NIIMBOT printers: same interface as ble.T02Connection."""

from __future__ import annotations

import asyncio
import logging

from bleak import BleakClient
from bleak.backends.device import BLEDevice

from . import niimbot as nb
from .ble import PrinterError, PrinterRefused, PrinterUnreachable

log = logging.getLogger("t02.niimbot")

SERVICE_UUID = "e7810a71-73ae-499d-8c15-faa9aef0c3f2"
POLL_SECONDS = 0.3
STALL_SECONDS = 30.0  # no page progress for that long → give up and retry later


def printer_error(code: int) -> PrinterError:
    text = nb.ERRORS.get(code, f"Erreur d'impression n° {code}")
    return (PrinterRefused if code in nb.FATAL_ERRORS else PrinterError)(text)


class NiimbotConnection:
    def __init__(self, device: BLEDevice, chunk_size: int = 128, delay_ms: int = 10, dpi: int = 300):
        self.device = device
        self.chunk_size = chunk_size
        self.delay = delay_ms / 1000
        self.dpi = dpi
        self.client = BleakClient(device, timeout=15.0)
        self.battery: int | None = None
        self.paper: str | None = None
        self.roll: tuple[float, float] | None = None
        self.notices: list[str] = []  # worth telling the user, but we print anyway
        self._char = None
        self._buf = bytearray()
        self._replies: asyncio.Queue[nb.Packet] = asyncio.Queue()

    # ---- link ----------------------------------------------------------
    @property
    def is_connected(self) -> bool:
        try:
            return bool(self.client.is_connected)
        except Exception:
            return False

    async def open(self) -> "NiimbotConnection":
        try:
            await self.client.connect()
            self._char = self._find_characteristic()
            if self._char is None:
                raise PrinterUnreachable("cet appareil n'a pas le service d'impression NIIMBOT")
            await self.client.start_notify(self._char, self._on_notify)
            await self._request(nb.CONNECT, timeout=3.0)
            info = await self._ask(nb.PRINTER_INFO, b"\x08")
            model = int.from_bytes(info.data, "big") if info and len(info.data) == 2 else None
            if model not in (None, nb.MODEL_B21_PRO):
                log.warning("modèle NIIMBOT %s : seul le B21 Pro (785) est pris en charge", model)
        except PrinterUnreachable:
            await self.close()
            raise
        except Exception as exc:  # bleak raises a zoo of backend errors
            await self.close()
            raise PrinterUnreachable(f"connexion BLE impossible : {exc!r}") from exc
        return self

    def _find_characteristic(self):
        """The one that both notifies and takes writes without response."""
        services = sorted(self.client.services, key=lambda s: s.uuid.lower() != SERVICE_UUID)
        for service in services:
            for char in service.characteristics:
                if "notify" in char.properties and "write-without-response" in char.properties:
                    return char
        return None

    async def close(self) -> None:
        try:
            await self.client.disconnect()
        except Exception:
            pass

    # ---- packets -------------------------------------------------------
    def _on_notify(self, _char, data: bytearray) -> None:
        log.debug("← %s", bytes(data).hex(" "))
        self._buf += data
        for p in nb.parse(self._buf):
            self._replies.put_nowait(p)

    async def _write(self, raw: bytes) -> None:
        for off in range(0, len(raw), self.chunk_size):
            await self.client.write_gatt_char(self._char, raw[off:off + self.chunk_size], response=False)
            await asyncio.sleep(self.delay)

    def _flush(self) -> None:
        """Forget stale replies, but never swallow an error report."""
        while not self._replies.empty():
            self._check(self._replies.get_nowait())

    @staticmethod
    def _check(p: nb.Packet) -> None:
        if p.cmd == nb.PRINT_ERROR and p.data:
            raise printer_error(p.data[0])

    async def _request(self, cmd: int, data: bytes = b"\x01", timeout: float = 2.0) -> nb.Packet:
        """Send one packet and wait for its answer."""
        self._flush()
        self._buf.clear()  # a truncated old reply must not swallow the next one
        await self._write(nb.packet(cmd, data))
        return await asyncio.wait_for(self._reply_to(cmd), timeout)

    async def _reply_to(self, cmd: int) -> nb.Packet:
        while True:
            p = await self._replies.get()
            self._check(p)
            if p.cmd in (nb.REPLY[cmd], nb.NOT_SUPPORTED):
                return p

    async def _ask(self, cmd: int, data: bytes = b"\x01") -> nb.Packet | None:
        """Optional question: older firmware may not know it."""
        try:
            p = await self._request(cmd, data)
        except asyncio.TimeoutError:
            return None
        return None if p.cmd == nb.NOT_SUPPORTED else p

    async def _step(self, cmd: int, data: bytes = b"\x01", timeout: float = 5.0) -> None:
        """Print step. Real failures come as PRINT_ERROR; an odd ack is only logged."""
        p = await self._request(cmd, data, timeout)
        if p.cmd == nb.NOT_SUPPORTED or p.data[:1] == b"\x00":
            log.warning("commande %#04x : réponse inattendue %02x [%s]", cmd, p.cmd, p.data.hex(" "))

    # ---- job -----------------------------------------------------------
    async def preflight(self) -> None:
        """Battery, lid, paper and loaded roll. Raises if printing can't work."""
        self.notices.clear()
        reply = await self._ask(nb.HEARTBEAT, b"\x04")
        health = nb.parse_health(reply.data) if reply else None
        if health:
            self.battery = health.battery
            self.paper = "ok" if health.paper else "out"
            if not health.lid_closed:
                raise PrinterError("Capot ouvert")
            if not health.paper:
                raise PrinterError("Plus de papier dans la B21 Pro")
            if not health.tag_ok:
                self.notices.append("Puce du rouleau non lue : l'impression risque d'être très pâle ou refusée")
        info = await self._ask(nb.PAPER_INFO)
        self.roll = nb.parse_roll(info.data) if info else None

    async def send(self, job: nb.NiimbotJob, settle_seconds: float = 0.0) -> None:
        pages = job.pages[job.done:]
        if not pages:
            return
        if self.roll:
            odd = next((m for p in pages if (m := nb.size_mismatch(p, self.roll, self.dpi))), None)
            if odd:
                self.notices.append(odd)
        first = job.done
        try:
            for cmd, data in job.init_packets(len(pages)):
                await self._step(cmd, data)
            for p in pages:
                # The B21 Pro ignores the first packet after "print start": this one is a decoy.
                await self._write(nb.packet(nb.PRINT_STATUS))
                await self._step(nb.SET_PAGE_SIZE, nb.page_size(p))
                for raw in p.packets:
                    await self._write(raw)
                    if not self._replies.empty():
                        self._flush()  # raises on lid open, no paper, bad roll…
                await self._step(nb.PAGE_END, timeout=10.0)
            await self._wait_printed(job, first, len(pages))
        except asyncio.TimeoutError as exc:
            raise PrinterUnreachable("l'imprimante ne répond plus") from exc
        finally:
            await self._finish()

    async def _wait_printed(self, job: nb.NiimbotJob, first: int, total: int) -> None:
        loop = asyncio.get_running_loop()
        last_change, seen = loop.time(), None
        while True:
            reply = await self._request(nb.PRINT_STATUS, timeout=5.0)
            if len(reply.data) >= 4:
                printed, error = nb.parse_status(reply.data)
                job.done = max(job.done, first + min(printed, total))
                if error:
                    raise printer_error(error)
                if printed >= total:
                    return
                if reply.data != seen:
                    seen, last_change = reply.data, loop.time()
            if loop.time() - last_change > STALL_SECONDS:
                raise PrinterUnreachable("l'impression n'avance plus")
            await asyncio.sleep(POLL_SECONDS)

    async def _finish(self) -> None:
        """Close the job whatever happened, or the printer keeps waiting for it."""
        try:
            await self._request(nb.PRINT_END, timeout=3.0)
            # The packet right after "print end" is dropped too.
            await self._write(nb.packet(nb.HEARTBEAT, b"\x01"))
        except Exception as exc:
            log.debug("fin de job : %r", exc)
