"""what was asked on the entry page and how it is followed"""
import datetime

from conftest import plan
from src.ev_app.wishes import Wishes

CARS = {"Audi SQ6": {"battery_kwh": 94.9, "target": 80, "max_amps": 16}}
INFO = {"supply_amps": 32, "peak_floor_kw": 2.5, "margin_kw": 0.3, "contingency": 1.1, "efficiency": 0.9,
        "night_rate": False}
THINGS = {"Audi SQ6": {"ready": "audi_ready", "battery": "audi_battery"}, "": {"ready": "other_ready"}}
NOW = datetime.datetime(2026, 12, 1, 22, 0)
AUDI = {"car": "Audi SQ6", "soc_now": 37, "soc_target": 80}


def wishes_with(**entries):
    """ wishes as they are after the entries of the page, per cable """
    wishes = Wishes(CARS, INFO, THINGS)
    wishes.update({key: wishes.new(0.0, entry, NOW) for key, entry in entries.items()})
    return wishes


def reading(session_kwh=0.0, charging=True, plugged=True, paused=False, car=None):
    return {"plugged": plugged, "charging": charging, "paused": paused, "session_kwh": session_kwh,
            "amps_set": 10, "max_amps": 32, "kw": 6.9 if charging else 0.0, "car": car}


def test_battery_percent_becomes_kwh_from_the_cable():
    wishes = Wishes(CARS, INFO, THINGS)
    wish = wishes.new(3.0, AUDI | {"end": "0700"}, NOW)
    assert round(wish["kwh"], 1) == 45.3                        # 43% of 94.9 kWh, and 10% is lost on the way
    assert wish["end"] == datetime.datetime(2026, 12, 2, 7, 0)  # 07:00 is tomorrow
    assert wishes.new(0.0, {"car": None, "kwh": 12, "end": "2330"}, NOW)["end"] == NOW.replace(hour=23, minute=30)


def test_counting_down_until_what_was_asked_is_charged():
    wishes = wishes_with(a={"car": None, "kwh": 10})
    wishes["a"]["start_kwh"] = 3.0
    assert wishes.follow({"a": reading(session_kwh=7.0)}, NOW) == []
    assert wishes["a"]["kwh_todo"] == 6.0
    assert wishes.follow({"a": reading(session_kwh=13.0)}, NOW) == ["a: charged what was asked, 10.0 kWh"]
    result = plan({"kw": 2.0, "month_peak_kw": 8.0}, {"a": reading(session_kwh=13.0)}, wishes, NOW, INFO)["a"]
    assert (result["amps"], result["why"]) == (0, "charged what was asked")


def test_a_finished_charge_tells_the_average_current_and_the_month_peak():
    wishes = wishes_with(a={"car": None, "kwh": 6.9})
    wishes.follow({"a": reading()}, NOW, {"month_peak_kw": 4.28})
    wishes.follow({"a": reading(session_kwh=3.0)}, NOW + datetime.timedelta(seconds=30), {"month_peak_kw": 5.0})
    wishes["a"]["charge_s"] = 3540              # with the last round, which counts at most a minute: an hour
    assert wishes.follow({"a": reading(session_kwh=6.9)}, NOW + datetime.timedelta(hours=1), {"month_peak_kw": 5.08}) \
        == ["a: charged what was asked, 6.9 kWh at 10.0 A on average, month peak 4.28 → 5.08 kW"]
    assert (wishes["a"]["avg_amps"], wishes["a"]["peak_start"], wishes["a"]["peak_end"]) == (10.0, 4.28, 5.08)


