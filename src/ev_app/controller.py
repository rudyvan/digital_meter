"""The charge controller: how many ampere each cable gets.

Rule: a car that is plugged in always gets the minimum of 6 A, and more as long as the house, cables included,
stays under the quarter-hour peak of the month. A cable with an end time gets what it needs to be ready at that
time, also when that goes over the peak. A car that waits for the night rate gets nothing in the day rate, unless
its end time can not wait any longer.
All cables are taken as 3 phases of 230 V, a car that uses fewer phases simply takes less than it is given."""

import asyncio
import datetime
import logging
import math
from logging.handlers import TimedRotatingFileHandler

from aiohttp import ClientSession
from rich.console import Group
from rich.live import Live
from rich.table import Table

from ..app.my_socket import SocketApp
from .cables import Cable
from .page import Page
from .wishes import Wishes


log = logging.getLogger("ev")       # the log of the charge controller, log_ev.log, see run()


class NoLog:
    def add(self, *args, **kwargs):
        pass


class ChargeController(Page):
    """ reads the meter and the charge cables, gives each cable its current and serves the entry and status page """

    min_amps = 6        # the least a car accepts
    round_s = 5         # how often the cables are read and set
    silence_s = 60      # a meter that is silent for less than this (a restart) changes nothing on the cables
    columns = {"state": "State", "paused": "Paused", "amps_set": "Set A", "kw": "kW", "session_kwh": "Session kWh"}

    def __init__(self, cable_info, charge_info, cars, tell_things, socket_info):
        self.info, self.cars, self.socket_info = charge_info, cars, socket_info
        self.cables = Cable.load(cable_info)
        self.wishes = Wishes(cars, charge_info, tell_things)    # per cable what was asked on the entry page
        self.home, self.told = SocketApp(socket_info, NoLog()), {}
        self.meter_url = f"http://{self.home.my_ip}:{socket_info.get('server_port')}/meter"
        self.readings, self.status, self.events, self.why = {}, {}, [], {}
        self.heard = datetime.datetime.now()    # when the meter gave values last
        self.poke = asyncio.Event()     # set by the page, so that an entry shows without waiting for the next round

    @staticmethod
    def kw(amps):
        return amps * 3 * 230 / 1000

    @staticmethod
    def amps(kilowatt):
        return kilowatt * 1000 / (3 * 230)

    def plan(self, meter, readings, now):
        """ meter:    {"kw": net power of the house now, "month_peak_kw": .., "night": night rate now} or None
                      when the meter gives no values
            readings: {cable key: reading of the cable, see cables.py, or None when the cable gives no answer}
            returns   {cable key: {"amps": to set, 0 is pause, "kw": .., "ready": datetime or None, "why": text}}
            It works with self.wishes (see wishes.py) and self.info (charge_info of the settings);
            the cables are served in the order of readings """
        wishes, info, kw, amps = self.wishes, self.info, self.kw, self.amps
        result = {key: {"amps": 0, "kw": 0.0, "ready": None, "why": "not plugged in" if reading else "no answer"}
                  for key, reading in readings.items()}
        cables, cars = [], []
        for key, reading in readings.items():
            wish = wishes.get(key, {})
            if not reading or not reading["plugged"]:
                continue
            if wish.get("done"):
                result[key]["why"] = "charged what was asked"
            elif wish.get("car") in cars:
                result[key]["why"] = "this car is on the other cable"
            else:
                cables.append(key)
                cars += [wish["car"]] if wish.get("car") else []
        # 1. what an end time asks for, a cable gives no more than the car takes
        need, most = {}, {}
        for key in list(cables):
            wish = wishes.get(key, {})
            most[key] = min(readings[key]["max_amps"], wish.get("max_amps") or readings[key]["max_amps"])
            if wish.get("end"):
                hours = (wish["end"] - now).total_seconds() / 3600
                todo = wish.get("kwh_todo")
                full = todo is None or hours <= 0       # nothing to calculate with: as fast as the cable can
                need[key] = most[key] if full else \
                    max(self.min_amps, math.ceil(amps(todo * info["contingency"] / hours)))
            # the night rate is waited for as long as the end time allows it
            if wish.get("wait") and meter and not meter["night"] and need.get(key, 0) < most[key]:
                result[key]["why"] = "waiting for the night rate"
                cables.remove(key)
                need.pop(key, None)
        # 2. what fits under the peak
        room = 0.0
        if meter:
            cable_kw = sum(r["kw"] if r["kw"] is not None else kw(r["amps_set"]) * r["charging"]
                           for r in readings.values() if r)
            limit = max(meter["month_peak_kw"], info["peak_floor_kw"]) - info["margin_kw"]
            room = max(0.0, amps(limit - (meter["kw"] - cable_kw)))
        # 3. divide: first what the end times need, then the room under the peak in equal parts, never less than 6 A
        left = info["supply_amps"]
        for key in cables:
            share = math.floor(max(room - sum(need.values()), 0) / len(cables))
            give = min(max(need.get(key, 0) + share, self.min_amps), most[key], left)
            if give < self.min_amps:
                result[key]["why"] = "the other cable uses the supply"
                continue
            left -= give
            if give <= math.floor(room / len(cables)):
                why = "under the peak"
            elif key in need:
                why = "end time goes first"
            else:
                why = "the minimum, over the peak" if meter else "the minimum, no values from the meter"
            result[key].update(amps=give, kw=kw(give), why=why)
            todo = wishes.get(key, {}).get("kwh_todo")
            if todo is not None:
                hours = todo / kw(give) * info["contingency"]
                result[key]["ready"] = now + datetime.timedelta(hours=hours)
        return result

    async def read(self, session):
        """ the values of the meter (None without answer) and the reading of every cable (None without answer) """
        meter, *answers = await asyncio.gather(Cable.get_json(session, self.meter_url),
                                               *(cable.read(session) for cable in self.cables),
                                               return_exceptions=True)
        readings = {cable.key: None if isinstance(answer, Exception) else
                    answer | {"max_amps": cable.max_amps, "car": cable.car}
                    for cable, answer in zip(self.cables, answers)}
        return (None if isinstance(meter, Exception) else meter), readings

    async def apply(self, session, readings, todo):
        for cable in self.cables:
            reading, give = readings[cable.key], todo[cable.key]["amps"]
            if reading and reading["plugged"]:
                if give and give != reading["amps_set"]:
                    log.info(f"{cable.key}: set {give} A")
                    await cable.set_amps(session, give)
                if reading["paused"] != (give == 0):
                    log.info(f"{cable.key}: {'pause' if give == 0 else 'resume'}")
                    await cable.pause(session, give == 0)

    async def tell(self):
        """ send what changed to the home control system, the same way the meter application sends its values """
        for thing, value in self.wishes.to_tell().items():
            if self.told.get(thing) != value:
                self.told[thing] = value
                log.info(f"told the home control system: {thing} = {value}")
                await self.home.send_ws([{"type": "th", "cmd": "set", "th": thing, "val": value}],
                                        self.socket_info["ws_ip"])

    @staticmethod
    def show(value):
        if isinstance(value, bool):
            return "yes" if value else "no"
        if isinstance(value, datetime.datetime):
            return value.strftime("%a %H:%M")
        return "-" if value is None else f"{value:.2f}" if isinstance(value, float) else str(value)

    def screen(self, meter, readings, todo, problem):
        table = Table("Cable", *self.columns.values(), "Plan A", "Plan kW", "Ready", "Why",
                      title="Charge cables" + ("" if self.info["control"] else "  (only showing, nothing is set)"))
        for cable in self.cables:
            reading, want = readings[cable.key], todo[cable.key]
            now = [self.show(reading[key]) for key in self.columns] if reading else \
                ["no answer"] + [""] * (len(self.columns) - 1)
            table.add_row(cable.name, *now, *(self.show(want[key]) for key in ("amps", "kw", "ready", "why")))
        house = f"House {meter['kw']:.2f} kW, quarter so far {meter['quarter_kw']:.2f} kW, " \
                f"month peak {meter['month_peak_kw']:.2f} kW" if meter else "No values from the meter"
        return Group(table, house, problem + "\n".join(self.events))

    async def main_loop(self):
        self.wishes.load()
        await self.page_start()
        async with ClientSession() as session:
            with Live(refresh_per_second=1) as live:
                while True:
                    meter, readings = await self.read(session)
                    now = datetime.datetime.now()
                    if events := self.wishes.follow(readings, now, meter):
                        self.events = (self.events + [f"{now:%a %H:%M} {event}" for event in events])[-5:]
                        self.wishes.save()
                        log.info("; ".join(events))
                    if meter:       # the answers of the home control system arrive at the meter application
                        await self.tell()
                    todo = self.plan(meter, readings, now)
                    for key, want in todo.items():      # the log gets every change of reason, not every ampere
                        if self.why.get(key) != want["why"]:
                            self.why[key] = want["why"]
                            log.info(f"{key}: {want['why']}" + (f", {want['amps']} A" if want["amps"] else ""))
                    problem = ""
                    self.heard = now if meter else self.heard
                    restart = not meter and (now - self.heard).total_seconds() < self.silence_s     # a short silence
                    if self.info["control"] and not restart:
                        try:
                            await self.apply(session, readings, todo)
                        except Exception as error:      # a cable that does not answer now is tried again next round
                            problem = f"Setting a cable failed: {error!r}\n"
                            log.error(problem.strip())
                    live.update(self.screen(meter, readings, todo, problem))
                    self.readings = readings
                    self.status = {"now": now, "control": self.info["control"], "meter": meter, "cars": self.cars,
                                   "night_rate": self.info["night_rate"],
                                   "events": self.events,
                                   "cables": [{"key": cable.key, "name": cable.name, "reading": readings[cable.key],
                                               "plan": todo[cable.key], "wish": self.wishes.get(cable.key)}
                                              for cable in self.cables]}
                    try:
                        await asyncio.wait_for(self.poke.wait(), timeout=self.round_s)
                    except TimeoutError:
                        pass
                    self.poke.clear()

    def run(self):
        handler = TimedRotatingFileHandler("log_ev.log", when="midnight", backupCount=30)   # a file per day, 30 are kept
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.info(f"charge controller starts, {'sets the cables' if self.info['control'] else 'only showing'}")
        asyncio.run(self.main_loop())
