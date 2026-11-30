#!/usr/bin/python3
"""Framing and checksum of P1 telegrams:  /header ... data lines ... !6E4B  (CRC16 over "/" up to and including "!")"""
import re

_TELEGRAM_END = re.compile(rb"\r\n!([0-9A-Fa-f]{4})\r\n")
MAX_TELEGRAM_BYTES = 16384      # a telegram is a few kB, more without an end is line noise


def crc16(data: bytes) -> int:
    """CRC-16/ARC as the P1 port uses, a few lines instead of the crcmod package"""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def split_telegrams(buffer: bytes) -> tuple[list[bytes], bytes]:
    """cut the complete telegrams out of the serial buffer, return them and the unfinished rest"""
    telegrams = []
    while (start := buffer.find(b"/")) >= 0 and (end := _TELEGRAM_END.search(buffer, start)):
        telegrams.append(bytes(buffer[start:end.end()]))
        buffer = buffer[end.end():]
    rest = bytes(buffer[start:]) if start >= 0 else b""
    return telegrams, (rest if len(rest) <= MAX_TELEGRAM_BYTES else b"")


def telegram_crc_ok(telegram: bytes) -> bool:
    body, _, given = telegram.rpartition(b"!")
    try:
        return int(given.strip(), 16) == crc16(body + b"!")
    except ValueError:              # no readable checksum
        return False
