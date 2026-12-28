#!/usr/bin/env python3
"""Back up all 16 sectors (64 blocks / 1024 bytes) of a MIFARE Classic 1K card."""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import time

from si512 import Si512
from si512.cards import is_mifare_classic_trailer
from si512.registers import DEFAULT_MIFARE_KEY


def _fmt_ascii(data: bytes) -> str:
    return "".join(chr(b) if 32 <= b < 127 else "." for b in data)


def _parse_key(hex_str: str) -> bytes:
    cleaned = hex_str.replace(":", "").replace(" ", "")
    raw = bytes.fromhex(cleaned)
    if len(raw) != 6:
        raise argparse.ArgumentTypeError("Key must be 6 bytes (12 hex digits)")
    return raw


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up a MIFARE Classic 1K card to JSON (and optional raw .bin).")
    parser.add_argument("--key", type=_parse_key, default=DEFAULT_MIFARE_KEY, help="6-byte hex key (default: FFFFFFFFFFFF)")
    parser.add_argument("--key-b", action="store_true", help="Authenticate using Key B instead of Key A")
    parser.add_argument("--out", type=Path, default=None, help="Output JSON path (default: backup_<UID>_<timestamp>.json)")
    parser.add_argument("--bin", action="store_true", help="Also write a raw 1024-byte .bin dump alongside the JSON")
    parser.add_argument("--uid", type=str, default=None, help="Only back up this UID (e.g. AB:36:2D:63)")
    parser.add_argument("--bus", type=int, default=1)
    parser.add_argument("--address", type=lambda s: int(s, 0), default=0x28)
    args = parser.parse_args()

    target_uid = args.uid.upper() if args.uid else None

    with Si512.from_i2c(bus=args.bus, address=args.address) as reader:
        info = reader.self_test()
        print(f"Si512 ready | Version={info['version']} | CRC_OK={info['crc_ok']}")
        print("Hold your MIFARE Classic 1K card flat on the red antenna...")

        while True:
            card = reader.read_card(wake_all=True)
            if not card:
                time.sleep(0.08)
                continue
            if card.sak_byte != 0x08:
                print(f"[SKIP] UID={card.uid} | SAK={card.sak} ({card.card_type})")
                reader.halt()
                time.sleep(0.5)
                continue
            if target_uid and card.uid != target_uid:
                print(f"[SKIP] UID={card.uid} (waiting for {target_uid})")
                reader.halt()
                time.sleep(0.5)
                continue

            print(f"\n[CARD] UID={card.uid} | {card.card_type}")
            blocks_out: list[dict[str, object]] = []
            raw_dump = bytearray()
            sectors_ok = 0
            blocks_ok = 0

            for sector in range(16):
                first_block = sector * 4
                authed = reader.auth_key(first_block, args.key, card.uid_bytes, use_key_b=args.key_b)
                if not authed:
                    # Failed auth drops the card's session; re-select before continuing.
                    print(f"  Sector {sector:2d}: AUTH FAILED")
                    for b in range(first_block, first_block + 4):
                        blocks_out.append(
                            {"block": b, "sector": sector, "trailer": is_mifare_classic_trailer(b), "hex": None, "ascii": None}
                        )
                        raw_dump.extend(b"\x00" * 16)
                    reader.stop_crypto()
                    reselect = reader.read_card(wake_all=True)
                    if reselect is None or reselect.uid != card.uid:
                        print("  Card lost during backup — hold it steady and re-run.")
                        break
                    continue

                sectors_ok += 1
                print(f"  Sector {sector:2d}: OK")
                for b in range(first_block, first_block + 4):
                    data = reader.read_block(b)
                    if data is None:
                        print(f"    Block {b:2d}: <read failed>")
                        blocks_out.append(
                            {"block": b, "sector": sector, "trailer": is_mifare_classic_trailer(b), "hex": None, "ascii": None}
                        )
                        raw_dump.extend(b"\x00" * 16)
                    else:
                        blocks_ok += 1
                        blocks_out.append(
                            {
                                "block": b,
                                "sector": sector,
                                "trailer": is_mifare_classic_trailer(b),
                                "hex": data.hex(" ").upper(),
                                "ascii": _fmt_ascii(data),
                            }
                        )
                        raw_dump.extend(data)

            reader.stop_crypto()
            reader.halt()

            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            uid_slug = card.uid.replace(":", "")
            out_path = args.out or Path(f"backup_{uid_slug}_{ts}.json")

            payload = {
                "uid": card.uid,
                "uid_int": card.uid_int,
                "atqa": card.atqa,
                "sak": card.sak,
                "card_type": card.card_type,
                "timestamp": ts,
                "key_type": "B" if args.key_b else "A",
                "key_hex": args.key.hex().upper(),
                "sectors_ok": sectors_ok,
                "blocks_ok": blocks_ok,
                "blocks": blocks_out,
            }
            out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            print(f"\nSaved JSON backup: {out_path} ({sectors_ok}/16 sectors, {blocks_ok}/64 blocks)")

            if args.bin:
                bin_path = out_path.with_suffix(".bin")
                bin_path.write_bytes(bytes(raw_dump))
                print(f"Saved raw binary : {bin_path} ({len(raw_dump)} bytes)")

            print("Note: MIFARE Classic Key A bytes inside sector trailers always read back as 00 00 00 00 00 00.")
            break


if __name__ == "__main__":
    main()
