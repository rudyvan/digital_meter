"""what the cable drivers make of the answers of the two cables"""
import asyncio

from src.ev_app.cables import load_cables

INFO = {"main": {"type": "nrgkick", "name": "NRGkick", "ip": "nrgkick.test", "max_amps": 32},
        "shelly": {"type": "shelly", "name": "Shelly", "ip": "shelly.test", "max_amps": 16}}


def read(cable, answers):
    async def get(session, path):
        return answers[path]
    cable.get = get
    return asyncio.run(cable.read(None))


def test_nrgkick_charging():
    answers = {"control": {"current_set": 16.0, "charge_pause": 0, "energy_limit": 0, "phase_count": 3},
               "values": {"energy": {"charged_energy": 12500},
                          "powerflow": {"total_active_power": 11040.0},
                          "general": {"status": "CHARGING"}}}
    assert read(load_cables(INFO)[0], answers) == {
        "state": "charging", "plugged": True, "charging": True, "paused": False,
        "amps_set": 16.0, "kw": 11.04, "session_kwh": 12.5}


def shelly_answer(state, start, amps, kwh):
    values = {"start_charging": start, "work_state": state, "current_limit": amps, "energy_charge": kwh}
    return {"rpc/Shelly.GetComponents?dynamic_only=true": {"components": [
        {"key": role, "status": {"value": value}, "attrs": {"owner": "service:0", "role": role}}
        for role, value in values.items()]}}


def test_shelly_not_plugged_and_charging():
    shelly = load_cables(INFO)[1]
    assert read(shelly, shelly_answer("charger_free", False, 10, 0)) == {
        "state": "free", "plugged": False, "charging": False, "paused": True,
        "amps_set": 10, "kw": None, "session_kwh": 0}
    reading = read(shelly, shelly_answer("charger_charging", True, 16, 3.2))
    assert (reading["plugged"], reading["charging"], reading["paused"]) == (True, True, False)


def test_set_amps_stays_between_6_and_the_cable_maximum():
    asked = []

    async def get(session, path):
        asked.append(path)
    for cable in load_cables(INFO):
        cable.get = get
        for amps in (3, 12, 40):
            asyncio.run(cable.set_amps(None, amps))
    assert asked[:3] == ["control?current_set=6", "control?current_set=12", "control?current_set=32"]
    assert [path.rsplit("=", 1)[1] for path in asked[3:]] == ["6", "12", "16"]
