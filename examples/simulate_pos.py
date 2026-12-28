#!/usr/bin/env python3
"""Simulated offline POS terminal test (e.g. $1.00 USD) — NO REAL PAYMENT OR CHARGE.

Sends a real EMV contactless GPO request carrying the requested amount/currency
in the PDOL so you can inspect the card's live response (AIP, AFL, ATC, and
Application Cryptogram / CID if returned by the card during GPO).

No acquiring bank, network, or settlement occurs — zero money is ever charged.
Note: Running GPO with a non-zero amount typically increments the card's
internal Application Transaction Counter (ATC, tag 9F36) by 1.
"""

from __future__ import annotations

import argparse
from decimal import Decimal
import time

from si512 import EMVReader, IsoDep, IsoDepError, SENSITIVE_EMV_TAGS, Si512, find_tag, format_tlv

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


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Simulated offline EMV POS tap test (NO real charge)."
    )
    parser.add_argument(
        "--amount",
        type=Decimal,
        default=Decimal("1.00"),
        help="Simulated payment amount in major units (default: 1.00)",
    )
    parser.add_argument(
        "--currency",
        choices=sorted(_CURRENCIES),
        default="USD",
        help="Currency code (default: USD)",
    )
    parser.add_argument(
        "--masked",
        action="store_true",
        help="Mask PAN and redact Track 2/PAN tags in TLV output",
    )
    parser.add_argument(
        "--tlv",
        action="store_true",
        help="Print full decoded BER-TLV response tree",
    )
    parser.add_argument("--bus", type=int, default=1)
    parser.add_argument("--address", type=lambda s: int(s, 0), default=0x28)
    args = parser.parse_args()

    amount_cents = int((args.amount * 100).to_integral_exact())
    currency_code, country_code = _CURRENCIES[args.currency]

    print("=" * 60)
    print("  SIMULATED OFFLINE POS TEST  (NO REAL PAYMENT / NO CHARGE)")
    print(f"  Requested Amount : {args.amount:.2f} {args.currency} (9F02={amount_cents:012d}, 5F2A={currency_code:04X})")
    print("=" * 60)

    with Si512.from_i2c(bus=args.bus, address=args.address) as reader:
        print("Tap your contactless card flat on the red antenna...\n")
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

            iso = IsoDep(reader)
            try:
                ats = iso.activate()
                emv = EMVReader(
                    iso,
                    amount_cents=amount_cents,
                    country_code=country_code,
                    currency_code=currency_code,
                ).read_card()

                pan_out = emv.masked_pan if args.masked else emv.pan
                print("[SIMULATED TERMINAL RECEIPT — OFFLINE ONLY]")
                print(f"  Card UID    : {card.uid}")
                print(f"  ATS         : {ats.raw.hex(' ').upper()} (FSC={ats.fsc}B, FWI={ats.fwi})")
                print(f"  Application : {emv.preferred_name or emv.app_label or 'n/a'} ({emv.selected_aid or 'n/a'})")
                print(f"  PAN         : {pan_out or 'n/a'}")
                print(f"  Expiry      : {emv.expiry_formatted or 'n/a'}")
                print(f"  Amount      : {args.amount:.2f} {args.currency}")

                nodes = emv.tlv_nodes or []
                cid_node = find_tag(nodes, 0x9F27)
                ac_node = find_tag(nodes, 0x9F26)
                atc_node = find_tag(nodes, 0x9F36)
                iad_node = find_tag(nodes, 0x9F10)
                ctq_node = find_tag(nodes, 0x9F6C)

                print("\n[CARD CRYPTOGRAM RESPONSE]")
                if cid_node and cid_node.value:
                    cid_val = cid_node.value[0]
                    cid_desc = _CID_TYPES.get(cid_val & 0xC0, "Unknown")
                    print(f"  CID (9F27)  : 0x{cid_val:02X} — {cid_desc}")
                else:
                    print("  CID (9F27)  : not returned in GPO (common if card requires GENERATE AC)")

                if ac_node:
                    print(f"  AC  (9F26)  : {ac_node.value.hex(' ').upper()}")
                if atc_node:
                    atc_int = int.from_bytes(atc_node.value, "big")
                    print(f"  ATC (9F36)  : {atc_node.value.hex(' ').upper()} (tx #{atc_int})")
                if iad_node:
                    print(f"  IAD (9F10)  : {iad_node.value.hex(' ').upper()}")
                if ctq_node:
                    print(f"  CTQ (9F6C)  : {ctq_node.value.hex(' ').upper()}")

                print("\n  Status: STOPPED OFFLINE (a real terminal would forward the ARQC to the issuer bank).")
                if args.tlv and nodes:
                    redact = set(SENSITIVE_EMV_TAGS) if args.masked else None
                    print("\nTLV Dump:")
                    print(format_tlv(nodes, redact_tags=redact))
                break
            except IsoDepError as exc:
                print(f"[RETRY] {exc} — hold card flat and steady...")
                reader.halt()
                time.sleep(0.25)
            finally:
                iso.deselect()


if __name__ == "__main__":
    main()
