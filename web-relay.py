#!/usr/bin/env python3
"""
KIZILVOX web relay.

Serves kizilvox.html over HTTP(S) and relays WebSocket traffic between the two
phones that share a pair code. It pairs clients by an opaque room id (a hash of
the pair code the clients compute; the code itself never reaches the server) and
forwards messages verbatim. Every chat and location message is end-to-end
encrypted in the browser with a key derived from an ECDH exchange, so this
server only ever sees ciphertext. It keeps no logs of message contents and
stores nothing on disk.

Requires: Python 3.8+ and the 'websockets' package  (pip install websockets)

Run (local test, plain ws, open http://localhost:8800/ ):
    python3 web-relay.py

Run in production with TLS (needed so phones can use GPS and a secure wss link):
    python3 web-relay.py --host 0.0.0.0 --port 443 \
        --cert /etc/letsencrypt/live/EXAMPLE/fullchain.pem \
        --key  /etc/letsencrypt/live/EXAMPLE/privkey.pem

Or terminate TLS at nginx/Caddy and run this plain behind the proxy, proxying
both  /  and  /ws  to this port.
"""
import argparse, asyncio, base64, http, json, os, pathlib, ssl, sys

try:
    from pywebpush import webpush, WebPushException
except Exception:
    webpush = None
    WebPushException = Exception

VAPID_PEM = None
_vp = os.environ.get("VAPID_PRIVATE_KEY_B64", "")
if _vp:
    try:
        VAPID_PEM = base64.b64decode(_vp).decode()
    except Exception:
        VAPID_PEM = None
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:admin@kizilvox.app")

try:
    import websockets
    from websockets.server import serve
except Exception:
    sys.exit("The 'websockets' package is required:  pip install websockets")

HERE = pathlib.Path(__file__).resolve().parent
PAGES = {
    "/": HERE / "kizilvox.html",
    "/index.html": HERE / "kizilvox.html",
    "/kizilvox.html": HERE / "kizilvox.html",
    "/bear": HERE / "kizilvox-bear.html",
    "/kizilvox-bear.html": HERE / "kizilvox-bear.html",
    "/kitten": HERE / "kizilvox-kitten.html",
    "/kizilvox-kitten.html": HERE / "kizilvox-kitten.html",
}
# Static assets for the installable web app (service worker, manifest, icons).
STATIC = {
    "/sw.js": (HERE / "sw.js", "application/javascript"),
    "/manifest.webmanifest": (HERE / "manifest.webmanifest", "application/manifest+json"),
    "/icon-192.png": (HERE / "icon-192.png", "image/png"),
    "/icon-512.png": (HERE / "icon-512.png", "image/png"),
    "/icon-180.png": (HERE / "icon-180.png", "image/png"),
}
push_subs = {}      # room id -> { endpoint: subscription dict }   (survives socket close so push works when BEAR is closed)
push_names = {}     # room id -> channel display name (for the push body; the name is a public label, not a secret)

rooms = {}          # room id -> list of (websocket, role)
watchers = {}       # room id -> set of watching websockets (BEAR standby)
queues = {}         # room id -> list of stored offline envelopes {id,iv,ct,from}
delivered = {}      # room id -> set of delivered message ids (best-effort)
ws_watch = {}       # websocket -> set of room ids it watches (for cleanup)
MAX_MSG = 64 * 1024 # a chat/location envelope is tiny; reject anything larger

def page_bytes(path):
    f = PAGES.get(path)
    if f is None:
        return None
    try:
        return f.read_bytes()
    except OSError:
        return None

async def health(path, request_headers):
    # Serve the app over plain HTTP for any non-WebSocket GET. The library routes
    # Upgrade: websocket requests to the WS handler and never reaches here for those.
    if path.startswith("/ws"):
        return None
    if path in STATIC:
        fpath, ctype = STATIC[path]
        try:
            data = fpath.read_bytes()
        except OSError:
            return http.HTTPStatus.NOT_FOUND, [("Content-Type", "text/plain")], b"not found\n"
        headers = [("Content-Type", ctype), ("Content-Length", str(len(data))), ("Cache-Control", "no-store")]
        if path == "/sw.js":
            headers.append(("Service-Worker-Allowed", "/"))
        return http.HTTPStatus.OK, headers, data
    body = page_bytes(path)
    if body is not None:
        headers = [("Content-Type", "text/html; charset=utf-8"),
                   ("Content-Length", str(len(body))),
                   ("Referrer-Policy", "no-referrer"),
                   ("X-Content-Type-Options", "nosniff"),
                   ("Cache-Control", "no-store")]
        return http.HTTPStatus.OK, headers, body
    if path == "/healthz":
        return http.HTTPStatus.OK, [("Content-Type", "text/plain")], b"ok\n"
    return http.HTTPStatus.NOT_FOUND, [("Content-Type", "text/plain")], b"not found\n"

