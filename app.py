#!/usr/bin/env python3
import asyncio
import os
import logging
import uuid
import xmltodict
from aiohttp import web, ClientSession, ClientTimeout, WSMsgType, BasicAuth
from urllib.parse import unquote

from dotenv import load_dotenv
load_dotenv()  # reads .env in cwd

# === CONFIGURATION ===
ARI_HOST = os.environ.get("ARI_HOST", "localhost")
ARI_PORT = os.environ.get("ARI_PORT", "8088")
ARI_APP = os.environ.get("STASIS_APP", "xmlflow")  # Stasis app name
ARI_USER = os.environ.get("ARI_USER", "xmlflow_app")
ARI_PASS = os.environ.get("ARI_PASS", "Chebby1234")
FLOW_PORT = int(os.environ.get("FLOW_PORT", "8000"))
FLOW_DIR = os.environ.get("FLOW_DIR", "./flows")
ARI_BASE = f"http://{ARI_HOST}:{ARI_PORT}/ari"
EVENTS_WS = f"ws://{ARI_HOST}:{ARI_PORT}/ari/events?app={ARI_APP}"

# Auth helper for aiohttp
auth = BasicAuth(ARI_USER, ARI_PASS)

# Compatibility shim for Python <3.7 where asyncio.create_task might not exist
def create_task(coro):
    try:
        return asyncio.create_task(coro)
    except AttributeError:
        loop = asyncio.get_event_loop()
        return loop.create_task(coro)

# Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("xmlflow_api")

# Per-channel small context (e.g., gathered digits)
channel_context = {}  # channel_id -> dict like {'digit': '1'}

# Ensure flow directory exists
os.makedirs(FLOW_DIR, exist_ok=True)


# === Helper REST wrappers ===
async def rest_post(session, path, params=None, json=None):
    url = f"{ARI_BASE}{path}"
    async with session.post(url, params=params, json=json) as resp:
        text = await resp.text()
        if resp.status >= 300:
            log.warning(f"POST {url} failed {resp.status} {text}")
        try:
            return await resp.json(content_type=None)
        except:
            return text

async def rest_get(session, path, params=None):
    url = f"{ARI_BASE}{path}"
    async with session.get(url, params=params) as resp:
        text = await resp.text()
        if resp.status >= 300:
            log.warning(f"GET {url} failed {resp.status} {text}")
        try:
            return await resp.json(content_type=None)
        except:
            return text


# === XML Flow ===
async def fetch_and_parse_xml(url):
    log.info(f"Fetching flow XML from {url}")
    async with ClientSession(timeout=ClientTimeout(total=10)) as s:
        async with s.get(url) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Failed to fetch XML: {resp.status}")
            body = await resp.text()
    try:
        return xmltodict.parse(body)
    except Exception as e:
        raise RuntimeError(f"XML parse error: {e}")


# === Flow execution ===
async def play_audio(session, channel_id, src):
    log.info(f"[{channel_id}] Playing {src}")
    await rest_post(session, f"/channels/{channel_id}/play", json={"media": src})

async def hangup_channel(session, channel_id):
    log.info(f"[{channel_id}] Hanging up channel (safe)")
    try:
        async with session.post(f"{ARI_BASE}/channels/{channel_id}/hangup") as resp:
            if resp.status == 404:
                log.info(f"[{channel_id}] Channel already gone (404) — ignoring.")
                return
            if resp.status >= 300:
                text = await resp.text()
                log.warning(f"[{channel_id}] Hangup failed {resp.status} {text}")
    except Exception as e:
        log.warning(f"[{channel_id}] Exception during hangup: {e}")

async def wait_for_digit(channel_id, num_digits):
    while True:
        ctx = channel_context.get(channel_id, {})
        if ctx.get("digit") and len(ctx["digit"]) >= num_digits:
            return
        await asyncio.sleep(0.1)


