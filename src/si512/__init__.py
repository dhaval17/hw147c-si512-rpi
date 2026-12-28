"""Pure-Python driver for the HW-147C (Si512 / PN512-compatible) NFC/RFID module."""

from .cards import CardInfo, identify_card
from .driver import Si512
from .isodep import ATSInfo, IsoDep, IsoDepError
from .registers import (
    DEFAULT_I2C_ADDRESS,
    EXPECTED_VERSION_SI512_V2,
    RX_GAIN_33DB,
    RX_GAIN_38DB,
    RX_GAIN_43DB,
    RX_GAIN_48DB,
)
from .transport import I2CTransport, SPITransport, Transport

__all__ = [
    "Si512",
    "CardInfo",
    "identify_card",
    "IsoDep",
    "IsoDepError",
    "ATSInfo",
    "Transport",
    "I2CTransport",
    "SPITransport",
    "DEFAULT_I2C_ADDRESS",
    "EXPECTED_VERSION_SI512_V2",
    "RX_GAIN_33DB",
    "RX_GAIN_38DB",
    "RX_GAIN_43DB",
    "RX_GAIN_48DB",
]

__version__ = "0.1.0"
