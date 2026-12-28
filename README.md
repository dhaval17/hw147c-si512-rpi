# hw147c-si512-rpi

Pure-Python **I2C / SPI driver** for the red **`HW-147C V0.0.1` (`Si512`)** NFC/RFID module on Raspberry Pi — the budget board frequently **sold as a "PN532 NFC V3"** that breaks standard PN532 libraries.

> **Getting *"Didn't find PN53x board"*?**  
> Check `i2cdetect -y 1`. If your board shows up at **`0x28`** instead of **`0x24`**, you likely have an **HW-147C (`Si512`)** — not a genuine NXP PN532. This library handles it out of the box with zero extra firmware or C builds.

---

## Why Standard PN532 (and MFRC522) Libraries Fail

1. **Wrong chip:** Many online listings advertise the red `HW-147C V0.0.1` PCB as a *PN532 NFC V3*. In reality, it uses the **Si512** (Nanjing Zhongke Microelectronics) — a **PN512 / MFRC522-compatible** 13.56 MHz RF front-end IC, **not** an NXP PN532.
2. **Wrong I2C address:** A genuine PN532 sits at **`0x24`**. The HW-147C (`Si512`) sits at **`0x28`** and reports `VersionReg (0x37) = 0x82`.
3. **Missing `Initiator` bit (`ControlReg = 0x10`):** Unlike a regular MFRC522 (which is always a reader), the **Si512 / PN512 resets with `ControlReg (0x0C) = 0x00`** (passive target mode). If you use a plain MFRC522 driver without setting bit 4 (`CTRL_INITIATOR = 0x10`), `TRANSCEIVE` hangs with `FIFO=1` and never transmits over the antenna. **This library sets it automatically.**

| Feature | HW-147C (`Si512`) | Genuine NXP `PN532` |
|---|---|---|
| **I2C Address** | `0x28` | `0x24` |
| **Register ID** | `VersionReg (0x37) = 0x82` | Firmware command protocol |
| **Onboard firmware stack** | No (raw register chip) | Yes (high-level commands) |
| **MIFARE Classic / Ultralight / NTAG21x** | Supported | Supported |
| **Standard PN532 libs (`adafruit-pn532`, `libnfc`, ESPHome)** | No | Yes |
| **Turnkey P2P / Android HCE card emulation** | Manual stack required | Built in |

---

## Wiring Diagrams & DIP Switch (`SW1`)

> **Always power `VCC` from `3.3V` (Pin 1), not `5V`.** Raspberry Pi GPIOs are strictly 3.3V tolerant.  
> Always match the **printed pin labels** on your PCB rather than wire position alone — some red board revisions swap `GND`/`VCC` or `SDA`/`SCL`.

### DIP Switch `SW1` Settings (printed on the HW-147C PCB)

| Mode | Switch `1` | Switch `2` |
|---|---|---|
| **HSU (UART)** | `0` (OFF / Left) | `0` (OFF / Left) |
| **I2C** *(Recommended)* | `1` (ON / Right) | `0` (OFF / Left) |
| **SPI** | `0` (OFF / Left) | `1` (ON / Right) |

---

### I2C Mode (Recommended — 4 Wires, Tested on Hardware)

Set `SW1` to **`1 = ON (right)`**, **`2 = OFF (left)`**, and use the 4-pin header on the **left edge** (`GND, VCC, SCL, SDA`).

![HW-147C Si512 I2C Wiring Diagram for Raspberry Pi 3 B+](docs/hw147c_i2c_wiring.png)

| Module Pin | Raspberry Pi Pin | Function |
|---|---|---|
| `GND` | **Pin 6** (`GND`) | Ground |
| `VCC` | **Pin 1** (`3.3V`) | 3.3V Power |
| `SCL` | **Pin 5** (`GPIO 3 / SCL1`) | I2C Clock |
| `SDA` | **Pin 3** (`GPIO 2 / SDA1`) | I2C Data |

---

### SPI Mode (Alternative — 6 Wires + Optional `RST`)

Set `SW1` to **`1 = OFF (left)`**, **`2 = ON (right)`**, and use the 8-pin header along the **top edge** (`SCK, MISO, MOSI, SS, VCC, GND, IRQ, RST`).

![HW-147C Si512 SPI Wiring Diagram for Raspberry Pi 3 B+](docs/hw147c_spi_wiring.png)

| Module Pin | Raspberry Pi Pin | Function |
|---|---|---|
| `SCK` | **Pin 23** (`GPIO 11 / SCLK`) | SPI Clock |
| `MISO` | **Pin 21** (`GPIO 9 / MISO`) | SPI MISO |
| `MOSI` | **Pin 19** (`GPIO 10 / MOSI`) | SPI MOSI |
| `SS` | **Pin 24** (`GPIO 8 / CE0`) | SPI Chip Select |
| `VCC` | **Pin 1** (`3.3V`) | 3.3V Power |
| `GND` | **Pin 6** (`GND`) | Ground |
| `IRQ` | *Unconnected* | Not needed for polling |
| `RST` | **Pin 22** (`GPIO 25`) *(optional)* | Hardware reset |

