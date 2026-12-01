"""The charge cables: read what a cable is doing over its local api. Setting current and pause comes later."""

from aiohttp import ClientTimeout


class Cable:
    def __init__(self, key, info):
        self.key, self.name, self.ip, self.max_amps = key, info["name"], info["ip"], info["max_amps"]

    async def get(self, session, path):
        async with session.get(f"http://{self.ip}/{path}", timeout=ClientTimeout(total=5)) as reply:
            return await reply.json(content_type=None)


class NRGkick(Cable):
    """NRGkick Gen2, the local json api must be switched on in the NRGkick app"""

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


def load_cables(cable_info):
    return [CABLE_TYPES[info["type"]](key, info) for key, info in cable_info.items()]
