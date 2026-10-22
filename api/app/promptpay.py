"""PromptPay QR payloads (Thai QR Payment / EMVCo merchant-presented format).

The payload is a string of TLV fields: 2-digit tag, 2-digit length, value. It ends with a
CRC-16/CCITT-FALSE checksum over everything before it. Any Thai banking app can scan it.
"""

import re

PROMPTPAY_AID = "A000000677010111"


def normalize_id(raw: str) -> str:
    digits = re.sub(r"[\s-]", "", raw)
    if re.fullmatch(r"0\d{9}", digits) or re.fullmatch(r"\d{13}", digits):
        return digits
    raise ValueError("PromptPay ID must be a 10-digit mobile number or a 13-digit tax/national ID")


def _field(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def build_payload(promptpay_id: str, amount_satang: int | None = None) -> str:
    pid = normalize_id(promptpay_id)
    # Mobile numbers are sent as 0066 + number without the leading 0; 13-digit IDs as-is.
    target = _field("01", "0066" + pid[1:]) if len(pid) == 10 else _field("02", pid)
    fields = [
        _field("00", "01"),  # payload format version
        _field("01", "12" if amount_satang else "11"),  # 12 = one-time (has amount), 11 = static
        _field("29", _field("00", PROMPTPAY_AID) + target),
        _field("58", "TH"),
        _field("53", "764"),  # THB
    ]
    if amount_satang:
        fields.append(_field("54", f"{amount_satang // 100}.{amount_satang % 100:02d}"))
    data = "".join(fields) + "6304"  # CRC tag + length are part of the checksummed data
    return data + f"{crc16(data.encode()):04X}"