*(Note: I2C at `0x28` is hardware-verified on a Raspberry Pi 3 Model B+ running Debian 13 trixie. The `SPITransport` backend follows the Si512/PN512 SPI framing specification and has unit-test coverage, but has not yet been verified on physical SPI wiring.)*

---

## Raspberry Pi Setup

### 1. Enable I2C (and/or SPI)
```bash
sudo raspi-config nonint do_i2c 0   # enables /dev/i2c-1
sudo raspi-config nonint do_spi 0   # optional: enables /dev/spidev0.0
```

Verify the module is visible on I2C:
```bash
sudo apt install -y i2c-tools python3-smbus2 python3-pip
i2cdetect -y 1
```
You should see **`28`** in the scan output:
```text
20: -- -- -- -- -- -- -- -- 28 -- -- -- -- -- -- --
```

### 2. Install This Package
```bash
git clone https://github.com/dhaval17/hw147c-si512-rpi.git
cd hw147c-si512-rpi

# Inside a venv (recommended on Debian 12/13):
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e .

# Optional: include SPI support
pip install -e ".[spi]"
```

---

## Quick Start (Interactive Menu)

Don't want to remember individual scripts or flags? Launch the interactive menu:

```bash
./run_menu.sh
# or, if installed with pip:
si512-menu
```

It covers hardware self-test, live scanning, MIFARE Classic 1K sector read / full 64-block dump / JSON+BIN backup / write / restore, NTAG page reads, ISO-DEP probe, PPSE parsing, EMV reading, offline POS simulation, and live bus/key/UID-filter settings.

---

## Quick Start (CLI)

### Run Hardware Self-Test
```bash
si512-info
```
Expected output on a working HW-147C (`Si512`):
```text
transport       : I2C(/dev/i2c-1, addr=0x28)
version         : 0x82
control_reg     : 0x10
initiator_mode  : True
tx_control      : 0x83
antenna_on      : True
rf_cfg          : 0x64
hlta_crc        : ['0x57', '0xCD']
crc_ok          : True

Self-test PASSED.
```

### Scan Cards Live
```bash
si512-scan
```
Sample output (verified with MIFARE Classic 1K cards):
```text
[CARD] UID: AB:36:2D:63  (int: 2872454499)
       Type: MIFARE Classic 1K, 4-byte UID  |  ATQA: 04 00  |  SAK: 0x08
```

Useful CLI flags:
```bash
si512-scan --mode i2c --bus 1 --address 0x28 --gain 43
si512-scan --mode spi --bus 0 --device 0 --gain 48
si512-scan --wake-all          # send WUPA instead of REQA
si512-scan --duration 30       # stop automatically after 30 seconds
```

### Read Contactless EMV Credit/Debit Cards (`SAK = 0x20`)
```bash
si512-emv            # reads PPSE -> SELECT AID -> GPO -> READ RECORD
si512-emv --tlv      # also print the decoded BER-TLV tree
si512-emv --masked   # mask PAN and redact Track 2 (57) / PAN (5A) tags
```
> **Privacy note:** `si512-emv` and `examples/read_emv.py` print full PAN/Track 2 by default for local testing on your own test cards — always pass `--masked` before sharing logs or screenshots.  
> Contactless EMV **cannot** read CVV2/CVC2, PINs, or private cryptographic keys.

Hardware-verified on a real contactless **Visa Credit** card (`A0000000031010`) and **MIFARE Classic 1K** cards on Raspberry Pi 3 Model B+.

---

## Python Library Usage

```python
import time
from si512 import Si512, RX_GAIN_43DB

with Si512.from_i2c(bus=1, address=0x28, rx_gain=RX_GAIN_43DB) as reader:
    print(reader.self_test())
    while True:
        card = reader.read_card()
        if card:
            print(card.uid, card.uid_int, card.card_type, card.atqa, card.sak)
            reader.halt()
        time.sleep(0.08)
```

For SPI:
```python
from si512 import Si512

with Si512.from_spi(bus=0, device=0, max_speed_hz=1_000_000) as reader:
    card = reader.read_card()
```

