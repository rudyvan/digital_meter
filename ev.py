#!/usr/bin/python3
# Shows what the charge cables are doing. The charge controller comes on top of this.

import asyncio

from aiohttp import ClientSession
from rich.live import Live
from rich.table import Table
from rich.traceback import install

from config import cable_info
from src.ev_app.cables import load_cables

install(width=180, extra_lines=10, show_locals=False)

COLUMNS = {"state": "State", "plugged": "Plugged", "charging": "Charging", "paused": "Paused",
           "amps_set": "Set A", "kw": "kW", "session_kwh": "Session kWh"}


def show(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "-" if value is None else f"{value:.2f}" if isinstance(value, float) else str(value)


def cable_table(cables, readings):
    table = Table("Cable", *COLUMNS.values(), title="Charge cables")
    for cable, reading in zip(cables, readings):
        if isinstance(reading, Exception):
            table.add_row(cable.name, f"no answer: {type(reading).__name__}")
        else:
            table.add_row(cable.name, *(show(reading[key]) for key in COLUMNS))
    return table


async def main():
    cables = load_cables(cable_info)
    async with ClientSession() as session:
        with Live(refresh_per_second=1) as live:
            while True:
                readings = await asyncio.gather(*(cable.read(session) for cable in cables), return_exceptions=True)
                live.update(cable_table(cables, readings))
                await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
