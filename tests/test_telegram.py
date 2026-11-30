from conftest import make_telegram

from src.dm_app.telegram import MAX_TELEGRAM_BYTES, crc16, split_telegrams, telegram_crc_ok


def test_crc16_standard_check_value():
    # published check value of CRC-16/ARC
    assert crc16(b"123456789") == 0xBB3D


def test_one_complete_telegram():
    telegram = make_telegram()
    assert split_telegrams(telegram) == ([telegram], b"")
    assert telegram_crc_ok(telegram)


def test_half_telegram_waits_for_the_rest():
    telegram = make_telegram()
    telegrams, rest = split_telegrams(telegram[:100])
    assert telegrams == [] and rest == telegram[:100]
    assert split_telegrams(rest + telegram[100:]) == ([telegram], b"")


def test_several_telegrams_and_a_started_one():
    first, second = make_telegram(day_plus=1.0), make_telegram(day_plus=2.0)
    telegrams, rest = split_telegrams(first + second + first[:50])
    assert telegrams == [first, second] and rest == first[:50]


def test_tail_of_a_previous_telegram_is_skipped():
    telegram = make_telegram()
    assert split_telegrams(b"1-0:1.7.0(00.500*kW)\r\n!ABCD\r\n" + telegram) == ([telegram], b"")


def test_noise_without_a_telegram_start_is_dropped():
    assert split_telegrams(b"\xff\x00garbage\r\n") == ([], b"")


def test_endless_noise_does_not_grow_the_buffer():
    assert split_telegrams(b"/" + b"x" * (MAX_TELEGRAM_BYTES + 1)) == ([], b"")


def test_changed_byte_fails_the_checksum():
    telegram = bytearray(make_telegram())
    telegram[40] ^= 0x01
    assert not telegram_crc_ok(bytes(telegram))


def test_missing_checksum_is_not_ok():
    assert not telegram_crc_ok(b"/FLU5\r\n\r\n1-0:1.7.0(00.500*kW)\r\n!\r\n")
