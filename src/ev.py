#!/usr/bin/python3
# The charge controller: reads the meter and the charge cables and gives each cable its current.
# Start with:  python -m src.ev   (the ev session of scripts/sessions.sh)

import asyncio
import datetime

from aiohttp import ClientSession
from rich.console import Group
from rich.live import Live
from rich.table import Table
from rich.traceback import install

from .settings import cable_info, charge_info, socket_info
from .app.my_socket import SocketApp
from .ev_app.cables import get_json, load_cables
from .ev_app.controller import plan

install(width=180, extra_lines=10, show_locals=False)

COLUMNS = {"state": "State", "paused": "Paused", "amps_set": "Set A", "kw": "kW", "session_kwh": "Session kWh"}


def show(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, datetime.datetime):
        return value.strftime("%a %H:%M")
    return "-" if value is None else f"{value:.2f}" if isinstance(value, float) else str(value)


def screen(meter, cables, readings, todo, problem):
    table = Table("Cable", *COLUMNS.values(), "Plan A", "Plan kW", "Ready", "Why",
                  title="Charge cables" + ("" if charge_info["control"] else "  (only showing, nothing is set)"))
    for cable in cables:
        reading, want = readings[cable.key], todo[cable.key]
        now = [show(reading[key]) for key in COLUMNS] if reading else ["no answer"] + [""] * (len(COLUMNS) - 1)
        table.add_row(cable.name, *now, *(show(want[key]) for key in ("amps", "kw", "ready", "why")))
    house = f"House {meter['kw']:.2f} kW, quarter so far {meter['quarter_kw']:.2f} kW, " \
            f"month peak {meter['month_peak_kw']:.2f} kW" if meter else "No values from the meter"
    return Group(table, house, problem)


async def apply(session, cables, readings, todo):
    for cable in cables:
        reading, give = readings[cable.key], todo[cable.key]["amps"]
        if reading and reading["plugged"]:
            if give and give != reading["amps_set"]:
                await cable.set_amps(session, give)
            if reading["paused"] != (give == 0):
                await cable.pause(session, give == 0)


async def main():
    cables = load_cables(cable_info)
    meter_url = f"http://{SocketApp(socket_info, None).my_ip}:{socket_info['server_port']}/meter"
    wishes = {}     # per cable what is still to charge and the end time, comes from the entry page
    async with ClientSession() as session:
        with Live(refresh_per_second=1) as live:
            while True:
                meter, *answers = await asyncio.gather(get_json(session, meter_url),
                                                       *(cable.read(session) for cable in cables),
                                                       return_exceptions=True)
                meter = None if isinstance(meter, Exception) else meter
                readings = {cable.key: None if isinstance(answer, Exception) else answer | {"max_amps": cable.max_amps}
                            for cable, answer in zip(cables, answers)}
                todo = plan(meter, readings, wishes, datetime.datetime.now(), charge_info)
                problem = ""
                if charge_info["control"]:
                    try:
                        await apply(session, cables, readings, todo)
                    except Exception as error:      # a cable that does not answer now is tried again next round
                        problem = f"Setting a cable failed: {error!r}"
                live.update(screen(meter, cables, readings, todo, problem))
                await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
