"""Minimal HTTP/1.1 client used for all AI requests.

https uses the game's ssl module when it exists; The Sims 4 ships without it,
so normally Simulka's own TLS 1.3 client (tls.py) is used, with the
bundled root certificates. http (local Ollama) uses a plain socket.

Sber's GigaChat servers are the exception: their certificates come from Russia's
own authority, and the login server only speaks TLS 1.2. Both are allowed for
those two hosts only, so no other connection gets any weaker.
"""
import os
import socket
import time

from simulka import core

FORCE_OWN_TLS = [False]       # tests: use tls.py even where ssl exists
ROOTS_PEM_OVERRIDE = [None]   # tests: trust these roots instead of the bundled ones

SBER_HOSTS = {"ngw.devices.sberbank.ru", "api.giga.chat"}   # also trust rucacert.pem
TLS12_HOSTS = {"ngw.devices.sberbank.ru"}                    # TLS 1.2 allowed

_roots = [None]
_sber_roots = [None]
_ssl_ctx = [None, None]       # (context, error)
_sber_ctx = [None]


class WebError(Exception):
    reached = False            # True: the server was there, but didn't answer properly or in time


def bundled_roots_pem(name="cacert.pem"):
    try:
        import pkgutil
        data = pkgutil.get_data("simulka", name)
        if data:
            return data.decode("ascii")
    except Exception:
        pass
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
    if os.path.exists(p):
        with open(p, "r") as fh:
            return fh.read()
    return None


def game_ssl():
    """The game's ssl context, or None (the usual case in The Sims 4)."""
    if FORCE_OWN_TLS[0]:
        return None
    if _ssl_ctx[0] is None and _ssl_ctx[1] is None:
        try:
            import ssl
            pem = ROOTS_PEM_OVERRIDE[0] or bundled_roots_pem()
            _ssl_ctx[0] = ssl.create_default_context(cadata=pem) if pem else ssl.create_default_context()
        except Exception as e:
            _ssl_ctx[1] = "%s: %s" % (type(e).__name__, e)
    return _ssl_ctx[0]


def _game_ssl_for(host):
    ctx = game_ssl()
    if ctx is None or host not in SBER_HOSTS:
        return ctx
    if _sber_ctx[0] is None:
        import ssl
        _sber_ctx[0] = ssl.create_default_context(cadata=_sber_pem())
    return _sber_ctx[0]


def _sber_pem():
    return "\n".join(p for p in (ROOTS_PEM_OVERRIDE[0] or bundled_roots_pem(),
                                 bundled_roots_pem("rucacert.pem")) if p)


def _roots_for(host):
    if host not in SBER_HOSTS:
        return own_roots()
    from simulka import x509
    if _sber_roots[0] is None:
        _sber_roots[0] = x509.RootStore(_sber_pem())
    return _sber_roots[0]


def own_roots():
    from simulka import x509
    if _roots[0] is None:
        pem = ROOTS_PEM_OVERRIDE[0] or bundled_roots_pem()
        if not pem:
            raise WebError("the mod's certificate list (cacert.pem) is missing - reinstall Simulka AI")
        _roots[0] = x509.RootStore(pem)
    return _roots[0]


def secure_method():
    """('game', None) / ('simulka', None) / (None, error) - for the connection check."""
    if game_ssl() is not None:
        return "game", None
    try:
        from simulka import crypto
        k = bytes.fromhex("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4")
        u = bytes.fromhex("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c")
        if crypto.x25519(k, u).hex() != "c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552":
            return None, "self-test failed"
        if own_roots().count < 1:
            return None, "certificate list is damaged"
        return "simulka", None
    except Exception as e:
        core.log_error("secure connections self-test failed")
        return None, "%s: %s" % (type(e).__name__, e)


