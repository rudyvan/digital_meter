"""the sign-in of the Home Assistant app on the wall display, step by step as the app does it"""
import asyncio

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from src.ev_app.display_app import DisplayApp

CLIENT = "https://home-assistant.io/android"


def test_the_app_can_sign_in_and_keeps_the_server():
    async def walk():
        app = web.Application()
        app.add_routes(DisplayApp().app_routes())
        async with TestClient(TestServer(app)) as client:
            screen = await (await client.get("/auth/authorize", params={"response_type": "code", "client_id": CLIENT,
                                             "redirect_uri": "homeassistant://auth-callback"})).text()
            assert "homeassistant://auth-callback?code=pi-dm" in screen
            for grant in ({"grant_type": "authorization_code", "code": "pi-dm"},
                          {"grant_type": "refresh_token", "refresh_token": "pi-dm"}):       # the first time and renewed
                token = await (await client.post("/auth/token", data=grant | {"client_id": CLIENT})).json()
                assert token["access_token"] and token["refresh_token"] and token["token_type"] == "Bearer"
                assert isinstance(token["expires_in"], int) and token["expires_in"] < 2 ** 31
            reply = await client.post("/api/mobile_app/registrations", json={"device_name": "wall display"})
            registration = await reply.json()
            assert reply.status == 201 and registration["webhook_id"]
            assert all(registration[key] is None for key in ("cloudhook_url", "remote_ui_url", "secret"))
            webhook = "/api/webhook/" + registration["webhook_id"]
            assert (await (await client.post(webhook, json={"type": "get_config"})).json())["version"]
            assert await (await client.post(webhook, json={"type": "get_zones"})).json() == []
            reply = await client.post(webhook, json={"type": "update_registration", "data": {}})
            assert reply.status == 200 and await reply.read()        # an empty answer would make the app register again
            ws = await client.ws_connect("/api/websocket")
            await ws.send_json({"type": "auth", "access_token": token["access_token"]})
            assert (await ws.receive_json())["type"] == "auth_ok"
            await ws.send_json({"id": 1, "type": "auth/current_user"})
            assert (await ws.receive_json()) | {"result": 0} == {"id": 1, "type": "result", "success": True, "result": 0}
            await ws.close()
    asyncio.run(walk())