def test_a_car_that_stops_by_itself_is_noticed_after_3_minutes():
    wishes = Wishes(CARS, INFO, THINGS)
    assert wishes.follow({"a": reading(charging=False)}, NOW) == []           # a plugged-in car gets a wish by itself
    assert wishes.follow({"a": reading(charging=False)}, NOW + datetime.timedelta(minutes=2)) == []
    later = NOW + datetime.timedelta(minutes=4)
    assert wishes.follow({"a": reading(charging=False)}, later) == ["a: the car stopped charging by itself, 0.0 kWh"]
    assert wishes.follow({"a": reading(charging=False)}, later) == []         # said once
    assert wishes.follow({"a": reading(plugged=False)}, later) == [] and wishes == {}     # unplugged: forgotten


def test_what_the_home_control_system_is_told_per_car():
    assert Wishes(CARS, INFO, THINGS).to_tell() == {"audi_ready": 0, "other_ready": 0}
    wishes = wishes_with(a=AUDI)
    assert wishes.to_tell()["audi_battery"] == 35                             # in steps of 5
    wishes.follow({"a": reading(session_kwh=21.1)}, NOW)                      # 19 kWh in the battery = 20%
    assert wishes.to_tell()["audi_battery"] == 55
    wishes.follow({"a": reading(session_kwh=46.0)}, NOW)                      # charged what was asked
    assert wishes.to_tell() == {"audi_ready": 100, "audi_battery": 80, "other_ready": 0}
    # a car that is plugged in without entry is the car of the cable; a cable without car: another car
    wishes = Wishes(CARS, INFO, THINGS)
    for when in (NOW, NOW + datetime.timedelta(minutes=4)):
        wishes.follow({"a": reading(charging=False), "b": reading(car="Audi SQ6")}, when)
    assert wishes.to_tell() == {"audi_ready": 0, "other_ready": 100}          # the other car stopped by itself
    assert (wishes["b"]["car"], wishes["b"]["max_amps"]) == ("Audi SQ6", 16)
    wishes.things = {"": {"ready": ""}}
    assert wishes.to_tell() == {}                                             # an empty name is not sent


def test_a_cable_gives_no_more_than_the_car_takes():
    quiet_house = {"kw": 1.0, "month_peak_kw": 25.0}
    assert plan(quiet_house, {"a": reading(charging=False)}, wishes_with(a=AUDI), NOW, INFO)["a"]["amps"] == 16
    assert plan(quiet_house, {"a": reading(charging=False)}, {}, NOW, INFO)["a"]["amps"] == 32       # unknown car


def test_one_car_on_two_cables_charges_on_one():
    result = plan({"kw": 2.0, "month_peak_kw": 8.0}, {"a": reading(), "b": reading()}, wishes_with(a=AUDI, b=AUDI),
                  NOW, INFO)
    assert result["a"]["amps"] > 0 and (result["b"]["amps"], result["b"]["why"]) == (0, "this car is on the other cable")


def test_wishes_survive_a_restart(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wishes_with(a=AUDI | {"end": "0700"}).save()
    again = Wishes(CARS, INFO, THINGS)
    again.load()
    assert again["a"]["end"] == datetime.datetime(2026, 12, 2, 7, 0) and round(again["a"]["kwh"], 1) == 45.3


def test_waiting_for_the_night_rate_is_the_setting_unless_the_page_says_start_now():
    wishes = Wishes(CARS, INFO | {"night_rate": True}, THINGS)
    assert wishes.new(0.0)["wait"] and not wishes.new(0.0, {"wait": False})["wait"]
    assert not Wishes(CARS, INFO, THINGS).new(0.0)["wait"]                    # a contract without night rate


def test_with_an_end_time_the_waiting_is_over_once_the_car_charges():
    wishes = wishes_with(a=AUDI | {"wait": True, "end": "0700"}, b=AUDI | {"wait": True})
    wishes.follow({"a": reading(charging=False, paused=True), "b": reading()}, NOW)
    assert wishes["a"]["wait"] and wishes["b"]["wait"]          # without end time: only in the night rate
    wishes.follow({"a": reading(), "b": reading()}, NOW)
    assert not wishes["a"]["wait"] and wishes["b"]["wait"]
