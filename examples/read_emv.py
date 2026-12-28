#!/usr/bin/env python3
"""Read public EMV metadata from a contactless credit/debit card (pass --masked to redact PAN/Track 2)."""

from __future__ import annotations

import argparse
import time

from si512 import EMVReader, IsoDep, IsoDepError, SENSITIVE_EMV_TAGS, Si512, format_tlv


def main() -> None:
    parser = argparse.ArgumentParser(description="Read contactless EMV card metadata.")
    parser.add_argument("--masked", action="store_true", help="Mask PAN and redact Track 2/PAN tags in TLV output")
    parser.add_argument("--tlv", action="store_true", help="Print decoded BER-TLV dump")
    parser.add_argument("--bus", type=int, default=1, help="I2C bus number (default: 1)")
    parser.add_argument("--address", type=lambda s: int(s, 0), default=0x28, help="I2C address (default: 0x28)")
    args = parser.parse_args()

    with Si512.from_i2c(bus=args.bus, address=args.address) as reader:
        info = reader.self_test()
        print(f"Si512 ready | Version={info['version']} | CRC_OK={info['crc_ok']}")
        print("Hold a contactless credit/debit card flat on the red antenna...")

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
                print(f"  ATS : {ats.raw.hex(' ').upper()} (FSC={ats.fsc}B, FWI={ats.fwi})")
                emv = EMVReader(iso).read_card()

                print("\nApplications:")
                if not emv.applications:
                    print("  (none returned by PPSE)")
                for app in emv.applications:
                    prio = f"priority={app.priority}" if app.priority is not None else ""
                    print(f"  - {app.aid_hex} | {app.label or '(no label)'} {prio}".rstrip())

                print("\nCard Summary:")
                print(f"  Selected AID : {emv.selected_aid or 'n/a'}")
                print(f"  Label        : {emv.preferred_name or emv.app_label or 'n/a'}")
                pan_out = emv.masked_pan if args.masked else emv.pan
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
                    afl_str = ", ".join(f"SFI {e.sfi} rec {e.first_record}-{e.last_record}" for e in emv.afl)
                    print(f"  AFL          : {afl_str}")

                if args.tlv and emv.tlv_nodes:
                    redact = set(SENSITIVE_EMV_TAGS) if args.masked else None
                    print("\nTLV Dump:")
                    print(format_tlv(emv.tlv_nodes, redact_tags=redact))
                break
            except IsoDepError as exc:
                print(f"  [RETRY] {exc} — hold the card flat and steady for a second...")
                reader.halt()
                time.sleep(0.25)
            finally:
                iso.deselect()


if __name__ == "__main__":
    main()