def _split_url(url):
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise WebError("bad address: %s" % url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return parts.scheme, parts.hostname, port, path


def _proxy_for(scheme, host):
    """Honours HTTPS_PROXY / NO_PROXY like urllib did (rare on gaming PCs, used by the tests)."""
    if scheme != "https":
        return None
    proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
    if not proxy:
        return None
    no_proxy = os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or ""
    for entry in no_proxy.split(","):
        entry = entry.strip().lstrip("*").lstrip(".")
        if entry and (host == entry or host.endswith("." + entry)):
            return None
    from urllib.parse import urlsplit
    p = urlsplit(proxy if "://" in proxy else "http://" + proxy)
    if p.scheme != "http" or not p.hostname:
        return None
    return p.hostname, p.port or 80


def _read_until(sock, marker, limit=65536):
    data = b""
    while marker not in data:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
        if len(data) > limit:
            raise WebError("answer headers too long")
    return data


def _connect(scheme, host, port, timeout):
    proxy = _proxy_for(scheme, host)
    try:
        if proxy:
            sock = socket.create_connection(proxy, timeout)
            sock.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n" % (host, port, host, port)).encode("ascii"))
            head = _read_until(sock, b"\r\n\r\n")
            status = head.split(b"\r\n", 1)[0].split()
            if len(status) < 2 or status[1] != b"200":
                sock.close()
                raise WebError("proxy refused the connection (%s)" % b" ".join(status[1:]).decode("ascii", "replace"))
            extra = head.split(b"\r\n\r\n", 1)[1]
            if extra:
                sock.close()
                raise WebError("unexpected data from the proxy")
        else:
            sock = socket.create_connection((host, port), timeout)
    except socket.gaierror:
        raise WebError("can't find %s - is the PC online?" % host)
    except socket.timeout:
        raise WebError("%s took too long to answer" % host)
    except ConnectionRefusedError:
        raise WebError("nothing is listening at %s:%d" % (host, port), )
    except OSError as e:
        raise WebError("can't connect to %s (%s)" % (host, e))
    if scheme != "https":
        return sock
    ctx = _game_ssl_for(host)
    if ctx is not None:
        try:
            return ctx.wrap_socket(sock, server_hostname=host)
        except Exception as e:
            sock.close()
            raise WebError("secure connection to %s failed (%s)" % (host, e))
    from simulka import tls
    try:
        return tls.TLSClient(sock, host, _roots_for(host), allow_tls12=host in TLS12_HOSTS).handshake()
    except tls.TLSError as e:
        sock.close()
        raise WebError("secure connection to %s failed: %s" % (host, e))
    except socket.timeout:
        sock.close()
        raise WebError("%s took too long to answer" % host)
    except OSError as e:
        sock.close()
        raise WebError("connection to %s was cut (%s)" % (host, e))


class _Stream(object):
    def __init__(self, sock):
        self.sock = sock
        self.buf = b""
        self.eof = False

    def _fill(self):
        if self.eof:
            return False
        chunk = self.sock.recv(65536)
        if not chunk:
            self.eof = True
            return False
        self.buf += chunk
        return True

    def line(self):
        while b"\r\n" not in self.buf:
            if not self._fill():
                raise WebError("the answer was cut off")
        line, self.buf = self.buf.split(b"\r\n", 1)
        return line

    def exact(self, n):
        while len(self.buf) < n:
            if not self._fill():
                raise WebError("the answer was cut off")
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def rest(self):
        while self._fill():
            pass
        out, self.buf = self.buf, b""
        return out


def _read_response(sock, method):
    st = _Stream(sock)
    while True:
        status_line = st.line()
        parts = status_line.split(None, 2)
        if len(parts) < 2 or not parts[0].startswith(b"HTTP/"):
            raise WebError("not a web answer")
        status = int(parts[1])
        headers = {}
        while True:
            line = st.line()
            if not line:
                break
            if b":" in line:
                k, v = line.split(b":", 1)
                headers[k.strip().decode("latin-1").lower()] = v.strip().decode("latin-1")
        if status != 100:
            break
    if method == "HEAD" or status in (204, 304):
        return status, headers, b""
    if "chunked" in headers.get("transfer-encoding", "").lower():
        body = b""
        while True:
            size = int(st.line().split(b";")[0].strip() or b"0", 16)
            if size == 0:
                while st.line():
                    pass
                break
            body += st.exact(size)
            st.exact(2)
        return status, headers, body
    if "content-length" in headers:
        return status, headers, st.exact(int(headers["content-length"]))
    return status, headers, st.rest()


def request(method, url, body=None, headers=None, timeout=60):
    """Returns (status, headers, body_bytes). Raises WebError if the server can't be reached."""
    scheme, host, port, path = _split_url(url)
    start = time.time()
    sock = _connect(scheme, host, port, timeout)
    try:
        lines = ["%s %s HTTP/1.1" % (method, path),
                 "Host: %s" % (host if port in (80, 443) else "%s:%d" % (host, port)),
                 "User-Agent: Simulka", "Accept: application/json",
                 "Accept-Encoding: identity", "Connection: close"]
        for k, v in (headers or {}).items():
            lines.append("%s: %s" % (k, v))
        if body is not None:
            lines.append("Content-Length: %d" % len(body))
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + (body or b""))
        try:
            return _read_response(sock, method)
        except WebError:
            raise
        except socket.timeout:
            raise WebError("%s took too long to answer (%.0fs)" % (host, time.time() - start))
        except Exception as e:
            raise WebError("the answer from %s was cut off (%s)" % (host, e))
    except WebError as e:
        e.reached = True
        raise
    finally:
        try:
            sock.close()
        except Exception:
            pass