More examples are included in [`examples/`](examples/):
- [`examples/scan_cards.py`](examples/scan_cards.py) — Minimal continuous UID scanner
- [`examples/read_mifare_classic.py`](examples/read_mifare_classic.py) — Authenticate & read a MIFARE Classic 1K sector
- [`examples/dump_mifare_classic.py`](examples/dump_mifare_classic.py) — Dump all 16 sectors / 64 blocks of a MIFARE Classic 1K card on tap
- [`examples/backup_mifare_classic.py`](examples/backup_mifare_classic.py) — Back up a MIFARE Classic 1K card to JSON (and optional raw `.bin`)
- [`examples/write_mifare_classic.py`](examples/write_mifare_classic.py) — Safely write or `--restore` a 16-byte MIFARE Classic 1K data block with read-back verification
- [`examples/read_ntag.py`](examples/read_ntag.py) — Read NTAG21x / MIFARE Ultralight user pages
- [`examples/probe_isodep.py`](examples/probe_isodep.py) — Activate ISO 14443-4 (`RATS`/`ATS`) and send `SELECT PPSE`
- [`examples/parse_ppse.py`](examples/parse_ppse.py) — Decode a card's PPSE BER-TLV directory and list payment AIDs
- [`examples/read_emv.py`](examples/read_emv.py) — Full contactless EMV reader (`--masked`, `--tlv`)
- [`examples/simulate_pos.py`](examples/simulate_pos.py) — Simulated offline POS tap test (`--amount`, `--currency`, no real charge)

### Contactless EMV / ISO-DEP Example
```python
from si512 import EMVReader, IsoDep, Si512

with Si512.from_i2c(bus=1, address=0x28) as reader:
    card = reader.read_card(wake_all=True)
    if card and card.sak_byte == 0x20:
        iso = IsoDep(reader)
        try:
            ats = iso.activate()
            emv = EMVReader(iso).read_card()
            print(emv.selected_aid, emv.app_label, emv.masked_pan, emv.expiry_formatted)
        finally:
            iso.deselect()
```

---

## Project Structure

```text
hw147c-si512-rpi/
├── docs/
│   ├── hw147c_i2c_wiring.png     # I2C wiring diagram (HW-147C ↔ Raspberry Pi 3 B+)
│   └── hw147c_spi_wiring.png     # SPI wiring diagram (HW-147C ↔ Raspberry Pi 3 B+)
├── examples/
│   ├── scan_cards.py
│   ├── read_mifare_classic.py
│   ├── dump_mifare_classic.py
│   ├── backup_mifare_classic.py
│   ├── write_mifare_classic.py
│   ├── read_ntag.py
│   ├── probe_isodep.py
│   ├── parse_ppse.py
│   ├── read_emv.py
│   └── simulate_pos.py
├── src/si512/
│   ├── __init__.py               # Public exports
│   ├── registers.py              # Si512/PN512 register map & constants
│   ├── transport.py              # Transport ABC, I2CTransport, SPITransport
│   ├── cards.py                  # CardInfo dataclass & SAK type detection
│   ├── driver.py                 # Si512 high-level driver
│   ├── isodep.py                 # ISO 14443-4 (ISO-DEP / T=CL) transport
│   ├── tlv.py                    # Recursive BER-TLV & DOL parser
│   ├── emv.py                    # Contactless EMV reader & PAN masking
│   ├── cli.py                    # si512-info, si512-scan, and si512-emv entrypoints
│   └── menu.py                   # Interactive terminal menu (si512-menu)
├── tests/
│   ├── test_si512.py             # Hardware-free core driver tests
│   ├── test_isodep.py            # ISO-DEP framing / WTX / chaining tests
│   ├── test_tlv.py               # BER-TLV & DOL parser tests
│   ├── test_emv.py               # EMV flow, PDOL, GPO, Track 2 & masking tests
│   └── test_menu.py              # Interactive menu helper tests
├── run_menu.sh                   # One-command launcher for si512-menu
├── pyproject.toml
├── LICENSE
└── README.md
```

---

## Troubleshooting

- **`i2cdetect -y 1` shows nothing:** Check `SW1` (`1=ON, 2=OFF`), verify `3.3V` (Pin 1) and `GND` (Pin 6), and make sure `SDA`/`SCL` match the **printed PCB labels**.
- **`i2cdetect -y 1` shows `0x24` instead of `0x28`:** Congratulations — you actually got a genuine **NXP PN532**! Use `adafruit-circuitpython-pn532` or `libnfc` instead of this repo.
- **`si512-info` passes, but a card never triggers a read:**
  - Confirm it's a **13.56 MHz** card/tag (many office access badges are **125 kHz** EM4100/HID Prox and are invisible to any 13.56 MHz NFC reader).
  - Hold the card flat against the red PCB antenna (within ~1–3 cm).
  - Try `--gain 48` and `--wake-all`.
- **Permission denied on `/dev/i2c-1`:** Add your user to the `i2c` group (`sudo usermod -aG i2c $USER`) and log back in.

---

## Running Unit Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## License

MIT License — see [LICENSE](LICENSE).
