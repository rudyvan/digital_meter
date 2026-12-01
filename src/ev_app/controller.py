"""The charge controller: how many ampere each cable gets.

Rule: the house, cables included, stays under the quarter-hour peak of the month. A cable with an end time gets
what it needs to be ready at that time, also when that goes over the peak.
All cables are taken as 3 phases of 230 V, a car that uses fewer phases simply takes less than it is given."""

import datetime
import math

MIN_AMPS = 6            # the least a car accepts, below that a cable is paused


def kw(amps):
    return amps * 3 * 230 / 1000


def amps(kilowatt):
    return kilowatt * 1000 / (3 * 230)


def plan(meter, readings, wishes, now, info):
    """ meter:    {"kw": net power of the house now, "month_peak_kw": ..} or None when the meter gives no values
        readings: {cable key: reading of the cable, see cables.py, or None when the cable gives no answer}
        wishes:   {cable key: {"kwh_todo": still to charge or None for 'until the car stops', "end": datetime or None}}
        returns   {cable key: {"amps": to set, 0 is pause, "kw": .., "ready": datetime or None, "why": text}}
        info:     charge_info of the settings; the cables are served in the order of readings """
    cables = [key for key, reading in readings.items() if reading and reading["plugged"]]
    result = {key: {"amps": 0, "kw": 0.0, "ready": None, "why": "not plugged in" if reading else "no answer"}
              for key, reading in readings.items()}
    # 1. what an end time asks for
    need = {}
    for key in cables:
        wish = wishes.get(key, {})
        if wish.get("end"):
            hours = (wish["end"] - now).total_seconds() / 3600
            todo = wish.get("kwh_todo")
            full = todo is None or hours <= 0       # nothing to calculate with: as fast as the cable can
            need[key] = readings[key]["max_amps"] if full else \
                max(MIN_AMPS, math.ceil(amps(todo * info["contingency"] / hours)))
    # 2. what fits under the peak
    room = 0.0
    if meter:
        cable_kw = sum(r["kw"] if r["kw"] is not None else kw(r["amps_set"]) * r["charging"]
                       for r in readings.values() if r)
        limit = max(meter["month_peak_kw"], info["peak_floor_kw"]) - info["margin_kw"]
        room = max(0.0, amps(limit - (meter["kw"] - cable_kw)))
    # 3. divide: first what the end times need, then the room under the peak in equal parts
    left = info["supply_amps"]
    for key in cables:
        share = math.floor(max(room - sum(need.values()), 0) / len(cables))
        give = min(need.get(key, 0) + share, readings[key]["max_amps"], left)
        if give < MIN_AMPS:
            result[key]["why"] = "no room under the peak" if meter else "no values from the meter"
            continue
        left -= give
        over = give > math.floor(room / len(cables))
        result[key].update(amps=give, kw=kw(give), why="end time goes first" if over else "under the peak")
        todo = wishes.get(key, {}).get("kwh_todo")
        if todo is not None:
            hours = todo / kw(give) * info["contingency"]
            result[key]["ready"] = now + datetime.timedelta(hours=hours)
    return result