def set_watch(ws, roomlist):
    old = ws_watch.get(ws, set())
    for r in old:
        w = watchers.get(r)
        if w is not None:
            w.discard(ws)
            if not w:
                watchers.pop(r, None)
    fresh = set()
    if isinstance(roomlist, list):
        for r in roomlist:
            if isinstance(r, str) and 8 <= len(r) <= 64 and r.isalnum():
                watchers.setdefault(r, set()).add(ws)
                fresh.add(r)
    ws_watch[ws] = fresh

def drop_watch(ws):
    for r in ws_watch.pop(ws, set()):
        w = watchers.get(r)
        if w is not None:
            w.discard(ws)
            if not w:
                watchers.pop(r, None)

def peer_of(room, ws):
    for w, _ in rooms.get(room, []):
        if w is not ws:
            return w
    return None

def members_role(room, ws):
    for w, role in rooms.get(room, []):
        if w is ws:
            return role
    return "?"

async def tell(ws, obj):
    try:
        await ws.send(json.dumps(obj))
    except Exception:
        pass

def _send_push(sub, payload):
    """Returns True to keep the subscription, False to drop it (gone)."""
    if webpush is None or not VAPID_PEM:
        return True
    try:
        webpush(subscription_info=sub, data=payload,
                vapid_private_key=VAPID_PEM, vapid_claims={"sub": VAPID_SUBJECT}, ttl=60)
        return True
    except WebPushException as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        return code not in (404, 410)
    except Exception:
        return True

async def push_channel(room, waiting=False, paired=False):
    subs = push_subs.get(room)
    if not subs:
        return
    payload = json.dumps({"room": room, "name": push_names.get(room, ""), "waiting": waiting, "paired": paired})
    for endpoint, sub in list(subs.items()):
        keep = await asyncio.to_thread(_send_push, sub, payload)
        if not keep:
            subs.pop(endpoint, None)
    if not subs:
        push_subs.pop(room, None)

