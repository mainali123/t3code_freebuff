#!/usr/bin/env python3
"""ACP agent for T3 Code that drives the Freebuff terminal app in a hidden
terminal (one Freebuff process per chat), types each prompt and reads the
reply off the screen. Freebuff has no headless/API mode, so this is a
screen-reading bridge and may need fixes when Freebuff's layout changes."""
import json, os, re, select, sys, threading, time, uuid
import pyte, ptyprocess

import shutil
FREEBUFF = os.environ.get("FREEBUFF_BIN") or shutil.which("freebuff") or "/usr/bin/freebuff"
W, H = 160, 400
DATA = os.environ.get("FREEBUFF_ACP_HOME") or os.path.expanduser("~/.local/share/freebuff-acp")
LOG = os.path.join(DATA, "adapter.log")
out_lock = threading.Lock()

def log(*a):
    try:
        with open(LOG, "a") as f: f.write(time.strftime("%H:%M:%S ") + " ".join(map(str, a)) + "\n")
    except Exception: pass

def send(m):
    with out_lock:
        sys.stdout.write(json.dumps(m) + "\n"); sys.stdout.flush()
def reply(i, r): send({"jsonrpc": "2.0", "id": i, "result": r})
def error(i, c, m): send({"jsonrpc": "2.0", "id": i, "error": {"code": c, "message": m}})
def chunk(sid, text):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid,
          "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}})

FOOTER = re.compile(r"⎘\s*•\s*[\d.]+\s*(ms|s|m)\b.*△▽")
STAMP = re.compile(r"^\s{1,4}\[\d{1,2}:\d{2}\s?(AM|PM)?\]\s*$")
INPUT_TOP = re.compile(r"^╭─")

