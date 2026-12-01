#!/usr/bin/python3
# The charge controller: reads the meter and the charge cables and gives each cable its current.
# It serves the entry and status page as well. Start with:  python -m src.ev   (the ev session of scripts/sessions.sh)

import asyncio
import datetime
import json
import os

from aiohttp import ClientSession, web
from rich.console import Group
from rich.live import Live
from rich.table import Table
from rich.traceback import install

from .settings import cable_info, cars, charge_info, socket_info, tell_things
from .app.my_socket import SocketApp
from .ev_app.cables import get_json, load_cables
from .ev_app.controller import plan
from .ev_app.wishes import follow, load, new_wish, save, to_tell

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


class NoLog:
    def add(self, *args, **kwargs):
        pass


async def tell(home, told, wishes):
    """ send what changed to the home control system, the same way the meter application sends its values """
    for thing, value in to_tell(wishes, cars, charge_info, tell_things).items():
        if told.get(thing) != value:
            told[thing] = value
            await home.send_ws([{"type": "th", "cmd": "set", "th": thing, "val": value}], socket_info["ws_ip"])


async def page(request):
    return web.FileResponse(os.path.join(os.path.dirname(__file__), "ev_app", "page.html"))


async def status(request):
    return web.json_response(request.app["status"], dumps=lambda data: json.dumps(data, default=str))


async def wish(request):
    """ the entry of the page for one cable: {"cable": key, "clear": true} or what new_wish takes """
    app, entry = request.app, await request.json()
    reading = app["readings"].get(entry["cable"])
    if not reading or not reading["plugged"]:
        return web.json_response({"error": "plug the car in first"}, status=409)
    app["wishes"][entry["cable"]] = new_wish(reading["session_kwh"],
                                             {"car": reading["car"]} if entry.get("clear") else entry,
                                             cars, charge_info, datetime.datetime.now())
    save(app["wishes"])
    app["poke"].set()       # do not wait for the next round to show the result
    return web.json_response({})


async def main():
    cables = load_cables(cable_info)
    meter_url = f"http://{SocketApp(socket_info, None).my_ip}:{socket_info['server_port']}/meter"
    wishes = load()     # per cable what was asked on the entry page
    home, told = SocketApp(socket_info, NoLog()), {}
    app = web.Application()
    app.update(wishes=wishes, readings={}, status={}, events=[], poke=asyncio.Event())
    # every other address gives the page too: the app on the wall display opens it with an address of its own
    app.add_routes([web.get("/status", status), web.post("/wish", wish), web.get("/{anything:.*}", page)])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, port=charge_info["page_port"]).start()
    async with ClientSession() as session:
        with Live(refresh_per_second=1) as live:
            while True:
                meter, *answers = await asyncio.gather(get_json(session, meter_url),
                                                       *(cable.read(session) for cable in cables),
                                                       return_exceptions=True)
                meter = None if isinstance(meter, Exception) else meter
                readings = {cable.key: None if isinstance(answer, Exception) else answer | {"max_amps": cable.max_amps, "car": cable.car}
                            for cable, answer in zip(cables, answers)}
                now = datetime.datetime.now()
                if events := follow(wishes, readings, now, cars):
                    app["events"] = (app["events"] + [f"{now:%a %H:%M} {event}" for event in events])[-5:]
                    save(wishes)
                await tell(home, told, wishes)
                todo = plan(meter, readings, wishes, now, charge_info)
                problem = ""
                if charge_info["control"]:
                    try:
                        await apply(session, cables, readings, todo)
                    except Exception as error:      # a cable that does not answer now is tried again next round
                        problem = f"Setting a cable failed: {error!r}"
                live.update(screen(meter, cables, readings, todo, problem + "\n".join(app["events"])))
                app["readings"] = readings
                app["status"] = {"now": now, "control": charge_info["control"], "meter": meter, "cars": cars,
                                 "events": app["events"],
                                 "cables": [{"key": cable.key, "name": cable.name, "reading": readings[cable.key],
                                             "plan": todo[cable.key], "wish": wishes.get(cable.key)}
                                            for cable in cables]}
                try:
                    await asyncio.wait_for(app["poke"].wait(), timeout=5)
                except TimeoutError:
                    pass
                app["poke"].clear()


if __name__ == "__main__":
    asyncio.run(main())
