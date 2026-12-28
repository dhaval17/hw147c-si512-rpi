#!/usr/bin/env python3
"""Authenticate and read a MIFARE Classic 1K sector using the factory default Key A."""

import time

from si512 import Si512
from si512.registers import DEFAULT_MIFARE_KEY


def fmt_ascii(data: bytes) -> str:
    return "".join(chr(b) if 32 <= b < 127 else "." for b in data)


def main(sector: int = 1) -> None:
    first_block = sector * 4
    with Si512.from_i2c(bus=1, address=0x28) as reader:
        print(f"Hold a MIFARE Classic 1K card on the antenna to read sector {sector}...")
        while True:
            card = reader.read_card()
            if card:
                print(f"\nCard: {card.uid} | {card.card_type}")
                if reader.auth_key(first_block, DEFAULT_MIFARE_KEY, card.uid_bytes):
                    for block in range(first_block, first_block + 4):
                        raw = reader.read_block(block)
                        if raw is None:
                            print(f"  Block {block:2d}: <read failed>")
                        else:
                            hex_str = " ".join(f"{b:02X}" for b in raw)
                            print(f"  Block {block:2d}: {hex_str}  |{fmt_ascii(raw)}|")
                    reader.stop_crypto()
                else:
                    print("  Authentication failed (card may use a custom key).")
                reader.halt()
                break
            time.sleep(0.08)


if __name__ == "__main__":
    main()
