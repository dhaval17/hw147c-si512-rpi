"""Interactive terminal menu application for the HW-147C (Si512) NFC/RFID reader."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import time

from .cards import CardInfo, is_mifare_classic_trailer
from .driver import Si512
from .emv import EMVReader, SENSITIVE_EMV_TAGS
from .isodep import IsoDep, IsoDepError
from .registers import (
    DEFAULT_I2C_ADDRESS,
    DEFAULT_MIFARE_KEY,
    RX_GAIN_33DB,
    RX_GAIN_38DB,
    RX_GAIN_43DB,
    RX_GAIN_48DB,
)
from .tlv import find_all_tags, find_tag, format_tlv, parse_tlv

SELECT_PPSE_APDU = bytes.fromhex("00A404000E325041592E5359532E444446303100")

_GAIN_MAP: dict[int, int] = {
    33: RX_GAIN_33DB,
    38: RX_GAIN_38DB,
    43: RX_GAIN_43DB,
    48: RX_GAIN_48DB,
}

_CURRENCIES: dict[str, tuple[int, int]] = {
    "USD": (0x0840, 0x0840),
    "INR": (0x0356, 0x0356),
    "EUR": (0x0978, 0x0276),
    "GBP": (0x0826, 0x0826),
}

_CID_TYPES: dict[int, str] = {
    0x00: "AAC (Transaction Declined)",
    0x40: "TC (Offline Approved)",
    0x80: "ARQC (Online Authorization Requested)",
    0xC0: "RFU",
}


@dataclass
class MenuConfig:
    mode: str = "i2c"
    bus: int = 1
    address: int = DEFAULT_I2C_ADDRESS
    device: int = 0
    speed: int = 1_000_000
    gain_db: int = 43
    mifare_key: bytes = DEFAULT_MIFARE_KEY
    use_key_b: bool = False
    uid_filter: str | None = None

    @property
    def rx_gain(self) -> int:
        return _GAIN_MAP.get(self.gain_db, RX_GAIN_43DB)

    def connection_summary(self) -> str:
        if self.mode == "spi":
            bus_desc = f"SPI /dev/spidev{self.bus}.{self.device} @ {self.speed} Hz"
        else:
            bus_desc = f"I2C /dev/i2c-{self.bus} @ 0x{self.address:02X}"
        key_kind = "B" if self.use_key_b else "A"
        uid_desc = self.uid_filter or "any"
        return f"{bus_desc} | Gain: {self.gain_db} dB | Key {key_kind}: {self.mifare_key.hex().upper()} | UID filter: {uid_desc}"

    def open_reader(self) -> Si512:
        if self.mode == "spi":
            return Si512.from_spi(
                bus=self.bus,
                device=self.device,
                max_speed_hz=self.speed,
                rx_gain=self.rx_gain,
            )
        return Si512.from_i2c(bus=self.bus, address=self.address, rx_gain=self.rx_gain)


def _fmt_ascii(data: bytes) -> str:
    return "".join(chr(b) if 32 <= b < 127 else "." for b in data)


def parse_mifare_key(hex_str: str) -> bytes:
    cleaned = hex_str.replace(":", "").replace(" ", "")
    raw = bytes.fromhex(cleaned)
    if len(raw) != 6:
        raise ValueError("MIFARE key must be exactly 6 bytes (12 hex digits)")
    return raw


def _prompt(label: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default is not None else ""
    raw = input(f"{label}{suffix}: ").strip()
    return raw if raw else (default or "")


def _prompt_yes_no(label: str, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    raw = input(f"{label} ({hint}): ").strip().lower()
    if not raw:
        return default
    return raw in ("y", "yes", "1", "true")


def _wait_for_card(
    reader: Si512,
    *,
    expected_sak: int | None = None,
    uid_filter: str | None = None,
    prompt_msg: str = "Tap a card flat on the red antenna... (Ctrl+C to cancel)",
) -> CardInfo:
    print(f"\n{prompt_msg}", flush=True)
    while True:
        card = reader.read_card(wake_all=True)
        if card is None:
            time.sleep(0.08)
            continue
        if expected_sak is not None and card.sak_byte != expected_sak:
            print(f"  [SKIP] UID={card.uid} | SAK={card.sak} ({card.card_type})")
            reader.halt()
            time.sleep(0.5)
            continue
        if uid_filter and card.uid != uid_filter:
            print(f"  [SKIP] UID={card.uid} (waiting for {uid_filter})")
            reader.halt()
            time.sleep(0.5)
            continue
        return card


def _pause() -> None:
    try:
        input("\nPress Enter to return to menu...")
    except (EOFError, KeyboardInterrupt):
        pass


# ----------------------------------------------------------------------
# Menu actions
# ----------------------------------------------------------------------
def action_self_test(cfg: MenuConfig) -> None:
    with cfg.open_reader() as reader:
        info = reader.self_test()
        print("\n=== Hardware Self-Test ===")
        for k, v in info.items():
            print(f"  {k:16s}: {v}")
        ok = bool(info["initiator_mode"] and info["antenna_on"] and info["crc_ok"])
        print(f"\nResult: {'PASSED' if ok else 'FAILED'}")


def action_scan_live(cfg: MenuConfig) -> None:
    with cfg.open_reader() as reader:
        info = reader.self_test()
        print(f"\nSi512 ready | {info['transport']} | Version={info['version']} | CRC_OK={info['crc_ok']}")
        print("Hold NFC cards/tags against the red antenna... (Ctrl+C to return to menu)\n", flush=True)
        last_uid: str | None = None
        last_seen = 0.0
        while True:
            card = reader.read_card(wake_all=True)
            now = time.monotonic()
            if card is not None:
                if card.uid != last_uid or (now - last_seen) > 1.5:
                    print(f"[CARD] UID: {card.uid}  (int: {card.uid_int})")
                    print(f"       Type: {card.card_type}  |  ATQA: {card.atqa}  |  SAK: {card.sak}\n", flush=True)
                last_uid = card.uid
                last_seen = now
                reader.halt()
            elif last_uid is not None and (now - last_seen) > 0.8:
                last_uid = None
            time.sleep(0.08)


def action_read_mifare_sector(cfg: MenuConfig) -> None:
    raw = _prompt("Sector number (0-15)", "1")
    sector = int(raw)
    if not (0 <= sector <= 15):
        print("Sector must be between 0 and 15.")
        return
    first = sector * 4
    with cfg.open_reader() as reader:
        card = _wait_for_card(
            reader,
            expected_sak=0x08,
            uid_filter=cfg.uid_filter,
            prompt_msg=f"Tap a MIFARE Classic 1K card to read sector {sector}... (Ctrl+C to cancel)",
        )
        print(f"\n[CARD] UID={card.uid} | {card.card_type}")
        try:
            if not reader.auth_key(first, cfg.mifare_key, card.uid_bytes, use_key_b=cfg.use_key_b):
                print("Authentication FAILED — check key or hold card steady.")
                return
            print(f"--- Sector {sector} ---")
            for b in range(first, first + 4):
                data = reader.read_block(b)
                if data is None:
                    print(f"  Block {b:2d}: <read failed>")
                else:
                    tag = " [TRAILER]" if is_mifare_classic_trailer(b) else (" [UID]" if b == 0 else "")
                    print(f"  Block {b:2d}: {data.hex(' ').upper()}  |{_fmt_ascii(data)}|{tag}")
        finally:
            reader.stop_crypto()
            reader.halt()


def action_dump_mifare_all(cfg: MenuConfig) -> None:
    with cfg.open_reader() as reader:
        card = _wait_for_card(
            reader,
            expected_sak=0x08,
            uid_filter=cfg.uid_filter,
            prompt_msg="Tap a MIFARE Classic 1K card to dump all 64 blocks... (Ctrl+C to cancel)",
        )
        print(f"\n[CARD] UID={card.uid} ({card.uid_int}) | {card.card_type}\n")
        sectors_ok = 0
        blocks_ok = 0
        try:
            for sector in range(16):
                first = sector * 4
                if not reader.auth_key(first, cfg.mifare_key, card.uid_bytes, use_key_b=cfg.use_key_b):
                    print(f"Sector {sector:2d}: AUTH FAILED")
                    reader.stop_crypto()
                    reselect = reader.read_card(wake_all=True)
                    if reselect is None or reselect.uid != card.uid:
                        print("  Card removed during dump.")
                        break
                    continue
                sectors_ok += 1
                print(f"--- Sector {sector:2d} ---")
                for b in range(first, first + 4):
                    data = reader.read_block(b)
                    if data is None:
                        print(f"  Block {b:2d}: <read failed>")
                    else:
                        blocks_ok += 1
                        tag = " [TRAILER]" if is_mifare_classic_trailer(b) else (" [UID]" if b == 0 else "")
                        print(f"  Block {b:2d}: {data.hex(' ').upper()}  |{_fmt_ascii(data)}|{tag}")
            print(f"\nSummary: {sectors_ok}/16 sectors authenticated, {blocks_ok}/64 blocks read.")
        finally:
            reader.stop_crypto()
            reader.halt()


def action_backup_mifare(cfg: MenuConfig) -> None:
    save_bin = _prompt_yes_no("Also save raw 1024-byte .bin dump?", default=True)
    with cfg.open_reader() as reader:
        card = _wait_for_card(
            reader,
            expected_sak=0x08,
            uid_filter=cfg.uid_filter,
            prompt_msg="Tap a MIFARE Classic 1K card to back up... (Ctrl+C to cancel)",
        )
        print(f"\n[CARD] UID={card.uid} | {card.card_type}")
        blocks_out: list[dict[str, object]] = []
        raw_dump = bytearray()
        sectors_ok = 0
        blocks_ok = 0
        try:
            for sector in range(16):
                first = sector * 4
                if not reader.auth_key(first, cfg.mifare_key, card.uid_bytes, use_key_b=cfg.use_key_b):
                    print(f"  Sector {sector:2d}: AUTH FAILED")
                    for b in range(first, first + 4):
                        blocks_out.append({"block": b, "sector": sector, "trailer": is_mifare_classic_trailer(b), "hex": None, "ascii": None})
                        raw_dump.extend(b"\x00" * 16)
                    reader.stop_crypto()
                    reselect = reader.read_card(wake_all=True)
                    if reselect is None or reselect.uid != card.uid:
                        print("  Card removed during backup.")
                        break
                    continue
                sectors_ok += 1
                print(f"  Sector {sector:2d}: OK")
                for b in range(first, first + 4):
                    data = reader.read_block(b)
                    if data is None:
                        blocks_out.append({"block": b, "sector": sector, "trailer": is_mifare_classic_trailer(b), "hex": None, "ascii": None})
                        raw_dump.extend(b"\x00" * 16)
                    else:
                        blocks_ok += 1
                        blocks_out.append({
                            "block": b,
                            "sector": sector,
                            "trailer": is_mifare_classic_trailer(b),
                            "hex": data.hex(" ").upper(),
                            "ascii": _fmt_ascii(data),
                        })
                        raw_dump.extend(data)
        finally:
            reader.stop_crypto()
            reader.halt()

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = Path(f"backup_{card.uid.replace(':', '')}_{ts}.json")
        payload = {
            "uid": card.uid,
            "uid_int": card.uid_int,
            "atqa": card.atqa,
            "sak": card.sak,
            "card_type": card.card_type,
            "timestamp": ts,
            "key_type": "B" if cfg.use_key_b else "A",
            "key_hex": cfg.mifare_key.hex().upper(),
            "sectors_ok": sectors_ok,
            "blocks_ok": blocks_ok,
            "blocks": blocks_out,
        }
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved JSON backup: {out_path} ({sectors_ok}/16 sectors, {blocks_ok}/64 blocks)")
        if save_bin:
            bin_path = out_path.with_suffix(".bin")
            bin_path.write_bytes(bytes(raw_dump))
            print(f"Saved raw binary : {bin_path} ({len(raw_dump)} bytes)")
        print("Note: Key A bytes in sector trailers always read back as 00 00 00 00 00 00.")


def _write_mifare_payload(cfg: MenuConfig, block: int, payload: bytes) -> None:
    if block <= 0 or block >= 64:
        print(f"Refusing block {block}: must be in 1..63.")
        return
    if is_mifare_classic_trailer(block):
        print(f"Refusing sector trailer block {block} (to avoid locking the sector).")
        return

    print(f"\nTarget block : {block} (sector {block // 4})")
    print(f"New data     : {payload.hex(' ').upper()}  |{_fmt_ascii(payload)}|")
    if not _prompt_yes_no("Proceed to wait for card and write?", default=True):
        print("Cancelled.")
        return

    with cfg.open_reader() as reader:
        card = _wait_for_card(
            reader,
            expected_sak=0x08,
            uid_filter=cfg.uid_filter,
            prompt_msg=f"Tap your MIFARE Classic 1K card to write block {block}... (Ctrl+C to cancel)",
        )
        print(f"\n[CARD] UID={card.uid} | {card.card_type}")
        try:
            if not reader.auth_key(block, cfg.mifare_key, card.uid_bytes, use_key_b=cfg.use_key_b):
                print("Authentication FAILED.")
                return
            before = reader.read_block(block)
            if before is not None:
                print(f"  BEFORE: {before.hex(' ').upper()}  |{_fmt_ascii(before)}|")
            ok = reader.write_block(block, payload)
            print(f"  WRITE : {'OK' if ok else 'FAILED'}")
            after = reader.read_block(block)
            if after is not None:
                print(f"  AFTER : {after.hex(' ').upper()}  |{_fmt_ascii(after)}|")
                print(f"  VERIFY: {'MATCH!' if after == payload else 'MISMATCH!'}")
            else:
                print("  AFTER : <read-back failed>")
        finally:
            reader.stop_crypto()
            reader.halt()


def action_write_mifare(cfg: MenuConfig) -> None:
    block = int(_prompt("Data block number (e.g. 4, never 0 or trailer)", "4"))
    fmt = _prompt("Input type: (t)ext or (h)ex", "t").lower()
    if fmt.startswith("h"):
        raw = _prompt("Exact 16 bytes in hex (32 hex chars)")
        cleaned = raw.replace(" ", "").replace(":", "")
        payload = bytes.fromhex(cleaned)
        if len(payload) != 16:
            print(f"Need exactly 16 bytes, got {len(payload)}.")
            return
    else:
        text = _prompt("Text to write (max 16 UTF-8 bytes)", "HELLO SI512!")
        encoded = text.encode("utf-8")
        if len(encoded) > 16:
            print(f"Text is {len(encoded)} bytes; max is 16 bytes.")
            return
        payload = encoded.ljust(16, b"\x00")
    _write_mifare_payload(cfg, block, payload)


def find_backup_files(directory: Path = Path(".")) -> list[Path]:
    return sorted(directory.glob("backup_*.json"), reverse=True)


def action_restore_mifare(cfg: MenuConfig) -> None:
    files = find_backup_files()
    if files:
        print("\nFound backup files:")
        for idx, path in enumerate(files, start=1):
            print(f"  {idx}) {path.name}")
        choice = _prompt("Select file number or enter path", "1")
        if choice.isdigit() and 1 <= int(choice) <= len(files):
            backup_path = files[int(choice) - 1]
        else:
            backup_path = Path(choice)
    else:
        backup_path = Path(_prompt("Path to backup JSON file"))

    if not backup_path.exists():
        print(f"File not found: {backup_path}")
        return

    backup = json.loads(backup_path.read_text(encoding="utf-8"))
    block = int(_prompt("Block number to restore", "4"))
    for entry in backup.get("blocks", []):
        if entry.get("block") == block and entry.get("hex"):
            payload = bytes.fromhex(entry["hex"])
            if len(payload) == 16:
                _write_mifare_payload(cfg, block, payload)
                return
    print(f"Block {block} not found (or unreadable) in {backup_path}")


def action_read_ntag(cfg: MenuConfig) -> None:
    with cfg.open_reader() as reader:
        card = _wait_for_card(
            reader,
            expected_sak=0x00,
            uid_filter=cfg.uid_filter,
            prompt_msg="Tap an NTAG21x / MIFARE Ultralight tag... (Ctrl+C to cancel)",
        )
        print(f"\n[TAG] UID={card.uid} | {card.card_type}")
        try:
            for start_page in (4, 8, 12):
                chunk = reader.read_page(start_page)
                if chunk is None:
                    print(f"  Pages {start_page:2d}-{start_page + 3:2d}: <read failed>")
                    break
                for offset in range(4):
                    page = chunk[offset * 4 : (offset + 1) * 4]
                    print(f"  Page {start_page + offset:2d}: {page.hex(' ').upper()}  |{_fmt_ascii(page)}|")
        finally:
            reader.halt()


def _run_isodep_action(cfg: MenuConfig, callback, prompt_msg: str) -> None:
    with cfg.open_reader() as reader:
        print(f"\n{prompt_msg}", flush=True)
        while True:
            card = reader.read_card(wake_all=True)
            if card is None:
                time.sleep(0.08)
                continue
            if card.sak_byte != 0x20:
                print(f"  [SKIP] UID={card.uid} | SAK={card.sak} ({card.card_type})")
                reader.halt()
                time.sleep(0.5)
                continue
            if cfg.uid_filter and card.uid != cfg.uid_filter:
                print(f"  [SKIP] UID={card.uid} (waiting for {cfg.uid_filter})")
                reader.halt()
                time.sleep(0.5)
                continue
            iso = IsoDep(reader)
            try:
                ats = iso.activate()
                callback(card, iso, ats)
                break
            except IsoDepError as exc:
                print(f"  [RETRY] {exc} — hold card flat and steady...")
                reader.halt()
                time.sleep(0.25)
            finally:
                iso.deselect()


def action_probe_isodep(cfg: MenuConfig) -> None:
    def _cb(card, iso, ats):
        print(f"\n[CARD] UID={card.uid} | SAK={card.sak} | {card.card_type}")
        print(f"  [ATS] raw={ats.raw.hex(' ').upper()}")
        print(f"        FSCI={ats.fsci} (FSC={ats.fsc}B) | FWI={ats.fwi} (FWT={ats.fwt_ms:.1f}ms) | SFGI={ats.sfgi}")
        data, sw1, sw2 = iso.transceive_apdu(SELECT_PPSE_APDU)
        print(f"  [PPSE] SW={sw1:02X}{sw2:02X} | len={len(data)} bytes")
        if data:
            print(f"         hex={data.hex(' ').upper()}")

    _run_isodep_action(cfg, _cb, "Tap an ISO 14443-4 card (bank card / DESFire / phone)... (Ctrl+C to cancel)")


def action_parse_ppse(cfg: MenuConfig) -> None:
    def _cb(card, iso, ats):
        print(f"\n[CARD] UID={card.uid} | ATS={ats.raw.hex(' ').upper()}")
        data, sw1, sw2 = iso.transceive_apdu(SELECT_PPSE_APDU)
        print(f"  [PPSE] SW={sw1:02X}{sw2:02X} | len={len(data)} bytes\n")
        if (sw1, sw2) != (0x90, 0x00) or not data:
            print("  No PPSE directory returned.")
            return
        nodes = parse_tlv(data)
        print(format_tlv(nodes))
        print("\nDetected Payment Apps:")
        for app in find_all_tags(nodes, 0x61):
            aid = find_tag([app], 0x4F)
            lbl = find_tag([app], 0x50)
            prio = find_tag([app], 0x87)
            aid_s = aid.value.hex().upper() if aid else "?"
            lbl_s = lbl.value.decode("ascii", "replace") if lbl else "(no label)"
            prio_s = f"priority={prio.value[0]}" if prio and prio.value else ""
            print(f"  - {aid_s} | {lbl_s} {prio_s}".rstrip())

    _run_isodep_action(cfg, _cb, "Tap a contactless EMV card to parse PPSE... (Ctrl+C to cancel)")


def action_read_emv(cfg: MenuConfig) -> None:
    show_tlv = _prompt_yes_no("Include decoded BER-TLV dump?", default=False)
    masked = _prompt_yes_no("Mask PAN / redact Track 2 tags?", default=False)

    def _cb(card, iso, ats):
        print(f"\n[CARD] UID={card.uid} | ATS={ats.raw.hex(' ').upper()}")
        emv = EMVReader(iso).read_card()
        pan_out = emv.masked_pan if masked else emv.pan
        print(f"  Selected AID : {emv.selected_aid or 'n/a'}")
        print(f"  Label        : {emv.preferred_name or emv.app_label or 'n/a'}")
        print(f"  PAN          : {pan_out or 'n/a'}")
        print(f"  Expiry       : {emv.expiry_formatted or 'n/a'}")
        if emv.effective_formatted:
            print(f"  Effective    : {emv.effective_formatted}")
        if emv.cardholder_name:
            print(f"  Name         : {emv.cardholder_name}")
        if emv.issuer_country_code:
            print(f"  Country Code : {emv.issuer_country_code}")
        if emv.pan_sequence:
            print(f"  PAN Seq      : {emv.pan_sequence}")
        if emv.aip:
            print(f"  AIP          : {emv.aip.hex(' ').upper()}")
        if emv.afl:
            print("  AFL          : " + ", ".join(f"SFI {e.sfi} rec {e.first_record}-{e.last_record}" for e in emv.afl))
        if show_tlv and emv.tlv_nodes:
            redact = set(SENSITIVE_EMV_TAGS) if masked else None
            print("\nTLV Dump:")
            print(format_tlv(emv.tlv_nodes, redact_tags=redact))

    _run_isodep_action(cfg, _cb, "Tap a contactless EMV credit/debit card... (Ctrl+C to cancel)")


def action_simulate_pos(cfg: MenuConfig) -> None:
    amt_str = _prompt("Simulated amount", "1.00")
    try:
        amount = Decimal(amt_str)
    except InvalidOperation:
        print(f"Invalid amount: {amt_str}")
        return
    currency = _prompt(f"Currency ({'/'.join(_CURRENCIES)})", "USD").upper()
    if currency not in _CURRENCIES:
        print(f"Unsupported currency: {currency}")
        return
    masked = _prompt_yes_no("Mask PAN / redact Track 2 tags?", default=False)
    amount_cents = int((amount * 100).to_integral_exact())
    currency_code, country_code = _CURRENCIES[currency]

    print(f"\nSIMULATED OFFLINE POS — {amount:.2f} {currency} (NO REAL PAYMENT / NO CHARGE)")

    def _cb(card, iso, ats):
        emv = EMVReader(iso, amount_cents=amount_cents, country_code=country_code, currency_code=currency_code).read_card()
        pan_out = emv.masked_pan if masked else emv.pan
        print("\n[SIMULATED TERMINAL RECEIPT — OFFLINE ONLY]")
        print(f"  Card UID    : {card.uid}")
        print(f"  Application : {emv.preferred_name or emv.app_label or 'n/a'} ({emv.selected_aid or 'n/a'})")
        print(f"  PAN         : {pan_out or 'n/a'}")
        print(f"  Expiry      : {emv.expiry_formatted or 'n/a'}")
        print(f"  Amount      : {amount:.2f} {currency}")
        nodes = emv.tlv_nodes or []
        cid_node = find_tag(nodes, 0x9F27)
        ac_node = find_tag(nodes, 0x9F26)
        atc_node = find_tag(nodes, 0x9F36)
        iad_node = find_tag(nodes, 0x9F10)
        ctq_node = find_tag(nodes, 0x9F6C)
        print("\n[CARD CRYPTOGRAM RESPONSE]")
        if cid_node and cid_node.value:
            cv = cid_node.value[0]
            print(f"  CID (9F27)  : 0x{cv:02X} — {_CID_TYPES.get(cv & 0xC0, 'Unknown')}")
        if ac_node:
            print(f"  AC  (9F26)  : {ac_node.value.hex(' ').upper()}")
        if atc_node:
            print(f"  ATC (9F36)  : {atc_node.value.hex(' ').upper()} (tx #{int.from_bytes(atc_node.value, 'big')})")
        if iad_node:
            print(f"  IAD (9F10)  : {iad_node.value.hex(' ').upper()}")
        if ctq_node:
            print(f"  CTQ (9F6C)  : {ctq_node.value.hex(' ').upper()}")
        print("\n  Status: STOPPED OFFLINE (no bank/acquirer contacted).")

    _run_isodep_action(cfg, _cb, f"Tap your card for simulated {amount:.2f} {currency} test... (Ctrl+C to cancel)")


def action_settings(cfg: MenuConfig) -> None:
    print("\n=== Reader Settings ===")
    mode = _prompt("Mode (i2c/spi)", cfg.mode).lower()
    if mode in ("i2c", "spi"):
        cfg.mode = mode
    if cfg.mode == "i2c":
        cfg.bus = int(_prompt("I2C bus", str(cfg.bus)))
        cfg.address = int(_prompt("I2C address", f"0x{cfg.address:02X}"), 0)
    else:
        cfg.bus = int(_prompt("SPI bus", str(cfg.bus)))
        cfg.device = int(_prompt("SPI device (CE)", str(cfg.device)))
        cfg.speed = int(_prompt("SPI speed Hz", str(cfg.speed)))
    gain = int(_prompt("RX gain dB (33/38/43/48)", str(cfg.gain_db)))
    if gain in _GAIN_MAP:
        cfg.gain_db = gain
    key_str = _prompt("MIFARE key (12 hex digits)", cfg.mifare_key.hex().upper())
    cfg.mifare_key = parse_mifare_key(key_str)
    cfg.use_key_b = _prompt_yes_no("Use Key B instead of Key A?", default=cfg.use_key_b)
    uid_raw = _prompt("UID filter (blank = any)", cfg.uid_filter or "")
    cfg.uid_filter = uid_raw.upper() if uid_raw else None
    print("\nUpdated:", cfg.connection_summary())


_ACTIONS = {
    "1": action_self_test,
    "2": action_scan_live,
    "3": action_read_mifare_sector,
    "4": action_dump_mifare_all,
    "5": action_backup_mifare,
    "6": action_write_mifare,
    "7": action_restore_mifare,
    "8": action_read_ntag,
    "9": action_probe_isodep,
    "10": action_parse_ppse,
    "11": action_read_emv,
    "12": action_simulate_pos,
    "s": action_settings,
}


def print_menu(cfg: MenuConfig) -> None:
    print("\n" + "=" * 68)
    print("  HW-147C (Si512) NFC / RFID Toolbox")
    print(f"  {cfg.connection_summary()}")
    print("=" * 68)
    print("  [ Diagnostics & Scanning ]")
    print("    1) Hardware self-test")
    print("    2) Scan NFC cards continuously (UID / type / ATQA / SAK)")
    print()
    print("  [ MIFARE Classic 1K (SAK 0x08) ]")
    print("    3) Read a sector (4 blocks)")
    print("    4) Dump all 16 sectors / 64 blocks")
    print("    5) Back up card to JSON (and optional .bin)")
    print("    6) Write text or hex to a data block (with verify)")
    print("    7) Restore a data block from a backup JSON file")
    print()
    print("  [ NTAG21x / MIFARE Ultralight (SAK 0x00) ]")
    print("    8) Read user memory pages (4-15)")
    print()
    print("  [ ISO 14443-4 & Contactless EMV (SAK 0x20) ]")
    print("    9) Probe ISO-DEP (RATS / ATS + raw SELECT PPSE)")
    print("   10) Parse PPSE directory (list payment AIDs & labels)")
    print("   11) Read EMV card details (optional TLV / masked)")
    print("   12) Simulated offline POS test (amount + currency, NO charge)")
    print()
    print("    s) Settings      0) Exit")
    print("-" * 68)


def run_menu(cfg: MenuConfig) -> int:
    while True:
        print_menu(cfg)
        try:
            choice = input("Select option: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            return 0

        if choice in ("0", "q", "quit", "exit"):
            print("Bye!")
            return 0

        action = _ACTIONS.get(choice)
        if action is None:
            print(f"Unknown option: {choice!r}")
            continue

        try:
            action(cfg)
        except KeyboardInterrupt:
            print("\n[Cancelled]")
        except Exception as exc:
            print(f"\n[ERROR] {exc}")
        _pause()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Interactive menu for the HW-147C (Si512) NFC/RFID reader.")
    parser.add_argument("--mode", choices=("i2c", "spi"), default="i2c")
    parser.add_argument("--bus", type=int, default=None)
    parser.add_argument("--address", type=lambda s: int(s, 0), default=DEFAULT_I2C_ADDRESS)
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--speed", type=int, default=1_000_000)
    parser.add_argument("--gain", type=int, choices=sorted(_GAIN_MAP), default=43)
    args = parser.parse_args(argv)

    bus = (0 if args.mode == "spi" else 1) if args.bus is None else args.bus
    cfg = MenuConfig(
        mode=args.mode,
        bus=bus,
        address=args.address,
        device=args.device,
        speed=args.speed,
        gain_db=args.gain,
    )
    return run_menu(cfg)


if __name__ == "__main__":
    raise SystemExit(main())
