#!/usr/bin/env python3
"""Read and print all 16 sectors (64 blocks) of a MIFARE Classic 1K card on tap."""

from __future__ import annotations

import argparse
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


def dump_card(reader: Si512, card, key: bytes, use_key_b: bool) -> None:
    print(f"\n[CARD] UID: {card.uid} ({card.uid_int}) | {card.card_type}\n")
    sectors_ok = 0
    blocks_ok = 0

    for sector in range(16):
        first = sector * 4
        if not reader.auth_key(first, key, card.uid_bytes, use_key_b=use_key_b):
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

    print(f"\nSummary: {sectors_ok}/16 sectors authenticated, {blocks_ok}/64 blocks read.\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Dump all 64 blocks of a MIFARE Classic 1K card on tap.")
    parser.add_argument("--key", type=_parse_key, default=DEFAULT_MIFARE_KEY, help="6-byte hex key (default: FFFFFFFFFFFF)")
    parser.add_argument("--key-b", action="store_true", help="Authenticate using Key B instead of Key A")
    parser.add_argument("--uid", type=str, default=None, help="Only read this UID (e.g. AB:36:2D:63)")
    parser.add_argument("--loop", action="store_true", help="Keep listening for additional cards after each dump")
    parser.add_argument("--bus", type=int, default=1)
    parser.add_argument("--address", type=lambda s: int(s, 0), default=0x28)
    args = parser.parse_args()

    target_uid = args.uid.upper() if args.uid else None

    with Si512.from_i2c(bus=args.bus, address=args.address) as reader:
        info = reader.self_test()
        print(f"Si512 ready | Version={info['version']} | CRC_OK={info['crc_ok']}")
        print("Tap your MIFARE Classic 1K card flat on the red antenna... (Ctrl+C to stop)")

        last_uid: str | None = None
        last_seen = 0.0
        try:
            while True:
                card = reader.read_card(wake_all=True)
                now = time.monotonic()
                if not card:
                    if last_uid and (now - last_seen) > 0.8:
                        last_uid = None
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
                if args.loop and card.uid == last_uid and (now - last_seen) < 2.0:
                    reader.halt()
                    time.sleep(0.15)
                    continue

                dump_card(reader, card, args.key, args.key_b)
                reader.stop_crypto()
                reader.halt()
                last_uid = card.uid
                last_seen = time.monotonic()

                if not args.loop:
                    break
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
