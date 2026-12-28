#!/usr/bin/env python3
"""Safely write a 16-byte data block on a MIFARE Classic 1K card and verify by read-back."""

from __future__ import annotations

import argparse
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


def _build_payload(args: argparse.Namespace) -> bytes:
    if args.restore is not None:
        backup = json.loads(args.restore.read_text(encoding="utf-8"))
        for entry in backup.get("blocks", []):
            if entry.get("block") == args.block and entry.get("hex"):
                data = bytes.fromhex(entry["hex"])
                if len(data) != 16:
                    raise SystemExit(f"Backup block {args.block} is not 16 bytes")
                return data
        raise SystemExit(f"Block {args.block} not found (or unreadable) in {args.restore}")

    if args.hex is not None:
        cleaned = args.hex.replace(" ", "").replace(":", "")
        data = bytes.fromhex(cleaned)
        if len(data) != 16:
            raise SystemExit(f"--hex must be exactly 16 bytes (32 hex digits), got {len(data)}")
        return data

    encoded = args.text.encode("utf-8")
    if len(encoded) > 16:
        raise SystemExit(f"--text is {len(encoded)} bytes; max is 16 bytes per MIFARE Classic block")
    return encoded.ljust(16, b"\x00")


def main() -> None:
    parser = argparse.ArgumentParser(description="Write 16 bytes to a MIFARE Classic 1K data block and verify.")
    parser.add_argument("--block", type=int, default=4, help="Data block number (default: 4, sector 1)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--text", type=str, help="UTF-8 text (up to 16 bytes, null-padded)")
    mode.add_argument("--hex", type=str, help="Exact 16 bytes as hex")
    mode.add_argument("--restore", type=Path, help="Restore --block from a backup JSON file")
    parser.add_argument("--key", type=_parse_key, default=DEFAULT_MIFARE_KEY, help="6-byte hex key (default: FFFFFFFFFFFF)")
    parser.add_argument("--key-b", action="store_true", help="Authenticate using Key B instead of Key A")
    parser.add_argument("--uid", type=str, default=None, help="Safety filter: only write to this UID (e.g. AB:36:2D:63)")
    parser.add_argument("--bus", type=int, default=1)
    parser.add_argument("--address", type=lambda s: int(s, 0), default=0x28)
    args = parser.parse_args()

    if args.block <= 0 or args.block >= 64:
        raise SystemExit(f"Block {args.block} is out of safe data range (1..63)")
    if is_mifare_classic_trailer(args.block):
        raise SystemExit(f"Refusing to write sector trailer block {args.block}")

    payload = _build_payload(args)
    target_uid = args.uid.upper() if args.uid else None

    print(f"Target block : {args.block} (sector {args.block // 4})")
    print(f"Target UID   : {target_uid or 'any MIFARE Classic 1K'}")
    print(f"New data     : {payload.hex(' ').upper()}  |{_fmt_ascii(payload)}|")

    with Si512.from_i2c(bus=args.bus, address=args.address) as reader:
        print("\nHold your MIFARE Classic 1K card flat on the red antenna...")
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
            if not reader.auth_key(args.block, args.key, card.uid_bytes, use_key_b=args.key_b):
                print("Authentication FAILED — check key or hold card steady.")
                reader.stop_crypto()
                reader.halt()
                break

            before = reader.read_block(args.block)
            if before is not None:
                print(f"  BEFORE: {before.hex(' ').upper()}  |{_fmt_ascii(before)}|")

            ok = reader.write_block(args.block, payload)
            print(f"  WRITE : {'OK' if ok else 'FAILED'}")

            after = reader.read_block(args.block)
            if after is not None:
                print(f"  AFTER : {after.hex(' ').upper()}  |{_fmt_ascii(after)}|")
                print(f"  VERIFY: {'MATCH!' if after == payload else 'MISMATCH!'}")
            else:
                print("  AFTER : <read-back failed>")

            reader.stop_crypto()
            reader.halt()
            break


if __name__ == "__main__":
    main()
