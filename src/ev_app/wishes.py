"""What was asked for a cable on the entry page (car, how much, ready by) and how far that is.
A wish lives as long as the car stays plugged in."""

import datetime
import json

STATE_FILE = "ev_state.json"    # next to data.pickle, so the wishes survive a restart
STOPPED_AFTER_S = 180           # a car that takes nothing for this long, while it may, has stopped by itself
TIMES = ("end", "idle_since")


def load():
    try:
        wishes = json.load(open(STATE_FILE))
    except (OSError, ValueError):
        return {}
    for wish in wishes.values():
        wish.update({key: datetime.datetime.fromisoformat(wish[key]) for key in TIMES if wish.get(key)})
    return wishes


def save(wishes):
    json.dump(wishes, open(STATE_FILE, "w"), default=str, indent=1)


def new_wish(session_kwh, entry=None, cars=None, info=None, now=None):
    """ entry of the page: {"car": name or None, "soc_now": %, "soc_target": %, "kwh": to add, "end": "hhmm"},
        all optional. Without entry: charge until the car stops, no end time """
    entry = entry or {}
    wish = {"car": entry.get("car"), "soc_now": entry.get("soc_now"), "soc_target": entry.get("soc_target"),
            "kwh": entry.get("kwh"), "end": None, "start_kwh": session_kwh, "done": False, "idle_since": None}
    if wish["car"]:
        wish["max_amps"] = cars[wish["car"]]["max_amps"]
    if wish["soc_now"] is not None:      # what the battery needs, plus what is lost on the way from the cable
        battery = cars[wish["car"]]["battery_kwh"]
        wish["kwh"] = max(wish["soc_target"] - wish["soc_now"], 0) / 100 * battery / info["efficiency"]
    if entry.get("end"):
        hour, minute = divmod(int(entry["end"]), 100)
        wish["end"] = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if wish["end"] <= now:
            wish["end"] += datetime.timedelta(days=1)
    return wish


def to_tell(wishes, cars, info):
    """ what the home control system is told: the estimated battery level in % of the car whose level was typed in
        (None when unknown, in steps of 5), and ready: 100 when a car is ready, 0 when not """
    battery = None
    for wish in wishes.values():
        if wish["soc_now"] is not None and battery is None:
            charged = (wish["kwh"] - wish.get("kwh_todo", wish["kwh"])) * info["efficiency"]
            level = wish["soc_now"] + charged / cars[wish["car"]]["battery_kwh"] * 100
            battery = wish["soc_target"] if wish["done"] else min(int(level // 5) * 5, 100)
    ready = any(wish["done"] or wish.get("stopped") for wish in wishes.values())
    return {"battery": battery, "ready": 100 if ready else 0}


def follow(wishes, readings, now):
    """ once per round: forget the cables that are unplugged, count down, notice a car that is ready.
        Returns what happened as texts, for the notifications """
    events = []
    for key, reading in readings.items():
        if reading is None:
            continue
        if not reading["plugged"]:
            wishes.pop(key, None)
            continue
        wish = wishes.setdefault(key, new_wish(reading["session_kwh"]))
        if wish["kwh"] is not None and not wish["done"]:
            wish["kwh_todo"] = wish["kwh"] - (reading["session_kwh"] - wish["start_kwh"])
            if wish["kwh_todo"] <= 0:
                wish["done"] = True
                events.append(f"{key}: charged what was asked")
        idle = not reading["charging"] and not reading["paused"]
        was_stopped = wish.get("stopped", False)
        wish["idle_since"] = (wish["idle_since"] or now) if idle else None
        wish["stopped"] = idle and (now - wish["idle_since"]).total_seconds() > STOPPED_AFTER_S
        if wish["stopped"] and not was_stopped:
            events.append(f"{key}: the car stopped charging by itself")
    return events
