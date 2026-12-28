"""Command-line utilities for testing and scanning cards with the HW-147C (Si512)."""

from __future__ import annotations

import argparse
import sys
import time

from .driver import Si512
from .registers import DEFAULT_I2C_ADDRESS, RX_GAIN_33DB, RX_GAIN_38DB, RX_GAIN_43DB, RX_GAIN_48DB

_GAIN_MAP = {
    33: RX_GAIN_33DB,
    38: RX_GAIN_38DB,
    43: RX_GAIN_43DB,
    48: RX_GAIN_48DB,
}


def _add_connection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--mode",
        choices=("i2c", "spi"),
        default="i2c",
        help="Bus interface matching DIP switch SW1 (default: i2c)",
    )
    parser.add_argument(
        "--bus",
        type=int,
        default=None,
        help="Linux bus number (default: 1 for I2C, 0 for SPI)",
    )
    parser.add_argument(
        "--address",
        type=lambda s: int(s, 0),
        default=DEFAULT_I2C_ADDRESS,
        help=f"I2C slave address (default: 0x{DEFAULT_I2C_ADDRESS:02X})",
    )
    parser.add_argument(
        "--device",
        type=int,
        default=0,
        help="SPI chip-select device number (default: 0)",
    )
    parser.add_argument(
        "--speed",
        type=int,
        default=1_000_000,
        help="SPI clock frequency in Hz (default: 1000000)",
    )
    parser.add_argument(
        "--gain",
        type=int,
        choices=sorted(_GAIN_MAP),
        default=43,
        help="Receiver gain in dB (default: 43)",
    )


def _open_reader(args: argparse.Namespace) -> Si512:
    rx_gain = _GAIN_MAP[args.gain]
    if args.mode == "spi":
        bus = 0 if args.bus is None else args.bus
        return Si512.from_spi(bus=bus, device=args.device, max_speed_hz=args.speed, rx_gain=rx_gain)
    bus = 1 if args.bus is None else args.bus
    return Si512.from_i2c(bus=bus, address=args.address, rx_gain=rx_gain)


def info_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a hardware self-test on the HW-147C (Si512).")
    _add_connection_args(parser)
    args = parser.parse_args(argv)

    with _open_reader(args) as reader:
        info = reader.self_test()
        for k, v in info.items():
            print(f"{k:16s}: {v}")
        ok = bool(info["initiator_mode"] and info["antenna_on"] and info["crc_ok"])
        if not ok:
            print("\nSelf-test FAILED — check wiring, power (3.3V), and SW1 DIP switch.", file=sys.stderr)
            return 1
        print("\nSelf-test PASSED.")
        return 0


def scan_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Continuously scan ISO 14443A NFC cards/tags.")
    _add_connection_args(parser)
    parser.add_argument(
        "--wake-all",
        action="store_true",
        help="Send WUPA instead of REQA (also detects cards currently in HALT state)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.08,
        help="Polling delay in seconds (default: 0.08)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Optional scan duration in seconds (0 = run until Ctrl+C)",
    )
    args = parser.parse_args(argv)

    with _open_reader(args) as reader:
        info = reader.self_test()
        print(
            f"Si512 ready | {info['transport']} | Version={info['version']} "
            f"| Control={info['control_reg']} | TxControl={info['tx_control']} "
            f"| CRC_OK={info['crc_ok']}"
        )
        print("Hold an NFC card, keyfob, or tag close to the red antenna... (Ctrl+C to stop)\n", flush=True)

        last_uid: str | None = None
        last_seen = 0.0
        started = time.monotonic()

        try:
            while True:
                if args.duration > 0 and (time.monotonic() - started) >= args.duration:
                    break
                card = reader.read_card(wake_all=args.wake_all)
                now = time.monotonic()
                if card is not None:
                    if card.uid != last_uid or (now - last_seen) > 1.5:
                        print(f"[CARD] UID: {card.uid}  (int: {card.uid_int})")
                        print(f"       Type: {card.card_type}  |  ATQA: {card.atqa}  |  SAK: {card.sak}\n", flush=True)
                    last_uid = card.uid
                    last_seen = now
                    reader.halt()
                elif last_uid is not None and (now - last_seen) > 0.8:
                    last_uid = None
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(scan_main())