class Freebuff:
    def __init__(self, cwd):
        self.cwd = cwd
        self.scr = pyte.Screen(W, H); self.stream = pyte.ByteStream(self.scr)
        self.lock = threading.Lock()
        self.p = ptyprocess.PtyProcess.spawn([FREEBUFF, "--cwd", cwd], cwd=cwd, dimensions=(H, W),
                                             env=dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor"))
        threading.Thread(target=self._reader, daemon=True).start()
        self.ready = self._wait(lambda L: any("Enter a coding task" in l for l in L), 60)
        log("spawned", cwd, "ready", self.ready)

    def _reader(self):
        while True:
            try:
                r, _, _ = select.select([self.p.fd], [], [], 0.5)
                if r:
                    data = os.read(self.p.fd, 65536)
                    if not data: break
                    with self.lock: self.stream.feed(data)
            except OSError: break

    def lines(self):
        with self.lock: return [l.rstrip() for l in self.scr.display]

    def _wait(self, cond, timeout):
        end = time.time() + timeout
        while time.time() < end:
            if cond(self.lines()): return True
            if not self.p.isalive(): return False
            time.sleep(0.3)
        return False

    def type_prompt(self, text):
        # Freebuff's input box: newlines would submit early, so flatten them.
        flat = re.sub(r"\s*\n\s*", " ", text).strip()
        self.p.write(flat.encode()); time.sleep(0.4); self.p.write(b"\r")

    def turn_region(self, L, n_footers_before):
        """Text of the newest reply: after the last timestamp+prompt, before its footer/input box."""
        stamps = [i for i, l in enumerate(L) if STAMP.match(l)]
        if not stamps: return None, False
        start = stamps[-1] + 1
        # skip Freebuff's echo of the user message; the echo ends with the copy icon ⎘
        j = start
        end_input = next((k for k in range(start, len(L)) if INPUT_TOP.match(L[k])), len(L))
        echo_end = next((k for k in range(start, end_input) if L[k].rstrip().endswith("⎘") and not FOOTER.search(L[k])), None)
        if echo_end is not None: j = echo_end + 1
        elif j < len(L): j += 1
        end = next((k for k in range(j, len(L)) if INPUT_TOP.match(L[k])), len(L))
        foot = next((k for k in range(j, end) if FOOTER.search(L[k])), None)
        body = L[j:foot if foot is not None else end]
        # drop the status line just above the input box ("1h left · ...") when no footer yet
        body = [b for b in body if not re.search(r"\bleft · [\d.]+K", b) and "End session" not in b]
        return body, foot is not None

    def run(self, text, emit, cancel):
        """Send a prompt; call emit(segment) for each thinking/step/message block as it settles."""
        self.type_prompt(text)
        time.sleep(1.5)
        emitted = 0; t0 = time.time(); confirmed = 0
        def segs():
            body, done = self.turn_region(self.lines(), 0)
            if body is None: return None, False
            return parse_segments([l[2:] if l.startswith("  ") else l for l in body]), done
        while True:
            if confirmed < 3 and any(("Enter: confirm and send" in l or "Enter: take over" in l) for l in self.lines()):
                self.p.write(b"\r"); confirmed += 1; time.sleep(1.5); continue
            if cancel.is_set():
                self.p.write(b"\x1b"); return "cancelled"
            if not self.p.isalive():
                emit(("message", "", "[Freebuff exited]")); return "end_turn"
            sg, done = segs()
            if sg is not None:
                if done:
                    time.sleep(0.8); sg, _ = segs()
                    for x in sg[emitted:]: emit(x)
                    return "end_turn"
                # every block except the last one is finished on screen; send those now
                while emitted < len(sg) - 1:
                    emit(sg[emitted]); emitted += 1
            if time.time() - t0 > 1800:
                emit(("message", "", "[timed out waiting for Freebuff]")); return "end_turn"
            time.sleep(0.5)


    def current_model(self):
        for l in self.lines():
            if "/model to change" in l:
                head = l.split(" · ")[0].strip()
                hits = [n for n in MODEL_NAMES if head == n or head.startswith(n + " ")]
                return max(hits, key=len) if hits else head
        return None

    def select_model(self, name):
        if self.current_model() == name: return True
        self.p.write(b"/model"); time.sleep(0.5); self.p.write(b"\r")
        if not self._wait(lambda L: any("choose model" in l for l in L), 15): return False
        time.sleep(0.8)
        L = self.lines(); rows = []; cur = None
        for k, l in enumerate(L):
            if l.lstrip().startswith("┌") and k + 1 < len(L):
                m = re.match(r"\s*│\s(›|\s)\s(.+?)\s*│?$", L[k + 1])
                if m:
                    label = m.group(2)
                    nm = re.split(r"\s+[•·]\s+", label)[0].strip()
                    if m.group(1) == "›": cur = len(rows)
                    rows.append(nm)
        log("menu rows", rows, "cur", cur)
        if name not in rows or cur is None:
            self.p.write(b"\x1b"); return False
        diff = rows.index(name) - cur
        key = b"\x1b[B" if diff > 0 else b"\x1b[A"
        for _ in range(abs(diff)): self.p.write(key); time.sleep(0.08)
        time.sleep(0.3); self.p.write(b"\r")
        ok = self._wait(lambda L: self.current_model() == name, 10)
        log("select", name, ok)
        return ok

    def close(self):
        try: self.p.terminate(force=True)
        except Exception: pass


# Exactly as listed in Freebuff's /model menu (order matters for menu navigation fallback).
MODELS = [
 ("DeepSeek V4.1 Flash Efficient", "Standard 1x · low · Cheapest · Images · New · Promotional · Recommended"),
 ("Beam 1.0", "Standard 1x · high · Reflection · coding · New · May use data for AI training"),
 ("Nemotron 3.5 Lightning", "Standard 1x · high · Fast · May use data for AI training"),
 ("Flint 1.0", "Standard 1x · high · Recursive · coding · May use data for AI training"),
 ("Glyph Cluster", "Standard 1x · high · Stealth preview · prompts/outputs may be retained for training"),
 ("Solar Pro 4", "Standard 1x · Upstage flagship · Promotional · May use data for AI training"),
 ("Solar Mini 4", "Standard 1x · Fast and light · Promotional · May use data for AI training"),
 ("DeepSeek V4.1 Flash", "Premium 2–3x · high · Steady speed · Images"),
 ("DeepSeek V4.1 Flash Fast", "Premium 2–3x · high · Fastest · Images"),
 ("GPT-6 Luna", "Premium 2–3x · high · Strong all-around · Images"),
 ("Muse Spark 1.3", "Premium 2–3x · high · Falls back when busy"),
 ("Claude Haiku 5.5", "Premium 2–3x · 100k context · medium · Anthropic · fast · Images"),
 ("Muse Ember", "Premium 2–3x · medium · Meta · fast · Images · New"),
 ("GPT-6.1 Terra", "Premium 2–3x · medium · OpenAI · 2 sessions a day · Images"),
]
DEFAULT_MODEL = MODELS[0][0]
MODEL_NAMES = [m[0] for m in MODELS]

def label(n, d):
    return f"{n} ({'paid' if d.startswith('Premium') else 'free'})"
def models_payload(cur):
    return {"currentModelId": cur, "availableModels": [{"modelId": n, "name": label(n, d), "description": d} for n, d in MODELS]}
def config_payload(cur):
    return [{"type": "select", "id": "model", "name": "Model", "category": "model", "currentValue": cur,
             "options": [{"value": n, "name": label(n, d), "description": d} for n, d in MODELS]}]

QUOTA = os.path.join(DATA, "quota.json")
def parse_status(lines):
    """Read Freebuff's on-screen counters: daily hours, session time left, context tokens."""
    txt = "\n".join(lines); st = {}
    m = re.search(r"([\d.]+)/([\d.]+) hours remaining", txt)
    if m: st["dailyLeftH"], st["dailyTotalH"] = float(m.group(1)), float(m.group(2))
    m = re.search(r"(?:(\d+)h\s*)?(\d+)m left", txt)
    if m: st["sessionLeftMin"] = int(m.group(1) or 0) * 60 + int(m.group(2))
    m = re.search(r"([\d.]+)([KM]?) \((\d+)%\)", txt)
    if m:
        used = float(m.group(1)) * {"": 1, "K": 1e3, "M": 1e6}[m.group(2)]; pct = int(m.group(3))
        st["ctxUsed"] = int(used); st["ctxSize"] = int(used * 100 / pct) if pct else 0
    m = re.search(r"resets in (?:(\d+)h\s*)?(\d+)m", txt)
    if m: st["resetsAt"] = time.time() + (int(m.group(1) or 0) * 60 + int(m.group(2))) * 60
    return st

def save_quota(st, model):
    try:
        old = json.load(open(QUOTA))
    except Exception: old = {}
    old.update({k: v for k, v in st.items()}); old["model"] = model; old["updatedAt"] = time.time()
    json.dump(old, open(QUOTA, "w"))
    return old

sessions = {}

def handle(m):
    meth, i, params = m.get("method"), m.get("id"), m.get("params") or {}
    if meth == "initialize":
        reply(i, {"protocolVersion": 1, "agentCapabilities": {"loadSession": True,
              "sessionCapabilities": {"resume": {}, "close": {}},
              "promptCapabilities": {"image": False, "audio": False, "embeddedContext": True}},
              "authMethods": [], "agentInfo": {"name": "freebuff-acp", "version": "1.0"}})
    elif meth == "authenticate": reply(i, {})
    elif meth == "session/new":
        sid = "fb-" + uuid.uuid4().hex[:12]
        sessions[sid] = {"cwd": params.get("cwd") or os.getcwd(), "fb": None, "cancel": threading.Event(), "model": DEFAULT_MODEL}
        reply(i, {"sessionId": sid, "models": models_payload(DEFAULT_MODEL), "configOptions": config_payload(DEFAULT_MODEL)})
    elif meth in ("session/load", "session/resume"):
        # Reattach a T3 thread after restart. Freebuff's old screen session is gone, so a fresh
        # Freebuff chat starts on the next message (earlier Freebuff context isn't carried over).
        sid = params.get("sessionId")
        s = sessions.get(sid)
        if s is None:
            s = sessions[sid] = {"cwd": params.get("cwd") or os.getcwd(), "fb": None, "cancel": threading.Event(), "model": DEFAULT_MODEL}
        elif params.get("cwd"): s["cwd"] = params["cwd"]
        log(meth, sid)
        reply(i, {"models": models_payload(s["model"]), "configOptions": config_payload(s["model"])})
    elif meth == "session/prompt":
        threading.Thread(target=prompt, args=(i, params), daemon=True).start()
    elif meth == "session/cancel":
        s = sessions.get(params.get("sessionId"))
        if s: s["cancel"].set()
    elif meth == "session/close":
        s = sessions.pop(params.get("sessionId"), None)
        if s and s["fb"]: s["fb"].close()
        if i is not None: reply(i, {})
    elif meth in ("session/set_model", "session/set_config_option"):
        s = sessions.get(params.get("sessionId"))
        val = params.get("modelId") if meth == "session/set_model" else (params.get("value") if params.get("configId") == "model" else None)
        if s is not None and val in MODEL_NAMES: s["model"] = val
        cur = s["model"] if s else DEFAULT_MODEL
        if i is not None:
            reply(i, {} if meth == "session/set_model" else {"configOptions": config_payload(cur)})
    elif i is not None:
        if meth and meth.startswith("session/set"): reply(i, {})
        else: error(i, -32601, f"Method not found: {meth}")

HOST_TAGS = r"(?:runtime_info|pull_request_linking|workspace_folders|t3_context|system-reminder|system_reminder|agent_feedback|environment_context|user_instructions)"
def parse_segments(lines):
    """Split Freebuff's reply into ("thought"|"tool"|"message", title, text) blocks.
    '• Thinking ...' is reasoning, other '• X' bullets are steps; indented lines belong to the bullet."""
    out = []; cur = None
    def flush():
        nonlocal cur
        if cur:
            k, t, body = cur
            txt = "\n".join(body).strip("\n")
            if k != "message" or txt.strip(): out.append((k, t, txt))
        cur = None
    for l in lines:
        if l.startswith("• "):
            flush(); head = l[2:].strip()
            if head.startswith("Thinking"): cur = ["thought", "Thinking", [head[len("Thinking"):].strip()]]
            else: cur = ["tool", head, []]
        elif cur and cur[0] in ("thought", "tool") and (l.startswith("  ") or not l.strip()):
            cur[2].append(l[2:] if l.startswith("  ") else "")
        else:
            if not cur or cur[0] != "message": flush(); cur = ["message", "", []]
            cur[2].append(l)
    flush()
    return out

def tool_kind(title):
    t = title.lower()
    for k, words in (("edit", ("create", "edit", "write", "update", "modif", "delete", "patch")), ("read", ("read", "view", "open")),
                     ("search", ("search", "find", "grep", "glob", "list")), ("execute", ("run", "command", "terminal", "exec", "install", "test")),
                     ("fetch", ("fetch", "web", "http", "download"))):
        if any(w in t for w in words): return k
    return "other"

def clean_prompt(text):
    """Drop instruction blocks T3 Code adds for its own agents; keep only what the user wrote."""
    text = re.sub(r"<" + HOST_TAGS + r"\b[^>]*>.*?</" + HOST_TAGS + r">", "", text, flags=re.S)
    text = re.sub(r"<" + HOST_TAGS + r"\b[^>]*>.*\Z", "", text, flags=re.S)  # unterminated block
    return re.sub(r"\n{3,}", "\n\n", text).strip()

def prompt(i, params):
    sid = params["sessionId"]; s = sessions.get(sid)
    if not s:
        s = sessions[sid] = {"cwd": os.getcwd(), "fb": None, "cancel": threading.Event(), "model": DEFAULT_MODEL}
    text = []
    for b in params.get("prompt") or []:
        if b.get("type") == "text": text.append(b.get("text", ""))
        elif b.get("type") == "resource_link": text.append(f"@{b.get('uri','').removeprefix('file://')}")
        elif b.get("type") == "resource": text.append((b.get("resource") or {}).get("text", ""))
    raw = "\n".join(t for t in text if t).strip()
    text = clean_prompt(raw)
    log("prompt blocks", [b.get("type") for b in params.get("prompt") or []], "raw", len(raw), "clean", len(text), repr(text[:200]))
    if not text: return reply(i, {"stopReason": "end_turn"})
    try:
        if s["fb"] is None or not s["fb"].p.isalive():
            s["fb"] = Freebuff(s["cwd"])
            if not s["fb"].ready:
                tail = "\n".join(l for l in s["fb"].lines() if l.strip())[-1500:]
                chunk(sid, "Freebuff didn't reach its prompt. Screen:\n```\n" + tail + "\n```\n")
                s["fb"].close(); s["fb"] = None
                return reply(i, {"stopReason": "end_turn"})
        want = s.get("model") or DEFAULT_MODEL
        if s["fb"].current_model() != want and not s["fb"].select_model(want):
            chunk(sid, f"(Couldn't switch Freebuff to {want}; using {s['fb'].current_model()}.)\n\n")
        s["cancel"].clear()
        before = parse_status(s["fb"].lines()).get("ctxUsed", 0)
        outbuf = []
        def emit(seg):
            kind, title, body = seg; outbuf.append(body)
            if kind == "thought":
                send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": {
                    "sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": body}}}})
            elif kind == "tool":
                tc = {"sessionUpdate": "tool_call", "toolCallId": "fbt-" + uuid.uuid4().hex[:10], "title": title,
                      "kind": tool_kind(title), "status": "completed"}
                if body.strip(): tc["content"] = [{"type": "content", "content": {"type": "text", "text": body}}]
                send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": tc}})
            else:
                chunk(sid, body + "\n\n")
        stop = s["fb"].run(text, emit, s["cancel"])
        time.sleep(0.5)
        st = parse_status(s["fb"].lines()); q = save_quota(st, want)
        used = st.get("ctxUsed", before)
        out_tok = max(1, len("".join(outbuf)) // 4)
        in_tok = max(0, used - before - out_tok) or max(1, len(text) // 4)
        meta = {"freebuff": {k: q.get(k) for k in ("dailyLeftH", "dailyTotalH", "sessionLeftMin")}}
        if used:
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": {
                "sessionUpdate": "usage_update", "used": used, "size": st.get("ctxSize", 0),
                "cost": {"amount": 0, "currency": "USD"}, "_meta": meta}}})
        reply(i, {"stopReason": stop, "usage": {"totalTokens": in_tok + out_tok, "inputTokens": in_tok, "outputTokens": out_tok, "_meta": meta}})
    except Exception as e:
        log("prompt error", repr(e)); chunk(sid, f"Adapter error: {e}\n"); reply(i, {"stopReason": "end_turn"})

try:
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: msg = json.loads(line)
        except Exception: continue
        if "method" in msg: handle(msg)
finally:
    for s in sessions.values():
        if s["fb"]: s["fb"].close()
