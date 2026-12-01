#!/usr/bin/python3

"""This is the configuration file for the digital meter project, please customize to your situation."""

# Change your serial port here:
serial_port = '/dev/ttyUSB0'

socket_info = {
    # make this empty if you don't have a remote socket server to connect to
    "remote_ips":  ["192.168.15.130", "192.168.15.65", "192.168.40.10"],  # hosts able to give instructions to the meter
    "server_port": 8081,               # port for the digital meter server
    "ws_ip": "192.168.15.65",          # destination ip for meter data
    "dest_port": 8081,                 # destination port for meter data and notifications
    "update_freq": 30,                 # update frequency in seconds
    "ws_url": "ws://{ip}:{port}/ws"}   # websocket url


# the charge cables, both on the same 32 A supply
cable_info = {
    # NRGkick: ensure the local api is enabled with the json variant (not modbus)
    # car: the car that normally charges on the cable, another car is chosen on the entry page.
    # Without car a cable starts as "other car". Two cables with the same car do not charge together.
    "cable_main":   {"type": "nrgkick", "name": "NRGKick Main 22kW", "ip": "192.168.15.39", "max_amps": 32,
                     "car": "Audi SQ6"},
    "cable_shelly": {"type": "shelly",  "name": "Shelly 11kW",       "ip": "192.168.10.47", "max_amps": 16},
}

# how the charge controller (ev session) divides the power, see README
charge_info = {
    "control": True,         # False: only show what would be set, True: set current and pause on the cables
    "night_rate": True,      # True: a car waits for the night rate unless "start now" is chosen on the entry page
    "supply_amps": 32,       # what all cables together may take
    "peak_floor_kw": 2.5,    # the month peak counts from this level, so charging may fill up to it
    "margin_kw": 0.3,        # stay this much under the month peak
    "contingency": 1.1,      # durations are shown, and end times planned, this much longer
    "efficiency": 0.9,       # part of what the cable gives that ends up in the battery
    "page_port": 8082,       # the entry and status page: http://<this machine>:8082
}

# the cars that can be chosen on the entry page, other cars are entered with the kWh to add
cars = {
    # usable battery (100 kWh gross), the charge target set in the car, what its on-board charger takes (11 kW)
    "Audi SQ6": {"battery_kwh": 94.9, "target": 80, "max_amps": 16},
}

# client specific mapping for web_socket communications purposes
ths_map = {
    "electricity_mains^fluvius_night": "kW_night",
    "electricity_mains^fluvius_night^sensor": "kW_plus",
    "electricity_mains^fluvius_night^minus_meter": "kwH_night_min",
    "electricity_mains^fluvius_night^plus_meter": "kwH_night_plus",
    "electricity_mains^fluvius_day": "kW_day",
    "electricity_mains^fluvius_day^sensor": "kW_plus",
    "electricity_mains^fluvius_day^minus_meter": "kwH_day_min",
    "electricity_mains^fluvius_day^plus_meter": "kwH_day_plus",
    "gas^purchased_gas": "gas_meter",
    "gas^purchased_gas^cooking": "",
    "gas^purchased_gas^heating": "",
    "domestic_water^pidpa": "water_meter",
}

# what the charge controller tells the home control system (socket_info["ws_ip"]), as things of that system, per car.
# "" is any car that is not in cars. An empty name is not sent.
# ready: 100 when the car is ready, else 0. battery: the estimated battery level in %
tell_things = {"Audi SQ6": {"ready": "electricity^car_ready_audi", "battery": "electricity^car_battery^occupancy"},
               "":         {"ready": "electricity^car_ready_other"}}
ths_map.update({name: "" for names in tell_things.values() for name in names.values() if name})   # to accept the answers

# Settings of this installation that should not go to git (addresses, serial numbers, pins) can be put in a file
# settings_local.py next to this one. Every name defined there replaces the one with the same name above.
try:
    from .settings_local import *  # noqa: F401,F403
except ImportError:
    pass