async def execute_flow(session, channel_obj, flow_dict):
    channel_id = channel_obj["channel"]["id"]
    context = channel_context.get(channel_id, {})
    flow = flow_dict.get("Flow", {})
    log.info(f"[{channel_id}] Executing flow with context {context}")

    # Top-level Play(s)
    plays = flow.get("Play")
    if plays:
        if isinstance(plays, list):
            for p in plays:
                src = p.get("@src")
                if src:
                    await play_audio(session, channel_id, src)
        else:
            src = plays.get("@src")
            if src:
                await play_audio(session, channel_id, src)

    # Gather block
    if "Gather" in flow:
        gather = flow["Gather"]
        num_digits = int(gather.get("@numDigits", 1))
        timeout_ms = int(gather.get("@timeout", 5000))
        inner_plays = gather.get("Play")
        if inner_plays:
            if isinstance(inner_plays, list):
                for p in inner_plays:
                    src = p.get("@src")
                    if src:
                        await play_audio(session, channel_id, src)
            else:
                src = inner_plays.get("@src")
                if src:
                    await play_audio(session, channel_id, src)

        try:
            await asyncio.wait_for(wait_for_digit(channel_id, num_digits), timeout=timeout_ms/1000.0)
        except asyncio.TimeoutError:
            log.info(f"[{channel_id}] Gather timeout, no input")

    # If blocks
    raw_if = flow.get("If")
    if raw_if:
        if_blocks = raw_if if isinstance(raw_if, list) else [raw_if]
        for if_block in if_blocks:
            expected = if_block.get("@digit", "")
            actual = context.get("digit", "")
            log.info(f"[{channel_id}] If check expected='{expected}' actual='{actual}'")
            if expected == actual:
                branch_play = if_block.get("Play")
                if branch_play:
                    if isinstance(branch_play, list):
                        for p in branch_play:
                            src = p.get("@src")
                            if src:
                                await play_audio(session, channel_id, src)
                    else:
                        src = branch_play.get("@src")
                        if src:
                            await play_audio(session, channel_id, src)


# === ARI event listener ===
async def ari_event_listener():
    ws_url = EVENTS_WS
    log.info(f"Connecting to ARI WebSocket at {ws_url}")
    async with ClientSession(auth=auth) as session:
        while True:
            try:
                async with session.ws_connect(ws_url, heartbeat=30) as ws:
                    async for msg in ws:
                        if msg.type == WSMsgType.TEXT:
                            try:
                                event = msg.json()
                            except Exception:
                                log.warning(f"Malformed event: {msg.data}")
                                continue

                            ev_type = event.get("type")
                            if ev_type == "StasisStart":
                                channel = event.get("channel", {})
                                channel_id = channel.get("id")
                                log.info(f"[{channel_id}] StasisStart - Full event: {event}")
                                create_task(handle_new_channel(session, event))
                            elif ev_type == "ChannelDtmfReceived":
                                channel = event.get("channel", {})
                                channel_id = channel.get("id")
                                digit = event.get("digit")
                                log.info(f"[{channel_id}] DTMF received: {digit}")
                                if channel_id not in channel_context:
                                    channel_context[channel_id] = {}
                                existing = channel_context[channel_id].get("digit", "")
                                channel_context[channel_id]["digit"] = existing + digit
                            else:
                                pass
                        elif msg.type == WSMsgType.ERROR:
                            log.error("WebSocket error")
                        elif msg.type == WSMsgType.CLOSED:
                            log.warning("WebSocket closed, reconnecting shortly")
                            break
            except Exception as e:
                log.error(f"ARI WS connection failed: {e}, retrying in 5s")
                await asyncio.sleep(5)


