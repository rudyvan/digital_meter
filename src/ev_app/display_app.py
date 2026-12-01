"""The sign-in of the Home Assistant app, answered by the charge controller.

A Shelly Wall Display shows the entry and status page through the Home Assistant app of its app store. That app only
remembers a server it could sign in to; without that it asks for the server again after every restart of the display.
This answers the sign-in just enough for the app to keep the server and open the page by itself.
Nothing is checked here: the page has no login, the same as for a phone or a PC on the home network."""

import logging

from aiohttp import web, WSMsgType

log = logging.getLogger("ev.display")       # what the app asked, in the log of the charge controller


class DisplayApp:
    version = "2025.1.0"        # the Home Assistant version the app is told
    code = "pi-dm"              # stands in for every code, token and id the app wants to get
    token = {"access_token": code, "refresh_token": code, "token_type": "Bearer", "expires_in": 315360000}     # 10 years
    registration = {"webhook_id": code, "cloudhook_url": None, "remote_ui_url": None, "secret": None}
    config = {"version": version, "location_name": "PI-DM", "time_zone": "Europe/Brussels", "components": [],
              "latitude": 0, "longitude": 0, "elevation": 0, "unit_system": {}}
    user = {"id": code, "name": "PI-DM", "is_owner": False, "is_admin": False}

    def app_routes(self):
        return [web.get("/auth/authorize", self.app_authorize), web.post("/auth/token", self.app_token),
                web.post("/auth/revoke", self.app_token), web.post("/api/mobile_app/registrations", self.app_register),
                web.post("/api/webhook/{id}", self.app_webhook), web.get("/api/websocket", self.app_websocket)]

    async def app_authorize(self, request):
        """ step 1, the sign-in screen: there is nothing to type, so go straight to the address the app waits for """
        log.info(f"{request.remote} sign-in screen")
        return web.Response(content_type="text/html", text="<!DOCTYPE html><script>"
                            f"location.assign('homeassistant://auth-callback?code={self.code}')</script>")

    async def app_token(self, request):
        """ step 2, the code is changed for a token. Asked again when the token is renewed, never refused """
        log.info(f"{request.remote} {request.path} {(await request.post()).get('grant_type', '')}")
        return web.json_response(self.token)

    async def app_register(self, request):
        """ step 3, the app registers the display and gets the address for its own messages """
        log.info(f"{request.remote} registration of {(await request.json()).get('device_name')}")
        return web.json_response(self.registration, status=201)

    async def app_webhook(self, request):
        """ the messages of the app itself (settings, sensors of the display): accepted and not used """
        ask = (await request.json()).get("type")
        log.info(f"{request.remote} message {ask}")
        return web.json_response({"get_config": self.config, "get_zones": []}.get(ask, {}))

    async def app_websocket(self, request):
        """ the live connection of the app: signed in, and every question gets an answer without content """
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        async for message in ws:
            if message.type != WSMsgType.TEXT:
                continue
            ask = message.json()
            if ask.get("type") != "ping":       # every 30 seconds, not worth a line
                log.info(f"{request.remote} live connection {ask.get('type')}")
            if ask.get("type") == "auth":
                await ws.send_json({"type": "auth_ok", "ha_version": self.version})
            elif "id" in ask:
                result = {"auth/current_user": self.user, "get_config": self.config}.get(ask["type"])
                await ws.send_json({"id": ask["id"], "type": "result", "success": True, "result": result})
        return ws
