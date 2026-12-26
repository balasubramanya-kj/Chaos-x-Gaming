import asyncio
import base64
import json
import logging
import math
import os
import secrets
import string
import time
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

from websockets.exceptions import ConnectionClosed
from websockets.legacy.server import serve


ROOT = Path(__file__).resolve().parent
PAGE = next((path for path in (ROOT / "CHAOS-X.html", ROOT.parent / "CHAOS-X.html") if path.is_file()), None)
if PAGE is None:
    raise FileNotFoundError("Put CHAOS-X.html beside server.py or one directory above it.")

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8765"))
DEFAULT_ORIGINS = [
    f"http://localhost:{PORT}",
    f"http://127.0.0.1:{PORT}",
    "https://appassets.androidplatform.net",
]


def normalize_origin(value):
    parsed = urlsplit(value.strip())
    try:
        hostname = parsed.hostname
        parsed.port
    except ValueError as error:
        raise ValueError(f"Invalid HTTP(S) origin: {value!r}") from error
    if (
        parsed.scheme not in ("http", "https")
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(f"Expected an HTTP(S) origin without a path: {value!r}")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def load_allowed_origins():
    configured = os.environ.get("CHAOS_X_ALLOWED_ORIGINS")
    origins = DEFAULT_ORIGINS.copy()
    if configured:
        origins.extend(value for value in configured.split(",") if value.strip())
    render_external_url = os.environ.get("RENDER_EXTERNAL_URL")
    if render_external_url:
        origins.append(render_external_url)
    return list(dict.fromkeys(normalize_origin(origin) for origin in origins))


ALLOWED_ORIGINS = load_allowed_origins()
PWA_ASSETS = {
    "/manifest.webmanifest": (ROOT / "pwa" / "manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    "/service-worker.js": (ROOT / "pwa" / "service-worker.js", "application/javascript; charset=utf-8"),
    "/icons/chaos-x.svg": (ROOT / "pwa" / "icons" / "chaos-x.svg", "image/svg+xml"),
    "/icons/icon-192.png": (ROOT / "pwa" / "icons" / "icon-192.png", "image/png"),
    "/icons/icon-512.png": (ROOT / "pwa" / "icons" / "icon-512.png", "image/png"),
    "/README.md": (ROOT / "README.md", "text/markdown; charset=utf-8"),
    "/chaos-x-multiplayer/README.md": (ROOT / "README.md", "text/markdown; charset=utf-8"),
}
# Logo PNGs are stored base64-encoded (.b64 text files) and decoded on serve,
# so the repository stays text-only while browsers receive real PNG icons.
B64_ASSETS = {
    "/icons/icon-192.png": (ROOT / "pwa" / "icons" / "icon-192.b64", "image/png"),
    "/icons/icon-512.png": (ROOT / "pwa" / "icons" / "icon-512.b64", "image/png"),
    "/icons/og-logo.jpg": (ROOT / "pwa" / "icons" / "og-logo.b64", "image/jpeg"),
}
_B64_CACHE = {}


def b64_asset_bytes(resource):
    if resource not in _B64_CACHE:
        asset_path, _ = B64_ASSETS[resource]
        _B64_CACHE[resource] = base64.b64decode(asset_path.read_bytes())
    return _B64_CACHE[resource]


ROOM_LIMIT = 2
MESSAGE_LIMIT = 8192
ROOMS = {}
SOCKET_ROOMS = {}
LEADERBOARD = []
TOURNAMENT_DATE = ""
TOURNAMENT_ENTRIES = {}
TOURNAMENT_MEMBERS = {}
CONNECTED_CLIENTS = set()


def refresh_daily_tournament():
    global TOURNAMENT_DATE, TOURNAMENT_ENTRIES, TOURNAMENT_MEMBERS
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if today != TOURNAMENT_DATE:
        TOURNAMENT_DATE = today
        TOURNAMENT_ENTRIES = {}
        TOURNAMENT_MEMBERS = {}


def public_tournament_entries():
    refresh_daily_tournament()
    entries = sorted(TOURNAMENT_ENTRIES.values(), key=lambda entry: (-entry["score"], entry["name"].casefold()))
    return [
        {"name": entry["name"], "score": entry["score"], "races": entry["races"]}
        for entry in entries[:10]
    ]


def response(status, content_type, body):
    return status, [
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
    ], body


def process_request(path, headers):
    resource = urlsplit(path).path
    if resource == "/ws":
        if headers.get("Upgrade", "").lower() == "websocket":
            return None
        return response(HTTPStatus.UPGRADE_REQUIRED, "text/plain; charset=utf-8", b"Use a WebSocket connection at /ws.\n")
    if resource == "/health":
        body = json.dumps({"status": "ok", "rooms": len(ROOMS)}).encode("utf-8")
        return response(HTTPStatus.OK, "application/json; charset=utf-8", body)
    if resource in B64_ASSETS:
        asset_path, content_type = B64_ASSETS[resource]
        if not asset_path.is_file():
            return response(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not found.\n")
        return response(HTTPStatus.OK, content_type, b64_asset_bytes(resource))
    if resource in PWA_ASSETS:
        asset_path, content_type = PWA_ASSETS[resource]
        if not asset_path.is_file():
            return response(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not found.\n")
        return response(HTTPStatus.OK, content_type, asset_path.read_bytes())
    if resource not in ("/", "/CHAOS-X.html"):
        return response(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not found.\n")
    return response(HTTPStatus.OK, "text/html; charset=utf-8", PAGE.read_bytes())


def clean_text(value, limit, fallback=""):
    if not isinstance(value, str):
        return fallback
    filtered = "".join(char for char in value if char.isprintable() and char not in "\r\n\x00")
    return filtered.strip()[:limit] or fallback


def number_in_range(value, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return minimum
    return max(minimum, min(maximum, float(value)))


def public_players(room):
    return [
        {
            "id": player["id"],
            "name": player["name"],
            "ready": player["ready"],
            "finished": player["finished"],
            "rematch": player["rematch"],
            "lane": player["lane"],
            "distance": player["distance"],
            "score": player["score"],
            "connected": True,
        }
        for player in room["players"]
    ]


async def send_json(websocket, data):
    await websocket.send(json.dumps(data, separators=(",", ":")))


async def broadcast_room(room, data):
    for websocket in list(room["sockets"].values()):
        try:
            await send_json(websocket, data)
        except ConnectionClosed:
            continue


async def broadcast_state(room):
    await broadcast_room(room, {
        "type": "room_state",
        "room_code": room["code"],
        "race_started": room["race_started"],
        "players": public_players(room),
    })


async def send_error(websocket, message):
    await send_json(websocket, {"type": "error", "message": message})


async def send_tournament_state(websocket):
    refresh_daily_tournament()
    await send_json(websocket, {
        "type": "tournament_state",
        "date": f"UTC {TOURNAMENT_DATE}",
        "count": len(TOURNAMENT_ENTRIES),
        "joined": websocket in TOURNAMENT_MEMBERS,
        "entries": public_tournament_entries(),
    })


async def broadcast_tournament():
    for websocket in list(CONNECTED_CLIENTS):
        try:
            await send_tournament_state(websocket)
        except ConnectionClosed:
            continue


def new_room_code():
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if code not in ROOMS:
            return code


def make_room():
    code = new_room_code()
    room = {"code": code, "players": [], "sockets": {}, "race_started": False, "start_at": 0}
    ROOMS[code] = room
    return room


async def add_player(websocket, room, name):
    if len(room["players"]) >= ROOM_LIMIT:
        await send_error(websocket, "That room is full.")
        return
    player = {
        "id": secrets.token_urlsafe(9),
        "name": clean_text(name, 18, "Racer"),
        "ready": False,
        "finished": False,
        "rematch": False,
        "lane": 0 if not room["players"] else 2,
        "distance": 0,
        "score": 0,
        "last_chat": 0,
    }
    room["players"].append(player)
    room["sockets"][player["id"]] = websocket
    SOCKET_ROOMS[websocket] = (room["code"], player["id"])
    await send_json(websocket, {
        "type": "room_joined",
        "room_code": room["code"],
        "player_id": player["id"],
        "players": public_players(room),
    })
    await broadcast_state(room)


async def remove_player(websocket, acknowledge=False):
    membership = SOCKET_ROOMS.pop(websocket, None)
    if membership is None:
        return
    code, player_id = membership
    room = ROOMS.get(code)
    if room is None:
        return
    room["players"] = [player for player in room["players"] if player["id"] != player_id]
    room["sockets"].pop(player_id, None)
    room["race_started"] = False
    room["start_at"] = 0
    for player in room["players"]:
        player["ready"] = False
        player["finished"] = False
        player["rematch"] = False
        player["distance"] = 0
        player["score"] = 0
    if room["players"]:
        await broadcast_state(room)
    else:
        ROOMS.pop(code, None)
    if acknowledge:
        try:
            await send_json(websocket, {"type": "left_room"})
        except ConnectionClosed:
            pass


async def join_room(websocket, code, name):
    if websocket in SOCKET_ROOMS:
        await send_error(websocket, "Leave your current room first.")
        return
    room = ROOMS.get(code)
    if room is None:
        await send_error(websocket, "Room not found. Check the code and try again.")
        return
    if room["race_started"]:
        await send_error(websocket, "That race is already underway.")
        return
    await add_player(websocket, room, name)


async def handle_message(websocket, message):
    message_type = message.get("type")
    membership = SOCKET_ROOMS.get(websocket)
    if message_type == "create_room":
        if membership:
            await send_error(websocket, "Leave your current room first.")
            return
        await add_player(websocket, make_room(), message.get("name"))
    elif message_type == "join_room":
        code = clean_text(message.get("room_code"), 6).upper()
        if len(code) != 6:
            await send_error(websocket, "Enter a valid six-character room code.")
            return
        await join_room(websocket, code, message.get("name"))
    elif message_type == "quick_match":
        if membership:
            await send_error(websocket, "Leave your current room first.")
            return
        room = next((value for value in ROOMS.values() if not value["race_started"] and len(value["players"]) < ROOM_LIMIT), None)
        if room is None:
            room = make_room()
        await add_player(websocket, room, message.get("name"))
    elif message_type == "tournament_list":
        await send_tournament_state(websocket)
    elif message_type == "tournament_join":
        refresh_daily_tournament()
        entry_id = TOURNAMENT_MEMBERS.get(websocket)
        if entry_id is None:
            entry_id = secrets.token_urlsafe(9)
            TOURNAMENT_MEMBERS[websocket] = entry_id
            TOURNAMENT_ENTRIES[entry_id] = {"name": clean_text(message.get("name"), 18, "Racer"), "score": 0, "races": 0}
        else:
            TOURNAMENT_ENTRIES[entry_id]["name"] = clean_text(message.get("name"), 18, "Racer")
        await broadcast_tournament()
    elif message_type == "tournament_leave":
        entry_id = TOURNAMENT_MEMBERS.pop(websocket, None)
        if entry_id is not None:
            TOURNAMENT_ENTRIES.pop(entry_id, None)
        await broadcast_tournament()
    elif message_type == "leaderboard":
        await send_json(websocket, {"type": "leaderboard", "entries": LEADERBOARD[:10]})
    elif message_type == "leave_room":
        await remove_player(websocket, acknowledge=True)
    elif message_type == "ready":
        if not membership:
            await send_error(websocket, "Join a room before readying up.")
            return
        code, player_id = membership
        room = ROOMS[code]
        player = next((value for value in room["players"] if value["id"] == player_id), None)
        if player is None or len(room["players"]) != ROOM_LIMIT:
            await send_error(websocket, "Wait until another player joins your room.")
            return
        if room["race_started"]:
            await send_error(websocket, "This race is already running.")
            return
        player["ready"] = True
        await broadcast_state(room)
        if all(value["ready"] for value in room["players"]):
            for value in room["players"]:
                value["rematch"] = False
            room["race_started"] = True
            room["start_at"] = int(time.time() * 1000) + 1800
            await broadcast_room(room, {"type": "race_start", "start_at": room["start_at"]})
    elif message_type == "rematch":
        if not membership:
            await send_error(websocket, "Join a room before asking for a rematch.")
            return
        code, player_id = membership
        room = ROOMS.get(code)
        player = next((value for value in room["players"] if value["id"] == player_id), None) if room else None
        if player is None or len(room["players"]) != ROOM_LIMIT:
            await send_error(websocket, "Wait until another player joins your room.")
            return
        player["rematch"] = True
        await broadcast_state(room)
        if all(value["rematch"] for value in room["players"]):
            for index, value in enumerate(room["players"]):
                value["ready"] = False
                value["finished"] = False
                value["rematch"] = False
                value["lane"] = 0 if index == 0 else 2
                value["distance"] = 0
                value["score"] = 0
            room["race_started"] = True
            room["start_at"] = int(time.time() * 1000) + 1800
            await broadcast_room(room, {"type": "race_start", "start_at": room["start_at"]})
            await broadcast_state(room)
    elif message_type == "player_state":
        if not membership:
            return
        code, player_id = membership
        room = ROOMS.get(code)
        if room is None or not room["race_started"]:
            return
        player = next((value for value in room["players"] if value["id"] == player_id), None)
        if player is None:
            return
        player["lane"] = number_in_range(message.get("lane"), 0, 2)
        player["distance"] = number_in_range(message.get("distance"), 0, 100000)
        player["score"] = number_in_range(message.get("score"), 0, 1000000)
        await broadcast_state(room)
    elif message_type == "race_finished":
        if not membership:
            return
        code, player_id = membership
        room = ROOMS.get(code)
        if room is None or not room["race_started"]:
            return
        player = next((value for value in room["players"] if value["id"] == player_id), None)
        if player is None or player["finished"]:
            return
        player["finished"] = True
        player["score"] = number_in_range(message.get("score"), 0, 1000000)
        LEADERBOARD.append({"name": player["name"], "score": player["score"], "played_at": int(time.time())})
        LEADERBOARD.sort(key=lambda entry: entry["score"], reverse=True)
        del LEADERBOARD[25:]
        refresh_daily_tournament()
        tournament_entry_id = TOURNAMENT_MEMBERS.get(websocket)
        if tournament_entry_id in TOURNAMENT_ENTRIES:
            tournament_entry = TOURNAMENT_ENTRIES[tournament_entry_id]
            tournament_entry["score"] = max(tournament_entry["score"], player["score"])
            tournament_entry["races"] += 1
            await broadcast_tournament()
        await broadcast_room(room, {"type": "leaderboard", "entries": LEADERBOARD[:10]})
        if all(value["finished"] for value in room["players"]):
            room["race_started"] = False
            room["start_at"] = 0
            for value in room["players"]:
                value["ready"] = False
                value["finished"] = False
                value["rematch"] = False
                value["lane"] = 0 if room["players"].index(value) == 0 else 2
                value["distance"] = 0
                value["score"] = 0
        await broadcast_state(room)
    elif message_type == "chat":
        if not membership:
            await send_error(websocket, "Join a room before sending chat messages.")
            return
        code, player_id = membership
        room = ROOMS.get(code)
        if room is None:
            return
        player = next((value for value in room["players"] if value["id"] == player_id), None)
        text = clean_text(message.get("message"), 200)
        if player is None or not text:
            return
        now = time.monotonic()
        if now - player["last_chat"] < 0.65:
            await send_error(websocket, "Slow down a little before sending another message.")
            return
        player["last_chat"] = now
        await broadcast_room(room, {"type": "chat_message", "name": player["name"], "message": text})
    else:
        await send_error(websocket, "Unknown room-server action.")


async def handle_client(websocket, path):
    if urlsplit(path).path != "/ws":
        await websocket.close(code=1008, reason="Use the /ws endpoint.")
        return
    CONNECTED_CLIENTS.add(websocket)
    try:
        async for raw_message in websocket:
            if len(raw_message) > MESSAGE_LIMIT:
                await websocket.close(code=1009, reason="Message is too large.")
                return
            try:
                message = json.loads(raw_message)
            except json.JSONDecodeError:
                await send_error(websocket, "Send a valid JSON message.")
                continue
            if not isinstance(message, dict):
                await send_error(websocket, "Room messages must be JSON objects.")
                continue
            await handle_message(websocket, message)
    finally:
        await remove_player(websocket)
        CONNECTED_CLIENTS.discard(websocket)
        TOURNAMENT_MEMBERS.pop(websocket, None)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.info("Serving CHAOS X from %s", PAGE)
    logging.info("Allowed browser origins: %s", ", ".join(ALLOWED_ORIGINS))
    async with serve(
        handle_client,
        HOST,
        PORT,
        origins=ALLOWED_ORIGINS,
        process_request=process_request,
        max_size=MESSAGE_LIMIT,
        ping_interval=20,
        ping_timeout=20,
    ):
        logging.info("Open http://localhost:%s/ in a browser. Press Ctrl+C to stop.", PORT)
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("CHAOS X room server stopped.")
