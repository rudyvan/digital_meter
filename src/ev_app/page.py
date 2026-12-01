"""The entry and status page of the charge controller, the page itself is page.html"""

import datetime
import json
import logging
import os

from aiohttp import web

from .display_app import DisplayApp


class Page(DisplayApp):
    async def page_start(self):
        app = web.Application()
        # every other address gives the page too: the app on the wall display opens it with an address of its own
        app.add_routes([web.get("/status", self.page_status), web.post("/wish", self.page_wish), *self.app_routes(),
                        web.get("/{anything:.*}", self.page_html)])
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, port=self.info["page_port"]).start()

    async def page_html(self, request):
        return web.FileResponse(os.path.join(os.path.dirname(__file__), "page.html"))

    async def page_status(self, request):
        return web.json_response(self.status, dumps=lambda data: json.dumps(data, default=str))

    async def page_wish(self, request):
        """ the entry of the page for one cable: {"cable": key, "clear": true, "wait": ..} or what Wishes.new takes """
        entry = await request.json()
        reading = self.readings.get(entry["cable"])
        if not reading or not reading["plugged"]:
            return web.json_response({"error": "plug the car in first"}, status=409)
        self.wishes[entry["cable"]] = self.wishes.new(reading["session_kwh"],
                                                      entry | {"car": reading["car"]}
                                                      if entry.get("clear") else entry,
                                                      datetime.datetime.now())
        self.wishes.save()
        logging.getLogger("ev").info(f"{entry['cable']}: entry on the page from {request.remote}: {entry}")
        self.poke.set()         # do not wait for the next round to show the result
        return web.json_response({})
