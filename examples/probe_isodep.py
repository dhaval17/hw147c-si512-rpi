#!/usr/bin/env python3
"""Step 1 hardware probe: activate ISO 14443-4 (RATS/ATS) and send SELECT PPSE."""

from __future__ import annotations

import time

from si512 import IsoDep, IsoDepError, Si512

# Standard EMV contactless PPSE directory selection APDU: "2PAY.SYS.DDF01"
SELECT_PPSE_APDU = bytes.fromhex("00A404000E325041592E5359532E444446303100")


def main() -> None:
    with Si512.from_i2c(bus=1, address=0x28) as reader:
        info = reader.self_test()
        print(f"Si512 ready | Version={info['version']} | CRC_OK={info['crc_ok']}")
        print("Hold an ISO 14443-4 card (bank card / DESFire / unlocked NFC phone) on the antenna...")

        while True:
            card = reader.read_card(wake_all=True)
            if card:
                print(f"\n[CARD] UID={card.uid} | SAK={card.sak} | {card.card_type}")
                if card.sak_byte != 0x20:
                    print("  Not an ISO 14443-4 (SAK=0x20) card — skipping RATS.")
                    reader.halt()
                    time.sleep(0.8)
                    continue

                isodep = IsoDep(reader)
                try:
                    ats = isodep.activate()
                    print(f"  [ATS] raw={ats.raw.hex(' ').upper()}")
                    print(
                        f"        FSCI={ats.fsci} (FSC={ats.fsc}B) | FWI={ats.fwi} "
                        f"(FWT={ats.fwt_ms:.1f}ms) | SFGI={ats.sfgi} | CID={ats.supports_cid}"
                    )
                    if ats.historical_bytes:
                        print(f"        historical={ats.historical_bytes.hex(' ').upper()}")

                    data, sw1, sw2 = isodep.transceive_apdu(SELECT_PPSE_APDU)
                    print(f"  [PPSE] SW={sw1:02X}{sw2:02X} | len={len(data)} bytes")
                    if data:
                        print(f"         hex={data.hex(' ').upper()}")
                except IsoDepError as exc:
                    print(f"  [ISO-DEP ERROR] {exc}")
                finally:
                    isodep.deselect()
                break
            time.sleep(0.08)


if __name__ == "__main__":
    main()