async def handler(ws):
    room = None
    try:
        async for raw in ws:
            if len(raw) > MAX_MSG:
                continue
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            t = msg.get("t")
            if t == "join":
                r = msg.get("room")
                if not isinstance(r, str) or not (8 <= len(r) <= 64) or not r.isalnum():
                    await tell(ws, {"t": "error", "why": "bad room"})
                    continue
                members = rooms.setdefault(r, [])
                if ws in [m[0] for m in members]:
                    continue
                if len(members) >= 2:
                    await tell(ws, {"t": "full"})
                    continue
                room = r
                members.append((ws, msg.get("role", "?")))
                # Tell both sides whether a peer is now present.
                other = peer_of(room, ws)
                await tell(ws, {"t": "peer", "present": other is not None})
                if other is not None:
                    await tell(other, {"t": "peer", "present": True})
                # Notify watchers that are connected right now (foreground banner).
                live = [w for w in watchers.get(room, ()) if w is not ws]
                for w in live:
                    await tell(w, {"t": "knock", "room": room})
                # If nobody is watching live (BEAR closed/backgrounded), send a push instead.
                if not live:
                    await push_channel(room)
                # Deliver any stored offline messages meant for this joiner.
                myrole = msg.get("role", "?")
                for e in list(queues.get(room, [])):
                    if e.get("from") != myrole:
                        await tell(ws, {"t": "qmsg", "id": e["id"], "iv": e["iv"], "ct": e["ct"]})
            elif t == "watch":
                set_watch(ws, msg.get("rooms"))
            elif t == "subscribe":
                sub = msg.get("sub"); roomlist = msg.get("rooms")
                if isinstance(sub, dict) and isinstance(sub.get("endpoint"), str) and isinstance(roomlist, list):
                    ep = sub["endpoint"]
                    for r in roomlist:
                        h = r.get("h") if isinstance(r, dict) else r
                        name = r.get("n") if isinstance(r, dict) else None
                        if isinstance(h, str) and 8 <= len(h) <= 64 and h.isalnum():
                            push_subs.setdefault(h, {})[ep] = sub
                            if isinstance(name, str) and len(name) <= 40:
                                push_names[h] = name
            elif t == "wait":
                # KITTEN is online in the channel waiting for an offline BEAR.
                if room is None:
                    continue
                if peer_of(room, ws) is not None:
                    continue  # BEAR already here
                paired = bool(msg.get("paired"))
                live = [w for w in watchers.get(room, ()) if w is not ws]
                for w in live:
                    await tell(w, {"t": "knock", "room": room, "waiting": True, "paired": paired})
                if not live:
                    await push_channel(room, waiting=True, paired=paired)
            elif t == "queue":
                if room is None:
                    continue
                qid = msg.get("id"); iv = msg.get("iv"); ct = msg.get("ct")
                if not (isinstance(qid, str) and isinstance(iv, str) and isinstance(ct, str)):
                    continue
                if len(qid) > 64 or len(iv) > 64 or len(ct) > 20000:
                    continue
                if qid in delivered.get(room, set()):
                    await tell(ws, {"t": "qdelivered", "id": qid})
                    continue
                q = queues.setdefault(room, [])
                if not any(e["id"] == qid for e in q):
                    if len(q) >= 300:
                        q.pop(0)
                    q.append({"id": qid, "iv": iv, "ct": ct, "from": members_role(room, ws)})
                other = peer_of(room, ws)
                if other is not None:
                    await tell(other, {"t": "qmsg", "id": qid, "iv": iv, "ct": ct})
            elif t == "qack":
                if room is None:
                    continue
                qid = msg.get("id")
                if not isinstance(qid, str):
                    continue
                queues[room] = [e for e in queues.get(room, []) if e["id"] != qid]
                delivered.setdefault(room, set()).add(qid)
                other = peer_of(room, ws)
                if other is not None:
                    await tell(other, {"t": "qdelivered", "id": qid})
            elif t in ("hello", "env", "confirm"):
                # Forward opaque handshake / encrypted payloads to the other side only.
                if room is None:
                    continue
                other = peer_of(room, ws)
                if other is not None:
                    await tell(other, msg)
            # anything else is ignored
    except Exception:
        pass
    finally:
        drop_watch(ws)
        if room is not None and room in rooms:
            rooms[room] = [m for m in rooms[room] if m[0] is not ws]
            other = peer_of(room, ws)
            if other is not None:
                await tell(other, {"t": "peer", "present": False})
            if not rooms[room]:
                rooms.pop(room, None)

async def main():
    ap = argparse.ArgumentParser(description="KIZILVOX web relay")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8800)))
    ap.add_argument("--cert", help="TLS certificate (fullchain.pem)")
    ap.add_argument("--key", help="TLS private key (privkey.pem)")
    args = ap.parse_args()

    ssl_ctx = None
    if args.cert and args.key:
        ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ssl_ctx.load_cert_chain(args.cert, args.key)

    scheme = "https" if ssl_ctx else "http"
    print("KIZILVOX relay on %s://%s:%d  (serves the page at / and relays at /ws)"
          % (scheme, args.host, args.port))
    if not ssl_ctx and args.host not in ("127.0.0.1", "localhost"):
        print("  note: without --cert/--key this is plain HTTP. Phones need https for GPS;")
        print("        put this behind an https reverse proxy, or pass --cert/--key.")

    asyncio.create_task(keepalive())
    async with serve(handler, args.host, args.port, process_request=health,
                      ssl=ssl_ctx, max_size=MAX_MSG, ping_interval=20, ping_timeout=20):
        await asyncio.Future()

def _ping(url):
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            r.read()
    except Exception:
        pass

async def keepalive():
    """Self-ping the public URL so Render's free plan never idles the service to sleep."""
    base = os.environ.get("RENDER_EXTERNAL_URL")
    if not base:
        return
    url = base.rstrip("/") + "/healthz"
    while True:
        await asyncio.sleep(540)  # every 9 minutes (Render idles after ~15)
        await asyncio.to_thread(_ping, url)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
