#!/usr/bin/env python3
"""Minimal continuous NFC/RFID card scanner for HW-147C (Si512) over I2C."""

import time

from si512 import Si512


def main() -> None:
    with Si512.from_i2c(bus=1, address=0x28) as reader:
        info = reader.self_test()
        print(f"Si512 ready | Version={info['version']} | CRC_OK={info['crc_ok']}")
        print("Tap an NFC card or keyfob against the red antenna (Ctrl+C to quit)...\n")

        last_uid = None
        last_seen = 0.0
        try:
            while True:
                card = reader.read_card()
                now = time.monotonic()
                if card:
                    if card.uid != last_uid or (now - last_seen) > 1.5:
                        print(f"UID: {card.uid} ({card.uid_int}) | {card.card_type}")
                    last_uid = card.uid
                    last_seen = now
                    reader.halt()
                elif last_uid and (now - last_seen) > 0.8:
                    last_uid = None
                time.sleep(0.08)
        except KeyboardInterrupt:
            print("\nDone.")


if __name__ == "__main__":
    main()
