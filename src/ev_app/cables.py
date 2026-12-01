"""The charge cables: read what a cable is doing, set its current and pause it, over its local api."""

from aiohttp import ClientTimeout


class Cable:
    def __init__(self, key, info):
        self.key, self.name, self.ip, self.max_amps = key, info["name"], info["ip"], info["max_amps"]
        self.car = info.get("car")      # the car that normally charges on this cable

    @staticmethod
    def load(cable_info):
        """ the cables of the settings, each as an object of its type """
        return [CABLE_TYPES[info["type"]](key, info) for key, info in cable_info.items()]

    @staticmethod
    async def get_json(session, url):
        async with session.get(url, timeout=ClientTimeout(total=5), raise_for_status=True) as reply:
            return await reply.json(content_type=None)

    async def get(self, session, path):
        return await self.get_json(session, f"http://{self.ip}/{path}")

    async def set_amps(self, session, amps):
        """6 A is the least a car accepts, to go lower use pause"""
        return await self.get(session, self.amps_path.format(max(6, min(self.max_amps, int(amps)))))

    async def pause(self, session, paused=True):
        return await self.get(session, self.pause_path[bool(paused)])


class NRGkick(Cable):
    """NRGkick Gen2, the local json api must be switched on in the NRGkick app"""
    amps_path = "control?current_set={}"
    pause_path = {True: "control?charge_pause=1", False: "control?charge_pause=0"}

    async def read(self, session):
        control, values = await self.get(session, "control"), await self.get(session, "values")
        status = values["general"]["status"]
        return {"state": status.lower(),
                "plugged": status in ("CONNECTED", "CHARGING", "WAKEUP"),
                "charging": status == "CHARGING",
                "paused": bool(control["charge_pause"]),
                "amps_set": control["current_set"],
                "kw": values["powerflow"]["total_active_power"] / 1000,
                "session_kwh": values["energy"]["charged_energy"] / 1000}


class ShellyCharger(Cable):
    """Shelly Top AC Portable EV Charger, it has no power measurement of its own"""
    amps_path = 'rpc/Number.Set?owner="service:0"&role="current_limit"&value={}'
    pause_path = {True: 'rpc/Boolean.Set?owner="service:0"&role="start_charging"&value=false',
                  False: 'rpc/Boolean.Set?owner="service:0"&role="start_charging"&value=true'}

    async def read(self, session):
        reply = await self.get(session, "rpc/Shelly.GetComponents?dynamic_only=true")
        val = {c["attrs"]["role"]: c["status"]["value"] for c in reply["components"] if "role" in c.get("attrs", {})}
        state = val["work_state"].removeprefix("charger_")
        return {"state": state,
                "plugged": state not in ("free", "free_fault"),
                "charging": state == "charging",
                "paused": not val["start_charging"],
                "amps_set": val["current_limit"],
                "kw": None,
                "session_kwh": val["energy_charge"]}


CABLE_TYPES = {"nrgkick": NRGkick, "shelly": ShellyCharger}
