"""What was asked for a cable on the entry page (car, how much, ready by) and how far that is.
A wish lives as long as the car stays plugged in."""

import datetime
import json

STATE_FILE = "ev_state.json"    # next to data.pickle, so the wishes survive a restart
STOPPED_AFTER_S = 180           # a car that takes nothing for this long, while it may, has stopped by itself
TIMES = ("end", "idle_since")


class Wishes(dict):
    """ {cable key: wish}, a wish is what was asked for the car on that cable """

    def __init__(self, cars, info, things):
        super().__init__()
        self.cars, self.info, self.things = cars, info, things      # cars, charge_info and tell_things of the settings

    def load(self):
        try:
            self.update(json.load(open(STATE_FILE)))
        except (OSError, ValueError):
            return
        for wish in self.values():
            wish.update({key: datetime.datetime.fromisoformat(wish[key]) for key in TIMES if wish.get(key)})

    def save(self):
        json.dump(self, open(STATE_FILE, "w"), default=str, indent=1)

    def new(self, session_kwh, entry=None, now=None):
        """ entry of the page: {"car": name or None, "soc_now": %, "soc_target": %, "kwh": to add, "end": "hhmm",
            "wait": for the night rate}, all optional. Without entry: charge until the car stops, no end time """
        entry = entry or {}
        wish = {"car": entry.get("car"), "soc_now": entry.get("soc_now"), "soc_target": entry.get("soc_target"),
                "kwh": entry.get("kwh"), "end": None, "start_kwh": session_kwh, "done": False, "idle_since": None,
                "wait": entry.get("wait", self.info["night_rate"])}
        if wish["car"]:
            wish["max_amps"] = self.cars[wish["car"]]["max_amps"]
        if wish["soc_now"] is not None:      # what the battery needs, plus what is lost on the way from the cable
            battery = self.cars[wish["car"]]["battery_kwh"]
            wish["kwh"] = max(wish["soc_target"] - wish["soc_now"], 0) / 100 * battery / self.info["efficiency"]
        if entry.get("end"):
            hour, minute = divmod(int(entry["end"]), 100)
            wish["end"] = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if wish["end"] <= now:
                wish["end"] += datetime.timedelta(days=1)
        return wish

    def to_tell(self):
        """ what the home control system is told, as {thing: value}. Per car of tell_things (see the settings):
            ready: 100 when that car is ready, 0 when not or not plugged in,
            battery: the estimated battery level in %, in steps of 5, when the level was typed in """
        told = {}
        for car, names in self.things.items():
            mine = [wish for wish in self.values() if (wish["car"] or "") == car]
            if names.get("ready"):
                told[names["ready"]] = 100 if any(wish["done"] or wish.get("stopped") for wish in mine) else 0
            for wish in mine:
                if names.get("battery") and wish["soc_now"] is not None:
                    charged = (wish["kwh"] - wish.get("kwh_todo", wish["kwh"])) * self.info["efficiency"]
                    level = wish["soc_now"] + charged / self.cars[car]["battery_kwh"] * 100
                    told[names["battery"]] = wish["soc_target"] if wish["done"] else min(int(level // 5) * 5, 100)
        return told

    def follow(self, readings, now):
        """ once per round: forget the cables that are unplugged, count down, notice a car that is ready.
            A car that is plugged in without entry is taken as the car of the cable. Returns what happened as texts """
        events = []
        for key, reading in readings.items():
            if reading is None:
                continue
            if not reading["plugged"]:
                self.pop(key, None)
                continue
            wish = self.setdefault(key, self.new(reading["session_kwh"], {"car": reading.get("car")}))
            if wish["kwh"] is not None and not wish["done"]:
                wish["kwh_todo"] = wish["kwh"] - (reading["session_kwh"] - wish["start_kwh"])
                if wish["kwh_todo"] <= 0:
                    wish["done"] = True
                    events.append(f"{key}: charged what was asked")
            if wish["end"] and reading["charging"]:     # with an end time the waiting is over once the car charges
                wish["wait"] = False
            idle = not reading["charging"] and not reading["paused"]
            was_stopped = wish.get("stopped", False)
            wish["idle_since"] = (wish["idle_since"] or now) if idle else None
            wish["stopped"] = idle and (now - wish["idle_since"]).total_seconds() > STOPPED_AFTER_S
            if wish["stopped"] and not was_stopped:
                events.append(f"{key}: the car stopped charging by itself")
        return events
