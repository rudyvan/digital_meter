#!/usr/bin/python3

# The charge controller: gives each charge cable its current and serves the entry and status page.
# Start with:  python -m src.ev   (the ev session of scripts/sessions.sh)
# https://github.com/rudyvan/digital_meter

import rich.traceback

from .settings import cable_info, cars, charge_info, socket_info, tell_things

from .ev_app import ChargeController

rich.traceback.install(width=180, extra_lines=10, show_locals=False)

if __name__ == '__main__':
    ChargeController(cable_info, charge_info, cars, tell_things, socket_info).run()