async def handle_new_channel(session, stasis_event):
    channel = stasis_event.get("channel", {})
    channel_id = channel.get("id")
    
    # Give the channel a moment to be fully initialized
    await asyncio.sleep(0.5)
    
    # Variables might not be in the StasisStart event, fetch them from the channel API
    variables = channel.get("variables") or {}
    log.info(f"[{channel_id}] Initial variables from StasisStart event: {variables}")
    
    # Try multiple approaches to get variables
    attempts = 0
    max_attempts = 5
    
    while not variables and attempts < max_attempts:
        attempts += 1
        log.info(f"[{channel_id}] Attempt {attempts}/{max_attempts} to fetch variables")
        
        # Method 1: Get from channel info
        try:
            channel_info = await rest_get(session, f"/channels/{channel_id}")
            if isinstance(channel_info, dict):
                variables = channel_info.get("variables") or {}
                if variables:
                    log.info(f"[{channel_id}] Fetched variables from channel API: {variables}")
                    break
                else:
                    log.debug(f"[{channel_id}] Channel info: {channel_info}")
            else:
                log.warning(f"[{channel_id}] Channel API returned non-dict: {channel_info}")
        except Exception as e:
            log.error(f"[{channel_id}] Failed to fetch channel info: {e}")
        
        # Method 2: Try individual variable requests (more reliable)
        temp_vars = {}
        for var_name in ["flow_url", "CUSTOM_VAR_NAME", "ANOTHER_VAR"]:
            try:
                var_info = await rest_get(session, f"/channels/{channel_id}/variable", params={"variable": var_name})
                if isinstance(var_info, dict):
                    if "value" in var_info:
                        temp_vars[var_name] = var_info["value"]
                        log.info(f"[{channel_id}] Got variable {var_name}={var_info['value']}")
                    else:
                        log.debug(f"[{channel_id}] Variable {var_name} response: {var_info}")
                elif isinstance(var_info, str) and var_info.strip() and "not found" not in var_info.lower():
                    # Sometimes ARI returns just the value as a string
                    temp_vars[var_name] = var_info.strip()
                    log.info(f"[{channel_id}] Got variable {var_name}={var_info.strip()} (string response)")
            except Exception as e:
                log.debug(f"[{channel_id}] Variable {var_name} not found: {e}")
        
        if temp_vars:
            variables = temp_vars
            log.info(f"[{channel_id}] Got variables from individual requests: {variables}")
            break
        
        # Method 3: Try to set and then get variables (for debugging)
        if attempts == 3:
            log.info(f"[{channel_id}] Attempting to set a test variable to verify variable API works")
            try:
                await rest_post(session, f"/channels/{channel_id}/variable", params={"variable": "test_var", "value": "test_value"})
                test_var = await rest_get(session, f"/channels/{channel_id}/variable", params={"variable": "test_var"})
                log.info(f"[{channel_id}] Test variable result: {test_var}")
            except Exception as e:
                log.warning(f"[{channel_id}] Could not set/get test variable: {e}")
        
        # Wait a bit before next attempt
        if attempts < max_attempts:
            await asyncio.sleep(1.0)
    
    # If we still don't have variables, check if they might be in the StasisStart args
    if not variables:
        args = stasis_event.get('args', [])
        if args:
            log.info(f"[{channel_id}] Checking StasisStart args for variables: {args}")
            for arg in args:
                if '=' in str(arg):
                    key, value = str(arg).split('=', 1)
                    variables[key] = value
                    log.info(f"[{channel_id}] Found variable in args: {key}={value}")
    
    # Alternative approach: look for the variables in the channel name or other fields
    if not variables:
        log.warning(f"[{channel_id}] Could not find any variables, using defaults")
        # Check if there are any hints in the channel object itself
        channel_vars = channel.get("channelvars", {})
        if channel_vars:
            variables.update(channel_vars)
            log.info(f"[{channel_id}] Found variables in channelvars field: {channel_vars}")
    
    raw_flow = variables.get("flow_url", "")
    flow_url = unquote(raw_flow) if raw_flow else f"http://localhost:{FLOW_PORT}/flows/welcome.xml"
    log.info(f"[{channel_id}] Resolved flow_url: {flow_url}")
    log.info(f"[{channel_id}] Full channel object on StasisStart: {channel}")
    log.info(f"[{channel_id}] Final variables: {variables}")

    try:
        flow_dict = await fetch_and_parse_xml(flow_url)
    except Exception as e:
        log.error(f"[{channel_id}] Failed to load flow: {e}")
        await hangup_channel(session, channel_id)
        return

    try:
        await execute_flow(session, {"channel": channel}, flow_dict)
    except Exception as e:
        log.error(f"[{channel_id}] Error executing flow: {e}")
    finally:
        await hangup_channel(session, channel_id)
        channel_context.pop(channel_id, None)


# === HTTP handlers ===
async def flows_handler(request):
    filename = request.match_info.get("filename")
    if not filename:
        return web.Response(status=400, text="missing filename")
    path = os.path.join(FLOW_DIR, filename)
    if not os.path.isfile(path):
        return web.Response(status=404, text="not found")
    return web.FileResponse(path)


