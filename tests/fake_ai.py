"""A fake OpenAI-style server standing in for Gemini, Groq and Ollama in tests."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# behaviour per provider path: "ok", "429day", "500", "401", "400json", "plain",
# "503" (always overloaded), "503main" (only the default Gemini model is overloaded),
# "429:<model>" (that model is over its per-minute limit), "403" (blocked from here),
# "models:<model>=<code>,<model>=..." (each of these models answers with that error; "key", "refused" and "hang" too),
# "402:<model>" (GigaChat: that model's free allowance is used up), "blacklist" (GigaChat's filter),
# "cutsummary:<n>" (a summary with less room than n tokens is cut off),
# "say:<text>" (answers exactly that), "slow" (answers after a moment). GigaChat's login is the path "gigalogin".
MAIN_MODEL = "gemini-3.1-flash-lite"
MODELS = ["models/gemini-3.1-flash-lite", "models/gemini-2.5-flash", "models/gemini-3.5-flash-preview",
          "models/gemini-2.5-flash-preview-tts", "models/gemini-2.5-flash-image", "models/gemini-flash-latest",
          "models/text-embedding-004", "models/gemini-2.5-pro"]
BEHAVIOUR = {}
LOCK = threading.Lock()
CALLS = []
AUTH = []          # (provider path, Authorization header or None)
GIGA_KEY = "MDEyMzQ1Njc6c2VjcmV0LXNlY3JldA=="      # base64 of "01234567:secret-secret"
GIGA_LOGINS = []   # (form, RqUID, content type) of every login
GIGA_PASSES = set()   # passes that work now
EMPTY = {}         # provider path -> list of ways its next answers are empty (see _empty)
RUNNING = {"now": 0, "most": 0}


class FakeAI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        name = self.path.strip("/").split("/")[0]
        CALLS.append((name, {"GET": self.path}))
        if self.path.rstrip("/").endswith("/models"):
            return self._send(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in MODELS]})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        name = self.path.strip("/").split("/")[0]
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        if name == "gigalogin":
            return self._giga_login(raw)
        body = json.loads(raw)
        CALLS.append((name, body))
        AUTH.append((name, self.headers.get("Authorization")))
        mode = BEHAVIOUR.get(name, "ok")
        if name == "giga":
            if (self.headers.get("Authorization") or "").replace("Bearer ", "", 1) not in GIGA_PASSES:
                return self._send(401, {"status": 401, "message": "Unauthorized"})
            if mode.startswith("402:") and body.get("model") == mode[4:]:
                return self._send(402, {"status": 402, "message": "Payment Required"})
            if mode == "blacklist":
                return self._send(200, {"choices": [{"finish_reason": "blacklist", "message": {
                    "role": "assistant", "content": "Не люблю менять тему разговора, но вот сейчас тот самый случай."}}]})
        if mode == "slow":
            with LOCK:
                RUNNING["now"] += 1
                RUNNING["most"] = max(RUNNING["most"], RUNNING["now"])
            time.sleep(0.15)
            with LOCK:
                RUNNING["now"] -= 1
        if mode.startswith("429:") and body.get("model") == mode[4:]:
            return self._send(429, {"message": "API rate limit exceeded"})
        if mode.startswith("models:"):
            code = dict(m.split("=") for m in mode[len("models:"):].split(",")).get(body.get("model"))
            if code == "key":
                return self._send(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})
            if code == "refused":
                return self._send(200, {"choices": [{"finish_reason": "blacklist", "message": {"content": "No."}}]})
            if code == "empty":
                return self._send(200, self._empty("nothing"))
            if code == "hang":
                return time.sleep(1)       # takes the question, then no answer in time
            if code == "garbled":
                return self._send(200, ["?"])
            if code:
                return self._send(int(code), {"error": {"message": "Quota exceeded: requests per day" if code == "429" else "x"}})
        if mode == "403":
            return self._send(403, {"message": "Forbidden"})
        if mode == "429day":
            return self._send(429, {"error": {"message": "Quota exceeded: requests per day"}})
        if mode == "500":
            return self._send(500, {"error": "boom"})
        if mode == "503" or (mode == "503main" and body.get("model") == MAIN_MODEL):
            return self._send(503, {"error": {"code": 503, "message": "The model is overloaded. Please try again later.",
                                              "status": "UNAVAILABLE"}})
        if mode == "401":
            return self._send(401, {"error": "API key not valid"})
        if mode == "400json" and "response_format" in body:
            return self._send(400, {"error": "response_format not supported"})
        if EMPTY.get(name):
            return self._send(200, self._empty(EMPTY[name].pop(0)))
        user = body["messages"][-1]["content"]
        system = body["messages"][0]["content"] if len(body["messages"]) > 1 else ""
        if mode.startswith("say:"):
            content = mode[4:]
        elif "inner thoughts" in system and mode not in ("plain",):
            content = json.dumps({"thought": "Thought from %s: I should call Mom." % name, "mood": "sad"})
        elif "Summarize" in user and mode.startswith("cutsummary:") and body["max_tokens"] < int(mode[11:]):
            return self._send(200, self._empty("say:They are old friends who"))
        elif "Summarize" in user:
            content = "They are old friends who joke a lot."
        elif mode == "plain":
            content = "Oh, hi! Nice to see you."
        else:
            content = "```json\n" + json.dumps({
                "actor_line": "Why did the chicken cross the road?",
                "reply": "Reply from %s" % name, "mood": "Playful", "action": "laugh"}) + "\n```"
        self._send(200, {"choices": [{"message": {"role": "assistant", "content": content}}]})

    @staticmethod
    def _empty(kind):
        """The ways an AI can answer without saying anything."""
        if kind == "no choices":
            return {"choices": []}
        if kind == "filter":
            return {"choices": [{"finish_reason": "content_filter", "index": 0}]}
        if kind.startswith("raw:"):
            return json.loads(kind[4:])
        if kind.startswith("say:"):
            return {"choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": kind[4:]}}]}
        content, reason = {"nothing": ("", "stop"), "null": (None, "stop"), "length": (None, "length"),
                           "blank": ('{"actor_line": "", "reply": "", "thought": " ", "mood": "happy"}', "stop"),
                           "dots": ('{"reply": "...", "thought": "\u2026"}', "stop"), "{}": ("{}", "stop"),
                           "cut": ('```json\n{"actor_line": "Hi", "rep', "length")}[kind]
        return {"choices": [{"finish_reason": reason, "message": {"role": "assistant", "content": content}}]}

    def _giga_login(self, raw):
        GIGA_LOGINS.append((raw.decode(), self.headers.get("RqUID"), self.headers.get("Content-Type")))
        if self.headers.get("Authorization") != "Basic " + GIGA_KEY:
            return self._send(400, {"code": 4, "message": "Can't decode 'Authorization' header"})
        new = "pass-%d" % len(GIGA_LOGINS)
        GIGA_PASSES.add(new)
        self._send(200, {"access_token": new, "expires_at": 1706026848841})

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def start():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def start_tls(cert, key, chain=None, only_tls12=False):
    """The same fake AI over https, for testing the mod's own TLS client."""
    import ssl
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAI)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    if only_tls12:
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    certfile = cert
    if chain:
        import tempfile
        fd, certfile = tempfile.mkstemp(suffix=".pem")
        with open(fd, "w") as fh:
            fh.write(open(cert).read() + open(chain).read())
    ctx.load_cert_chain(certfile, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def settings_text(port, gemini="AIzaFAKEKEY_0123456789", groq="gsk_FAKEKEY_0123456789",
                  ollama="yes", extra=""):
    base = "http://127.0.0.1:%d" % port
    return (
        "gemini_key = %s\ngroq_key = %s\nlanguage = English\nuse_ollama = %s\n"
        "gemini_url = %s/gemini\ngroq_url = %s/groq\nollama_url = %s/ollama\n"
        "zai_url = %s/zai\nfree_url = %s/free\n"
        "gigachat_url = %s/giga/v1\ngigachat_login_url = %s/gigalogin/api/v2/oauth\n%s"
    ) % (gemini, groq, ollama, base, base, base, base, base, base, base, extra)
