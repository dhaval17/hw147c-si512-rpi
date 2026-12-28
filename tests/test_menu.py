"""Unit tests for the interactive menu helpers."""

from __future__ import annotations

import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from si512.menu import MenuConfig, find_backup_files, parse_mifare_key, run_menu


class TestMenu(unittest.TestCase):
    def test_connection_summary_i2c_and_spi(self) -> None:
        cfg_i2c = MenuConfig(mode="i2c", bus=1, address=0x28, gain_db=43)
        self.assertIn("I2C /dev/i2c-1 @ 0x28", cfg_i2c.connection_summary())
        self.assertIn("43 dB", cfg_i2c.connection_summary())

        cfg_spi = MenuConfig(mode="spi", bus=0, device=0, speed=1_000_000, gain_db=48, uid_filter="AB:36:2D:63")
        self.assertIn("SPI /dev/spidev0.0", cfg_spi.connection_summary())
        self.assertIn("AB:36:2D:63", cfg_spi.connection_summary())

    def test_parse_mifare_key(self) -> None:
        self.assertEqual(parse_mifare_key("FF:FF:FF:FF:FF:FF"), b"\xff" * 6)
        self.assertEqual(parse_mifare_key("a0a1a2a3a4a5"), bytes.fromhex("A0A1A2A3A4A5"))
        with self.assertRaises(ValueError):
            parse_mifare_key("AABB")

    def test_find_backup_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "backup_A_20260101.json").write_text("{}")
            (p / "backup_B_20260102.json").write_text("{}")
            (p / "other.json").write_text("{}")
            found = find_backup_files(p)
            self.assertEqual([f.name for f in found], ["backup_B_20260102.json", "backup_A_20260101.json"])

    def test_run_menu_exit_option(self) -> None:
        buf = io.StringIO()
        with patch("builtins.input", return_value="0"), patch("sys.stdout", buf):
            rc = run_menu(MenuConfig())
        self.assertEqual(rc, 0)
        self.assertIn("HW-147C (Si512) NFC / RFID Toolbox", buf.getvalue())
        self.assertIn("Bye!", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
