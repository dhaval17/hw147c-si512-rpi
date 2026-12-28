#!/usr/bin/env python3
"""Read user memory pages (pages 4..15) from an NTAG21x or MIFARE Ultralight tag."""

import time

from si512 import Si512


def main() -> None:
    with Si512.from_i2c(bus=1, address=0x28) as reader:
        print("Hold an NTAG21x / MIFARE Ultralight tag on the antenna...")
        while True:
            card = reader.read_card()
            if card:
                print(f"\nTag: {card.uid} | {card.card_type}")
                for start_page in (4, 8, 12):
                    chunk = reader.read_page(start_page)
                    if chunk is None:
                        print(f"  Pages {start_page:2d}-{start_page+3:2d}: <read failed>")
                        break
                    for offset in range(4):
                        page = chunk[offset * 4 : (offset + 1) * 4]
                        hex_str = " ".join(f"{b:02X}" for b in page)
                        ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in page)
                        print(f"  Page {start_page + offset:2d}: {hex_str}  |{ascii_str}|")
                reader.halt()
                break
            time.sleep(0.08)


if __name__ == "__main__":
    main()
