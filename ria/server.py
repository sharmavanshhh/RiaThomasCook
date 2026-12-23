"""WebSocket server: ws://localhost:8765/call, one call per connection, many at once."""
import argparse
import asyncio
import json
import logging
import os
import signal

from google import genai
from google.genai import types
from websockets.asyncio.server import serve

from . import config, prompting
from .call import Call

log = logging.getLogger("ria.server")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="final")
    ap.add_argument("--host", default=os.environ.get("RIA_HOST", "localhost"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("RIA_PORT", "8765")))
    ap.add_argument("--max-calls", type=int, default=int(os.environ.get("RIA_MAX_CALLS", "8")))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    version = prompting.resolve(args.version)      # fail fast on a bad version
    model = version.extra.get("agent_model") or config.models()["agent"][0]
    client = genai.Client(api_key=config.api_key(), http_options=types.HttpOptions(api_version=config.LIVE_API_VERSION))
    active = 0

    async def handler(ws):
        nonlocal active
        if ws.request.path.split("?")[0] != "/call":
            await ws.close(1008, "path must be /call")
            return
        if active >= args.max_calls:
            await ws.send(json.dumps({"type": "end", "outcome": "busy"}))
            await ws.close()
            return
        active += 1
        try:
            await Call(ws, version, args.version, client, model).run()
        finally:
            active -= 1

    stop = asyncio.get_running_loop().create_future()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, lambda: stop.done() or stop.set_result(None))
    async with serve(handler, args.host, args.port, max_size=1 << 20, ping_interval=20, ping_timeout=20):
        log.info("Ria %s (%s, %s) listening on ws://%s:%d/call", args.version, version.vid, model, args.host, args.port)
        await stop


if __name__ == "__main__":
    asyncio.run(main())
