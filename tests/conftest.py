"""Shared test helpers: a P1 telegram builder, a BusMeter that runs without serial port, tmux or network,
and the plan of a charge controller."""
import io

import pytest
from rich.console import Console

from src.app import pi
from src.app.pickleit import PickleIt
from src.dm_app.bus_meter import BusMeter
from src.dm_app.telegram import crc16
from src.ev_app.controller import ChargeController


def make_telegram(day_plus=123.456, night_plus=234.567, day_min=10.0, night_min=20.0, gas=1234.567,
                  ts="261130174230W", kw_plus=0.5, quarter_peak=1.234):
    """a telegram as the Belgian digital meter sends it, with a correct checksum"""
    lines = [
        "/FLU5\\253769484_A",
        "",
        "0-0:96.1.4(50221)",
        "0-0:96.1.1(3153414733313031303231363035)",
        f"0-0:1.0.0({ts})",
        f"1-0:1.8.1({day_plus:010.3f}*kWh)",
        f"1-0:1.8.2({night_plus:010.3f}*kWh)",
        f"1-0:2.8.1({day_min:010.3f}*kWh)",
        f"1-0:2.8.2({night_min:010.3f}*kWh)",
        "0-0:96.14.0(0001)",
        f"1-0:1.4.0({quarter_peak:06.3f}*kW)",
        "1-0:1.6.0(261101120000W)(04.321*kW)",
        "0-0:98.1.0(2)(1-0:1.6.0)(1-0:1.6.0)(261001000000S)(260915183000S)(05.111*kW)"
        "(261101000000W)(261020190000S)(04.987*kW)",
        f"1-0:1.7.0({kw_plus:06.3f}*kW)",
        "1-0:2.7.0(00.000*kW)",
        "1-0:32.7.0(230.1*V)",
        "1-0:52.7.0(229.8*V)",
        "1-0:72.7.0(231.0*V)",
        "1-0:94.32.1(400)",
        "0-0:96.3.10(1)",
        "0-0:17.0.0(999.9*kW)",
        "1-0:31.4.0(999*A)",
        "0-0:96.13.0()",
        "0-1:24.1.0(003)",
        "0-1:24.4.0(1)",
        f"0-1:24.2.3(261130174000W)({gas:09.3f}*m3)",
    ]
    body = ("\r\n".join(lines) + "\r\n!").encode("ascii")
    return body + f"{crc16(body):04X}\r\n".encode("ascii")


class LogStub:
    """stands in for the application logger, remembers what was logged"""

    def __init__(self, history_dir):
        self.history_dir, self.lines = history_dir, []

    def add(self, txt, tpe="info", **kw):
        self.lines.append((tpe, txt))

    def log_crash(self, txt):
        self.lines.append(("crash", txt))

    def log_restart(self):
        self.lines.append(("info", "log restart"))

    @property
    def prefix_history(self):
        return f"{self.history_dir}/11-29_"

    def errors(self):
        return [txt for tpe, txt in self.lines if tpe in ("error", "crash")]


@pytest.fixture
def meter(tmp_path, monkeypatch):
    """a BusMeter ready to process telegrams, writing its files in a temporary folder"""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "history").mkdir()
    log = LogStub(tmp_path / "history")
    monkeypatch.setattr(pi, "log_app", log, raising=False)
    monkeypatch.setattr(pi, "pickle_app", PickleIt(log), raising=False)
    monkeypatch.setattr(pi, "socket_app", None, raising=False)
    monkeypatch.setattr(pi, "console", Console(file=io.StringIO(), width=200, height=60), raising=False)
    bm = BusMeter("/dev/null")
    bm.ths_map = {}
    bm.layout = bm.make_layout()
    bm.set_data()
    pi.pickle_app.var_restore(bm)
    bm.set_pointers()
    log.lines.clear()           # the 'no state file yet' message of a first start is not part of a test
    bm.log = log
    return bm

def plan(meter, readings, wishes, now, info):
    """ the plan of a controller that has these wishes and settings """
    controller = ChargeController({}, info, {}, {}, {})
    controller.wishes.update(wishes)
    return controller.plan(meter, readings, now)