async def audio_proxy_handler(request):
    """
    Proxy and transcode a remote audio URL into ulaw WAV for Asterisk.
    Example usage in XML: <Play src="http://yourhost:8000/audio_proxy?url=https%3A%2F%2Fyour.host%2Faudio.mp3"/>
    """
    raw = request.query.get("url")
    if not raw:
        return web.Response(status=400, text="missing url")
    target = unquote(raw)

    ffmpeg_cmd = [
        "ffmpeg",
        "-i", target,
        "-f", "wav",
        "-ar", "8000",
        "-ac", "1",
        "-c:a", "pcm_mulaw",
        "pipe:1"
    ]

    proc = await asyncio.create_subprocess_exec(
        *ffmpeg_cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL
    )

    headers = {
        "Content-Type": "audio/wav"
    }
    response = web.StreamResponse(status=200, headers=headers)
    await response.prepare(request)

    try:
        while True:
            chunk = await proc.stdout.read(4096)
            if not chunk:
                break
            await response.write(chunk)
    finally:
        if proc.returncode is None:
            proc.kill()
        await response.write_eof()
    return response


async def start_flow_handler(request):
    try:
        data = await request.json()
    except:
        return web.json_response({"error": "invalid json"}, status=400)

    for field in ("flow", "callerid", "to", "provider", "prefix"):
        if field not in data:
            return web.json_response({"error": f"missing {field}"}, status=400)

    flow_xml = data["flow"]
    callerid = data["callerid"]
    to_number = data["to"]
    provider = data["provider"]
    prefix = data["prefix"]
    user_vars = data.get("variables", {})

    if not isinstance(user_vars, dict):
        return web.json_response({"error": "variables must be an object/dict"}, status=400)

    # persist flow XML
    flow_id = str(uuid.uuid4())
    filename = f"{flow_id}.xml"
    path = os.path.join(FLOW_DIR, filename)
    if not flow_xml.strip().startswith("<?xml"):
        flow_xml = "<?xml version=\"1.0\"?>\n" + flow_xml
    try:
        with open(path, "w") as f:
            f.write(flow_xml)
    except Exception as e:
        log.error(f"Failed writing flow: {e}")
        return web.json_response({"error": "failed to save flow"}, status=500)

    # build flow_url
    host = request.headers.get("Host", f"127.0.0.1:{FLOW_PORT}")
    flow_url = f"http://{host}/flows/{filename}"

    from urllib.parse import quote

    # merge custom vars
    final_vars = {k: str(v) for k, v in user_vars.items()}

    # encode flow_url value so it survives parsing in the comma-separated list
    encoded_flow_url = quote(flow_url, safe="")  # e.g., http%3A%2F%2F...
    final_vars["flow_url"] = encoded_flow_url

    # build comma-separated string: KEY=val,OTHER=val,flow_url=encoded_url
    variables_str = ",".join(f"{k}={v}" for k, v in final_vars.items())

    # endpoint
    endpoint_number = f"{prefix}{to_number}"
    endpoint = f"SIP/{provider}/{endpoint_number}"

    log.info(f"Originate call params: endpoint={endpoint} callerId={callerid} variables={variables_str}")

    async with ClientSession(auth=auth) as session:
        params = {
            "endpoint": endpoint,
            "app": ARI_APP,
            "callerId": callerid,
            "variables": variables_str,
        }
        async with session.post(f"{ARI_BASE}/channels", params=params) as resp:
            text = await resp.text()
            if resp.status >= 300:
                log.error(f"Originate failed {resp.status} {text}")
                return web.json_response({"error": "originate failed", "details": text}, status=500)
            try:
                body = await resp.json(content_type=None)
            except:
                body = text

    return web.json_response({
        "message": "call originated",
        "flow_id": flow_id,
        "flow_url": flow_url,
        "ari": body
    }, status=201)


# === HTTP server bootstrap ===
async def start_http():
    app = web.Application()
    app.router.add_post("/start_flow", start_flow_handler)
    app.router.add_get("/flows/{filename}", flows_handler)
    app.router.add_get("/audio_proxy", audio_proxy_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", FLOW_PORT)
    await site.start()
    log.info(f"HTTP API + flow server listening on 0.0.0.0:{FLOW_PORT}")


# === Main ===
async def main():
    await start_http()
    await ari_event_listener()


if __name__ == "__main__":
    try:
        loop = asyncio.get_event_loop()
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        log.info("Shutting down")
    finally:
        if not loop.is_closed():
            loop.close()