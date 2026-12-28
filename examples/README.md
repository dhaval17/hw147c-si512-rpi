# Examples

All scripts below default to **I2C bus `1`, address `0x28`** (HW-147C `SW1`: `1=ON, 2=OFF`).

If you haven't installed the package with `pip install -e .`, prefix commands with `PYTHONPATH=src` from the repository root:

```bash
PYTHONPATH=src python3 examples/<script>.py
```

---

## Quick Reference

| Script | Card Type | What It Does |
|---|---|---|
| [`scan_cards.py`](scan_cards.py) | Any ISO 14443A | Continuously polls and prints UID, integer ID, card type, ATQA, and SAK |
| [`read_mifare_classic.py`](read_mifare_classic.py) | MIFARE Classic 1K (`0x08`) | Authenticates and reads all 4 blocks of sector 1 (blocks `4–7`) |
| [`dump_mifare_classic.py`](dump_mifare_classic.py) | MIFARE Classic 1K (`0x08`) | Reads and prints all 16 sectors / 64 blocks on tap (supports `--loop`, `--uid`) |
| [`backup_mifare_classic.py`](backup_mifare_classic.py) | MIFARE Classic 1K (`0x08`) | Backs up all 64 blocks to a JSON file (plus optional raw 1024-byte `.bin`) |
| [`write_mifare_classic.py`](write_mifare_classic.py) | MIFARE Classic 1K (`0x08`) | Safely writes or restores a 16-byte data block with before/after read-back verification |
| [`read_ntag.py`](read_ntag.py) | NTAG21x / Ultralight (`0x00`) | Reads user memory pages `4–15` (hex + ASCII) |
| [`probe_isodep.py`](probe_isodep.py) | ISO 14443-4 (`0x20`) | Activates ISO-DEP (`RATS` → `ATS`) and sends `SELECT PPSE` |
| [`parse_ppse.py`](parse_ppse.py) | ISO 14443-4 / EMV (`0x20`) | Fetches `SELECT PPSE`, decodes its BER-TLV tree, and lists payment AIDs and labels |
| [`read_emv.py`](read_emv.py) | EMV contactless (`0x20`) | Full EMV read (`PPSE` → `SELECT AID` → `GPO` → `READ RECORD`) with `--tlv` / `--masked` |
| [`simulate_pos.py`](simulate_pos.py) | EMV contactless (`0x20`) | Offline simulated POS tap test sending an amount/currency in PDOL (no real charge) |

---

## General Scanning

### `scan_cards.py`
Minimal continuous scanner that prints each tapped card's UID and detected type.
```bash
PYTHONPATH=src python3 examples/scan_cards.py
```

---

## MIFARE Classic 1K (`SAK = 0x08`)

> All MIFARE Classic examples default to the factory Key A (`FFFFFFFFFFFF`).  
> Pass `--key <12-hex>` (and optionally `--key-b`) for custom keys, and `--uid AA:BB:CC:DD` to restrict operations to one specific test card.

### Recommended Backup → Write → Verify → Restore Workflow

1. **Back up the card first (`backup_mifare_classic.py`)**
   Saves all 16 sectors / 64 blocks to `backup_<UID>_<timestamp>.json` (and optional raw 1024-byte `.bin` dump with `--bin`).
   ```bash
   PYTHONPATH=src python3 examples/backup_mifare_classic.py --uid AB:36:2D:63 --bin
   ```
   *(Note: Key A bytes inside sector trailers always read back as `00 00 00 00 00 00` by hardware design.)*

2. **Write a data block (`write_mifare_classic.py`)**
   Prints `BEFORE`, writes 16 bytes, reads back `AFTER`, and verifies `MATCH!`. Refuses `block 0` and sector trailers (`3, 7, 11, ...`).
   ```bash
   # Write UTF-8 text (null-padded to 16 bytes)
   PYTHONPATH=src python3 examples/write_mifare_classic.py --uid AB:36:2D:63 --block 4 --text "HELLO SI512!"

   # Or write exact 16 raw bytes as hex
   PYTHONPATH=src python3 examples/write_mifare_classic.py --uid AB:36:2D:63 --block 4 --hex "00112233445566778899AABBCCDDEEFF"
   ```

3. **Read back a sector or the whole card**
   - `read_mifare_classic.py` — quick dump of **sector 1** (blocks `4–7`):
     ```bash
     PYTHONPATH=src python3 examples/read_mifare_classic.py
     ```
   - `dump_mifare_classic.py` — dump **all 64 blocks** (pass `--loop` to keep listening after each tap):
     ```bash
     PYTHONPATH=src python3 examples/dump_mifare_classic.py --loop
     ```

4. **Restore a block from your backup**
   ```bash
   PYTHONPATH=src python3 examples/write_mifare_classic.py --uid AB:36:2D:63 --block 4 --restore backup_AB362D63_<timestamp>.json
   ```

---

## NTAG21x / MIFARE Ultralight (`SAK = 0x00`)

### `read_ntag.py`
Reads user memory pages `4–15` (4 bytes per page) and displays hex + ASCII.
```bash
PYTHONPATH=src python3 examples/read_ntag.py
```

---

## ISO 14443-4 & Contactless EMV (`SAK = 0x20`)

> Works with contactless Visa/Mastercard/RuPay cards and unlocked NFC phones.  
> **Privacy note:** `read_emv.py` and `simulate_pos.py` print full PAN/Track 2 by default for local testing on your own test cards — pass `--masked` before sharing logs or screenshots.

### `probe_isodep.py`
Low-level Layer 4 test: sends `RATS`, prints parsed `ATS` parameters (`FSC`, `FWI`, `FWT`, historical bytes), and prints the raw `SELECT PPSE` response.
```bash
PYTHONPATH=src python3 examples/probe_isodep.py
```

### `parse_ppse.py`
Retries cleanly on grazing taps, parses the `SELECT PPSE` BER-TLV response, and lists all payment AIDs, labels, and priorities.
```bash
PYTHONPATH=src python3 examples/parse_ppse.py
```

### `read_emv.py`
Runs the full contactless EMV read sequence (`PPSE` → `SELECT AID` → `GPO` → `READ RECORD`) with zero amount.
```bash
PYTHONPATH=src python3 examples/read_emv.py              # summary
PYTHONPATH=src python3 examples/read_emv.py --tlv        # include decoded BER-TLV dump
PYTHONPATH=src python3 examples/read_emv.py --masked     # mask PAN & redact 5A/57
```

### `simulate_pos.py`
Offline simulated POS terminal test: sends a requested amount/currency in the `GPO` PDOL (`9F02`, `5F2A`, `9F1A`) and displays the card's live cryptogram response (`CID` `9F27`, `AC`/`ARQC` `9F26`, `ATC` `9F36`, `IAD` `9F10`, `CTQ` `9F6C`). **No real payment or charge occurs** (note that non-zero `GPO` requests typically increment the card's internal `ATC` counter by 1).
```bash
PYTHONPATH=src python3 examples/simulate_pos.py --amount 1.00 --currency USD
PYTHONPATH=src python3 examples/simulate_pos.py --amount 1.00 --currency USD --tlv --masked
```
