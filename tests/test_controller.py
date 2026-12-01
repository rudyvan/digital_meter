"""how the charge controller divides the power"""
import datetime

from conftest import plan
from src.ev_app.controller import ChargeController

kw = ChargeController.kw

INFO = {"supply_amps": 32, "peak_floor_kw": 2.5, "margin_kw": 0.3, "contingency": 1.1}
NOW = datetime.datetime(2026, 12, 1, 22, 0)


def cable(max_amps=32, charging_at=0, measured=True, plugged=True):
    return {"plugged": plugged, "charging": charging_at > 0, "amps_set": charging_at or 10, "max_amps": max_amps,
            "kw": kw(charging_at) if measured else None}


def meter(house_kw, month_peak_kw=8.0, night=True):
    return {"kw": house_kw, "month_peak_kw": month_peak_kw, "night": night}


def test_stays_under_the_month_peak():
    # 8 kW peak, 0.3 margin, house takes 2 kW: 5.7 kW is left, that is 8 A
    assert plan(meter(2.0), {"a": cable()}, {}, NOW, INFO)["a"]["amps"] == 8
    # the car charges at 8 A already (the meter shows house + car): nothing changes
    assert plan(meter(2.0 + kw(8)), {"a": cable(charging_at=8)}, {}, NOW, INFO)["a"]["amps"] == 8
    # the same for a cable that does not measure its power
    assert plan(meter(2.0 + kw(8)), {"a": cable(charging_at=8, measured=False)}, {}, NOW, INFO)["a"]["amps"] == 8


def test_a_car_always_gets_the_minimum_of_6_ampere():
    result = plan(meter(4.0), {"a": cable()}, {}, NOW, INFO)["a"]           # 3.7 kW is left, 6 A needs 4.1 kW
    assert (result["amps"], result["why"]) == (6, "the minimum, over the peak")


def test_low_month_peak_at_the_start_of_a_month_uses_the_floor():
    assert plan(meter(0.5, month_peak_kw=1.0), {"a": cable()}, {}, NOW, INFO)["a"]["amps"] == 6
    assert plan(meter(0.5, month_peak_kw=1.0), {"a": cable()}, {}, NOW, INFO | {"peak_floor_kw": 6.0})["a"]["amps"] == 7


def test_end_time_goes_before_the_peak():
    wishes = {"a": {"kwh_todo": 40.0, "end": NOW + datetime.timedelta(hours=4)}}
    result = plan(meter(4.0), {"a": cable()}, wishes, NOW, INFO)["a"]       # under the peak it would be 6 A
    assert (result["amps"], result["why"]) == (16, "end time goes first")   # 40 kWh x 1.1 in 4 h = 11 kW = 16 A
    assert result["ready"] == NOW + datetime.timedelta(hours=40 / kw(16) * 1.1)
    # with enough room under the peak the car simply gets more and is ready earlier
    result = plan(meter(1.0, month_peak_kw=20.0), {"a": cable()}, wishes, NOW, INFO)["a"]
    assert (result["amps"], result["why"]) == (27, "under the peak")           # 18.7 kW left
    # an end time without a known amount: as fast as the cable can
    assert plan(meter(4.0), {"a": cable(16)}, {"a": {"kwh_todo": None, "end": NOW}}, NOW, INFO)["a"]["amps"] == 16


def test_duration_is_shown_without_end_time_too():
    result = plan(meter(2.0), {"a": cable()}, {"a": {"kwh_todo": 10.0, "end": None}}, NOW, INFO)["a"]
    assert result["ready"] == NOW + datetime.timedelta(hours=10 / kw(8) * 1.1)


def test_two_cables_share_the_room_and_the_supply():
    two = {"nrg": cable(32), "shelly": cable(16)}
    result = plan(meter(1.0, month_peak_kw=15.0), two, {}, NOW, INFO)       # 13.7 kW left = 19.8 A
    assert (result["nrg"]["amps"], result["shelly"]["amps"]) == (9, 9)
    full = {key: {"kwh_todo": None, "end": NOW} for key in two}             # both as fast as possible
    result = plan(meter(1.0), two, full, NOW, INFO)
    assert (result["nrg"]["amps"], result["shelly"]["amps"]) == (32, 0)     # the supply is 32 A
    assert result["shelly"]["why"] == "the other cable uses the supply"


def test_no_meter_values_and_cables_that_are_not_there():
    readings = {"a": cable(), "b": None, "c": cable(plugged=False)}
    result = plan(None, readings, {}, NOW, INFO)
    assert [result[key]["why"] for key in "abc"] == ["the minimum, no values from the meter", "no answer", "not plugged in"]
    assert result["a"]["amps"] == 6
    assert plan(None, readings, {"a": {"kwh_todo": None, "end": NOW}}, NOW, INFO)["a"]["amps"] == 32


def test_a_car_that_waits_for_the_night_rate_gets_nothing_in_the_day_rate():
    wishes = {"a": {"wait": True}}
    result = plan(meter(2.0, night=False), {"a": cable(), "b": cable()}, wishes, NOW, INFO)
    assert (result["a"]["amps"], result["a"]["why"]) == (0, "waiting for the night rate")
    assert result["b"]["amps"] == 8                                         # the other cable gets all the room
    assert plan(meter(2.0, night=True), {"a": cable()}, wishes, NOW, INFO)["a"]["amps"] == 8
    assert plan(meter(2.0, night=False), {"a": cable()}, {"a": {"wait": False}}, NOW, INFO)["a"]["amps"] == 8
    assert plan(None, {"a": cable()}, wishes, NOW, INFO)["a"]["amps"] == 6  # no meter values: not known, so charge


def test_an_end_time_that_can_not_wait_any_longer_starts_in_the_day_rate():
    day = meter(2.0, night=False)
    wishes = {"a": {"wait": True, "kwh_todo": 40.0, "end": NOW + datetime.timedelta(hours=9), "max_amps": 16}}
    assert plan(day, {"a": cable()}, wishes, NOW, INFO)["a"]["why"] == "waiting for the night rate"
    wishes["a"]["end"] = NOW + datetime.timedelta(hours=4)                  # 40 kWh x 1.1 in 4 h = 16 A, all the car takes
    result = plan(day, {"a": cable()}, wishes, NOW, INFO)["a"]
    assert (result["amps"], result["why"]) == (16, "end time goes first")
