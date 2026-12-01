"""what was asked on the entry page and how it is followed"""
import datetime

from src.ev_app.controller import plan
from src.ev_app.wishes import follow, new_wish, to_tell

CARS = {"Audi SQ6": {"battery_kwh": 94.9, "target": 80, "max_amps": 16}}
INFO = {"supply_amps": 32, "peak_floor_kw": 2.5, "margin_kw": 0.3, "contingency": 1.1, "efficiency": 0.9}
NOW = datetime.datetime(2026, 12, 1, 22, 0)


def reading(session_kwh=0.0, charging=True, plugged=True, paused=False):
    return {"plugged": plugged, "charging": charging, "paused": paused, "session_kwh": session_kwh,
            "amps_set": 10, "max_amps": 32, "kw": 6.9 if charging else 0.0}


def test_battery_percent_becomes_kwh_from_the_cable():
    wish = new_wish(3.0, {"car": "Audi SQ6", "soc_now": 37, "soc_target": 80, "end": "0700"}, CARS, INFO, NOW)
    assert round(wish["kwh"], 1) == 45.3                        # 43% of 94.9 kWh, and 10% is lost on the way
    assert wish["end"] == datetime.datetime(2026, 12, 2, 7, 0)  # 07:00 is tomorrow
    assert new_wish(0.0, {"car": None, "kwh": 12, "end": "2330"}, CARS, INFO, NOW)["end"] == NOW.replace(hour=23, minute=30)


def test_counting_down_until_what_was_asked_is_charged():
    wishes = {"a": new_wish(3.0, {"car": None, "kwh": 10}, CARS, INFO, NOW)}
    assert follow(wishes, {"a": reading(session_kwh=7.0)}, NOW) == []
    assert wishes["a"]["kwh_todo"] == 6.0
    assert follow(wishes, {"a": reading(session_kwh=13.0)}, NOW) == ["a: charged what was asked"]
    result = plan({"kw": 2.0, "month_peak_kw": 8.0}, {"a": reading(session_kwh=13.0)}, wishes, NOW, INFO)["a"]
    assert (result["amps"], result["why"]) == (0, "charged what was asked")


def test_a_car_that_stops_by_itself_is_noticed_after_3_minutes():
    wishes = {}
    assert follow(wishes, {"a": reading(charging=False)}, NOW) == []          # a plugged-in car gets a wish by itself
    assert follow(wishes, {"a": reading(charging=False)}, NOW + datetime.timedelta(minutes=2)) == []
    later = NOW + datetime.timedelta(minutes=4)
    assert follow(wishes, {"a": reading(charging=False)}, later) == ["a: the car stopped charging by itself"]
    assert follow(wishes, {"a": reading(charging=False)}, later) == []        # said once
    assert follow(wishes, {"a": reading(plugged=False)}, later) == [] and wishes == {}    # unplugged: forgotten


def test_what_the_home_control_system_is_told_per_car():
    things = {"Audi SQ6": {"ready": "audi_ready", "battery": "audi_battery"}, "": {"ready": "other_ready"}}
    assert to_tell({}, CARS, INFO, things) == {"audi_ready": 0, "other_ready": 0}
    wishes = {"a": new_wish(0.0, {"car": "Audi SQ6", "soc_now": 37, "soc_target": 80}, CARS, INFO, NOW)}
    assert to_tell(wishes, CARS, INFO, things)["audi_battery"] == 35              # in steps of 5
    follow(wishes, {"a": reading(session_kwh=21.1)}, NOW)                         # 19 kWh in the battery = 20%
    assert to_tell(wishes, CARS, INFO, things)["audi_battery"] == 55
    follow(wishes, {"a": reading(session_kwh=46.0)}, NOW)                         # charged what was asked
    assert to_tell(wishes, CARS, INFO, things) == {"audi_ready": 100, "audi_battery": 80, "other_ready": 0}
    # a car that is plugged in without entry is the car of the cable, here a cable without car: another car
    wishes = {}
    follow(wishes, {"a": reading(charging=False), "b": reading() | {"car": "Audi SQ6"}}, NOW, CARS)
    follow(wishes, {"a": reading(charging=False), "b": reading() | {"car": "Audi SQ6"}},
           NOW + datetime.timedelta(minutes=4), CARS)
    assert to_tell(wishes, CARS, INFO, things) == {"audi_ready": 0, "other_ready": 100}   # the other car stopped
    assert (wishes["b"]["car"], wishes["b"]["max_amps"]) == ("Audi SQ6", 16)
    assert to_tell(wishes, CARS, INFO, {"": {"ready": ""}}) == {}                 # an empty name is not sent


def test_a_cable_gives_no_more_than_the_car_takes():
    wishes = {"a": new_wish(0.0, {"car": "Audi SQ6", "soc_now": 50, "soc_target": 80}, CARS, INFO, NOW)}
    quiet_house = {"kw": 1.0, "month_peak_kw": 25.0}
    assert plan(quiet_house, {"a": reading(charging=False)}, wishes, NOW, INFO)["a"]["amps"] == 16
    assert plan(quiet_house, {"a": reading(charging=False)}, {}, NOW, INFO)["a"]["amps"] == 32       # unknown car


def test_one_car_on_two_cables_charges_on_one():
    wishes = {key: new_wish(0.0, {"car": "Audi SQ6", "soc_now": 50, "soc_target": 80}, CARS, INFO, NOW) for key in "ab"}
    result = plan({"kw": 2.0, "month_peak_kw": 8.0}, {"a": reading(), "b": reading()}, wishes, NOW, INFO)
    assert result["a"]["amps"] > 0 and (result["b"]["amps"], result["b"]["why"]) == (0, "this car is on the other cable")
