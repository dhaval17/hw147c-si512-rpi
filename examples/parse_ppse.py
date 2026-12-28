#!/usr/bin/env python3
"""Step 2 example: activate ISO-DEP, fetch SELECT PPSE, and decode its BER-TLV tree."""

from __future__ import annotations

import time

from si512 import IsoDep, IsoDepError, Si512, find_all_tags, find_tag, format_tlv, parse_tlv

# Standard EMV contactless PPSE directory selection APDU: "2PAY.SYS.DDF01"
SELECT_PPSE_APDU = bytes.fromhex("00A404000E325041592E5359532E444446303100")


def main() -> None:
    with Si512.from_i2c(bus=1, address=0x28) as reader:
        info = reader.self_test()
        print(f"Si512 ready | Version={info['version']} | CRC_OK={info['crc_ok']}")
        print("Hold an ISO 14443-4 card (credit/debit card or unlocked NFC phone) flat on the antenna...")

        while True:
            card = reader.read_card(wake_all=True)
            if not card:
                time.sleep(0.08)
                continue

            if card.sak_byte != 0x20:
                print(f"[SKIP] UID={card.uid} | SAK={card.sak} ({card.card_type})")
                reader.halt()
                time.sleep(0.5)
                continue

            print(f"\n[CARD] UID={card.uid} | SAK={card.sak} | {card.card_type}")
            iso = IsoDep(reader)
            try:
                ats = iso.activate()
                print(f"  [ATS] raw={ats.raw.hex(' ').upper()} | FSC={ats.fsc}B | FWI={ats.fwi} ({ats.fwt_ms:.1f}ms)")
                data, sw1, sw2 = iso.transceive_apdu(SELECT_PPSE_APDU)
                print(f"  [PPSE] SW={sw1:02X}{sw2:02X} | len={len(data)} bytes\n")

                if (sw1, sw2) != (0x90, 0x00) or not data:
                    print("  No PPSE directory returned (this may not be an EMV payment card).")
                    continue

                nodes = parse_tlv(data)
                print(format_tlv(nodes))

                print("\nDetected Payment Apps:")
                apps = find_all_tags(nodes, 0x61)
                if not apps:
                    print("  (none found in PPSE)")
                for app in apps:
                    aid = find_tag([app], 0x4F)
                    lbl = find_tag([app], 0x50)
                    prio = find_tag([app], 0x87)
                    aid_str = aid.value.hex().upper() if aid else "?"
                    lbl_str = lbl.value.decode("ascii", "replace") if lbl else "(no label)"
                    prio_str = f"priority={prio.value[0]}" if prio and prio.value else ""
                    print(f"  - {aid_str} | {lbl_str} {prio_str}".rstrip())
                break
            except IsoDepError as exc:
                print(f"  [RETRY] {exc} — hold the card flat and steady for a second...")
                reader.halt()
                time.sleep(0.25)
            finally:
                iso.deselect()


if __name__ == "__main__":
    main()
