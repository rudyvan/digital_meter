import asyncio
import types

from conftest import make_telegram

from src.app import pi
from src.config import usage_rows
from src.dm_app.bus_meter import InputChunkProtocol


class FakeTransport:
    closed = False

    def close(self):
        self.closed = True


def run_with_serial(meter, monkeypatch, script):
    """run the real main loop, 'script' plays the serial port and gets the protocol to feed bytes into"""
    monkeypatch.setattr(pi, "tmux", types.SimpleNamespace(close_sessions=lambda: None), raising=False)

    async def serial_start():
        meter.transport, meter.protocol = FakeTransport(), InputChunkProtocol()
        meter.protocol.connection_made(meter.transport)
        asyncio.get_running_loop().create_task(script(meter.protocol))

    monkeypatch.setattr(meter, "serial_start", serial_start)
    return asyncio.run(asyncio.wait_for(meter.main_loop(), timeout=5))


def test_telegrams_in_pieces_are_booked_and_a_lost_port_stops_with_exit_code_1(meter, monkeypatch):
    first = make_telegram(day_plus=100.0, ts="261130174230W")
    second = make_telegram(day_plus=100.25, ts="261130174231W")

    async def script(protocol):
        stream = first + second
        for pos in range(0, len(stream), 97):           # the serial port delivers arbitrary chunks
            protocol.data_received(stream[pos:pos + 97])
            await asyncio.sleep(0)
        await asyncio.sleep(0.05)
        protocol.connection_lost(None)

    assert run_with_serial(meter, monkeypatch, script) == 1
    assert meter.usage["Today"][usage_rows.index("+Day")] == 0.25
    assert meter.transport.closed
    assert any("serial port" in txt for txt in meter.log.errors())


def test_loop_sleeps_while_the_meter_is_silent(meter, monkeypatch):
    """the old loop never slept and kept one processor core busy; count how often the loop body runs when idle"""
    rounds = []
    real_wait = asyncio.Event.wait

    async def counting_wait(self):
        rounds.append(1)
        return await real_wait(self)

    monkeypatch.setattr(asyncio.Event, "wait", counting_wait)

    async def script(protocol):
        protocol.data_received(make_telegram(ts="261130174230W"))
        await asyncio.sleep(0.3)                        # silence
        protocol.connection_lost(None)

    run_with_serial(meter, monkeypatch, script)
    assert len(rounds) <= 3                             # one per delivery, not thousands


def test_stop_request_saves_the_state_and_ends_with_exit_code_0(meter, monkeypatch, tmp_path):
    import os
    import pickle
    import signal

    async def script(protocol):
        protocol.data_received(make_telegram(day_plus=100.0, ts="261130174230W"))
        await asyncio.sleep(0.05)
        protocol.data_received(make_telegram(day_plus=100.75, ts="261130174231W"))   # within the minute: not saved yet
        await asyncio.sleep(0.05)
        os.kill(os.getpid(), signal.SIGTERM)

    assert run_with_serial(meter, monkeypatch, script) == 0
    with open(tmp_path / "data.pickle", "rb") as f:
        assert pickle.load(f)["usage"]["Today"][usage_rows.index("+Day")] == 0.75
