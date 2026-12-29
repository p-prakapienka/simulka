"""A small TLS 1.3 client in pure Python, for game builds without the ssl module.

Supports what Google (Gemini) and Cloudflare (Groq) servers use: X25519 or
P-256 key exchange, AES-GCM or ChaCha20-Poly1305, ECDSA or RSA-PSS server
signatures. Certificates are checked against the bundled root list (x509.py).

TLS 1.2 is off unless the caller asks for it (allow_tls12), because one server
needs it: Sber's login server for GigaChat. Only its modern form is supported:
ECDHE key exchange with AES-GCM or ChaCha20-Poly1305.
"""
import socket
import struct
import time

from simulka import crypto, x509


class TLSError(Exception):
    pass


HRR_RANDOM = bytes.fromhex("cf21ad74e59a6111be1d8c021e65b891c2a211167abb8c5e079e09e2c8a8339c")

SUITES = {
    0x1303: ("chacha", 32, "sha256"),   # TLS_CHACHA20_POLY1305_SHA256 (fastest in pure Python)
    0x1301: ("aes", 16, "sha256"),      # TLS_AES_128_GCM_SHA256
    0x1302: ("aes", 32, "sha384"),      # TLS_AES_256_GCM_SHA384
}
SUITES_12 = {
    0xc02f: ("aes", 16, "sha256", "rsa"),       # TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256
    0xc030: ("aes", 32, "sha384", "rsa"),       # TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384
    0xcca8: ("chacha", 32, "sha256", "rsa"),    # TLS_ECDHE_RSA_WITH_CHACHA20_POLY1305_SHA256
    0xc02b: ("aes", 16, "sha256", "ecdsa"),     # the same three with an ECDSA certificate
    0xc02c: ("aes", 32, "sha384", "ecdsa"),
    0xcca9: ("chacha", 32, "sha256", "ecdsa"),
}
GROUP_X25519 = 0x001d
GROUP_P256 = 0x0017
GROUP_P384 = 0x0018   # TLS 1.2 only
SIG_SCHEMES = {
    0x0403: ("ecdsa", "sha256", "P-256"),
    0x0503: ("ecdsa", "sha384", "P-384"),
    0x0804: ("pss", "sha256", None),
    0x0805: ("pss", "sha384", None),
    0x0806: ("pss", "sha512", None),
}
# also listed so servers may send RSA PKCS#1 signed certificates
SIG_SCHEMES_OFFERED = [0x0403, 0x0503, 0x0804, 0x0805, 0x0806, 0x0401, 0x0501, 0x0601]
# TLS 1.2 servers may also sign the handshake itself with RSA PKCS#1
SIG_SCHEMES_12 = {0x0401: ("pkcs1", "sha256", None), 0x0501: ("pkcs1", "sha384", None),
                  0x0601: ("pkcs1", "sha512", None)}
# A server that knows TLS 1.3 ends its random with this when it is talked down to an older version
DOWNGRADE_MARKS = (b"DOWNGRD\x01", b"DOWNGRD\x00")

ALERTS = {0: "close notify", 10: "unexpected message", 20: "bad record mac", 40: "handshake failure",
          42: "bad certificate", 47: "illegal parameter", 50: "decode error", 51: "decrypt error",
          70: "protocol version", 71: "insufficient security", 80: "internal error",
          109: "missing extension", 112: "unrecognized name", 120: "no application protocol"}

CT_CCS, CT_ALERT, CT_HANDSHAKE, CT_APP = 20, 21, 22, 23


def _u8(b):
    return bytes([len(b)]) + b


def _u16(b):
    return struct.pack(">H", len(b)) + b


def _u24(b):
    return struct.pack(">I", len(b))[1:] + b


def _ext(kind, body):
    return struct.pack(">H", kind) + _u16(body)


class _Reader(object):
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n):
        if self.pos + n > len(self.data):
            raise TLSError("message from the server is cut short")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack(">H", self.take(2))[0]

    def u24(self):
        return int.from_bytes(self.take(3), "big")

    def vec8(self):
        return self.take(self.u8())

    def vec16(self):
        return self.take(self.u16())

    def vec24(self):
        return self.take(self.u24())

    def done(self):
        return self.pos >= len(self.data)


class _Keys(object):
    def __init__(self, suite, secret):
        kind, key_len, hash_name = SUITES[suite]
        self.secret = secret
        key = crypto.hkdf_expand_label(hash_name, secret, b"key", b"", key_len)
        self.iv = crypto.hkdf_expand_label(hash_name, secret, b"iv", b"", 12)
        self.aead = crypto.ChaCha20Poly1305(key) if kind == "chacha" else crypto.AESGCM(key)
        self.seq = 0

    def nonce(self):
        n = bytes(a ^ b for a, b in zip(self.iv, b"\x00\x00\x00\x00" + struct.pack(">Q", self.seq)))
        self.seq += 1
        return n


def prf12(hash_name, secret, label, seed, length):
    """The TLS 1.2 key derivation (RFC 5246, section 5)."""
    seed = label + seed
    out, a = b"", seed
    while len(out) < length:
        a = crypto.hmac(hash_name, secret, a)
        out += crypto.hmac(hash_name, secret, a + seed)
    return out[:length]


class _Keys12(object):
    """One direction's record protection in TLS 1.2 (RFC 5288 for AES-GCM, RFC 7905 for ChaCha20)."""

    def __init__(self, kind, key, iv):
        self.explicit = kind == "aes"      # AES-GCM sends half of its nonce with every record
        self.aead = crypto.AESGCM(key) if self.explicit else crypto.ChaCha20Poly1305(key)
        self.iv = iv
        self.seq = 0

    def _next(self, ctype, length):
        seq = struct.pack(">Q", self.seq)
        self.seq += 1
        return seq, seq + struct.pack(">BHH", ctype, 0x0303, length)

    def _xor_nonce(self, seq):
        return bytes(a ^ b for a, b in zip(self.iv, b"\x00\x00\x00\x00" + seq))

    def seal(self, ctype, data):
        seq, aad = self._next(ctype, len(data))
        if self.explicit:
            return seq + self.aead.encrypt(self.iv + seq, data, aad)
        return self.aead.encrypt(self._xor_nonce(seq), data, aad)

    def open(self, ctype, payload):
        overhead = 24 if self.explicit else 16
        if len(payload) < overhead:
            raise ValueError("record too short")
        seq, aad = self._next(ctype, len(payload) - overhead)
        if self.explicit:
            return self.aead.decrypt(self.iv + payload[:8], payload[8:], aad)
        return self.aead.decrypt(self._xor_nonce(seq), payload, aad)


class TLSClient(object):
    def __init__(self, sock, host, roots, now=None, allow_tls12=False):
        self.sock = sock
        self.host = host
        self.roots = roots
        self.now = now
        self.allow_tls12 = allow_tls12
        self.version = None          # 0x0304 or 0x0303 once the server has chosen
        self._next_read_keys = None  # TLS 1.2: used from the server's "change cipher spec" on
        self._buf = b""
        self._hs_buf = b""
        self._app_buf = b""
        self._read_keys = None
        self._write_keys = None
        self._closed = False
        self.suite = None
        self.group = None
        self.leaf = None

    # ---------------- record layer ----------------

    def _read_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(max(16384, n - len(self._buf)))
            if not chunk:
                raise TLSError("the server closed the connection")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read_record(self):
        """Returns (content_type, payload), decrypted when keys are active."""
        while True:
            header = self._read_exact(5)
            ctype, _, length = struct.unpack(">BHH", header)
            if length > 16384 + 256:
                raise TLSError("record too long")
            payload = self._read_exact(length)
            if ctype == CT_CCS:
                if self.version == 0x0303:
                    if self._next_read_keys is None or self._hs_buf or payload != b"\x01":
                        raise TLSError("unexpected message during secure connection setup")
                    self._read_keys, self._next_read_keys = self._next_read_keys, None
                continue   # in TLS 1.3 only a middlebox compatibility message, ignored
            if self._read_keys is None:
                if ctype == CT_ALERT:
                    if self.allow_tls12 and payload == b"\x01\x70":
                        continue   # a warning (not an error) some servers send: "unrecognized name"
                    self._alert(payload)
                return ctype, payload
            if self.version == 0x0303:
                try:
                    data = self._read_keys.open(ctype, payload)
                except ValueError:
                    raise TLSError("secure connection data was damaged")
                if ctype == CT_ALERT:
                    self._alert(data)
                return ctype, data
            if ctype != CT_APP:
                if ctype == CT_ALERT:
                    self._alert(payload)
                raise TLSError("unexpected unencrypted record")
            try:
                inner = self._read_keys.aead.decrypt(self._read_keys.nonce(), payload, header)
            except ValueError:
                raise TLSError("secure connection data was damaged")
            i = len(inner) - 1
            while i >= 0 and inner[i] == 0:
                i -= 1
            if i < 0:
                raise TLSError("empty encrypted record")
            ctype, data = inner[i], inner[:i]
            if ctype == CT_ALERT:
                self._alert(data)
            return ctype, data

    def _alert(self, data):
        desc = data[1] if len(data) > 1 else -1
        if desc == 0:
            self._closed = True
            raise EOFError()
        raise TLSError("server refused the secure connection (%s)" % ALERTS.get(desc, "alert %s" % desc))

    def _write_record(self, ctype, data):
        if self._write_keys is None:
            version = 0x0301 if ctype == CT_HANDSHAKE and self.version is None else 0x0303
            self.sock.sendall(struct.pack(">BHH", ctype, version, len(data)) + data)
            return
        out = []
        if self.version == 0x0303:
            for i in range(0, max(len(data), 1), 16384):
                sealed = self._write_keys.seal(ctype, data[i:i + 16384])
                out.append(struct.pack(">BHH", ctype, 0x0303, len(sealed)) + sealed)
            self.sock.sendall(b"".join(out))
            return
        for i in range(0, max(len(data), 1), 16384):
            inner = data[i:i + 16384] + bytes([ctype])
            header = struct.pack(">BHH", CT_APP, 0x0303, len(inner) + 16)
            out.append(header + self._write_keys.aead.encrypt(self._write_keys.nonce(), inner, header))
        self.sock.sendall(b"".join(out))

    def _read_handshake(self):
        """Returns (msg_type, body, raw_message)."""
        while True:
            if len(self._hs_buf) >= 4:
                ln = int.from_bytes(self._hs_buf[1:4], "big")
                if len(self._hs_buf) >= 4 + ln:
                    raw, self._hs_buf = self._hs_buf[:4 + ln], self._hs_buf[4 + ln:]
                    return raw[0], raw[4:], raw
            try:
                ctype, data = self._read_record()
            except EOFError:
                raise TLSError("the server closed the connection during setup")
            if ctype != CT_HANDSHAKE:
                raise TLSError("unexpected message during secure connection setup")
            self._hs_buf += data

    # ---------------- handshake ----------------

    def _client_hello(self, x_pub, p_pub):
        exts = b""
        if not x509._is_ip(self.host):
            name = self.host.encode("idna")
            exts += _ext(0, _u16(b"\x00" + _u16(name)))
        groups, versions, suites = [GROUP_X25519, GROUP_P256], [0x0304], list(SUITES)
        if self.allow_tls12:
            groups.append(GROUP_P384)
            versions.append(0x0303)
            suites += list(SUITES_12)
            exts += _ext(11, _u8(b"\x00"))        # plain (uncompressed) curve points
            exts += _ext(23, b"")                 # extended master secret (RFC 7627)
            exts += _ext(0xff01, _u8(b""))        # secure renegotiation (we never renegotiate)
        exts += _ext(10, _u16(b"".join(struct.pack(">H", g) for g in groups)))
        exts += _ext(13, _u16(b"".join(struct.pack(">H", s) for s in SIG_SCHEMES_OFFERED)))
        exts += _ext(16, _u16(_u8(b"http/1.1")))
        exts += _ext(43, _u8(b"".join(struct.pack(">H", v) for v in versions)))
        exts += _ext(45, _u8(b"\x01"))
        shares = struct.pack(">H", GROUP_X25519) + _u16(x_pub) + struct.pack(">H", GROUP_P256) + _u16(p_pub)
        exts += _ext(51, _u16(shares))
        self._session_id = crypto.random_bytes(32)
        self._client_random = crypto.random_bytes(32)
        body = (b"\x03\x03" + self._client_random + _u8(self._session_id) +
                _u16(b"".join(struct.pack(">H", s) for s in suites)) + b"\x01\x00" + _u16(exts))
        return b"\x01" + _u24(body)

    def handshake(self):
        x_priv, x_pub = crypto.x25519_keypair()
        p_priv, p_pub = crypto.P256.keypair()
        ch = self._client_hello(x_pub, p_pub)
        self._write_record(CT_HANDSHAKE, ch)
        transcript = [ch]

        mtype, body, raw = self._read_handshake()
        if mtype != 2:
            raise TLSError("unexpected answer from the server")
        r = _Reader(body)
        old_version, server_random = r.u16(), r.take(32)
        if server_random == HRR_RANDOM:
            raise TLSError("server asked for unsupported connection settings")
        session_id, suite, compression = r.vec8(), r.u16(), r.u8()
        version, share, found = None, None, {}
        exts = _Reader(b"" if r.done() else r.vec16())
        while not exts.done():
            kind, data = exts.u16(), exts.vec16()
            found[kind] = data
            if kind == 43:
                version = struct.unpack(">H", data)[0]
            elif kind == 51:
                kr = _Reader(data)
                share = (kr.u16(), kr.vec16())
        if version is None and self.allow_tls12 and old_version == 0x0303:
            self.version = 0x0303
            if session_id == self._session_id or compression != 0 or suite not in SUITES_12:
                raise TLSError("server chose an unsupported cipher")
            if server_random[24:] in DOWNGRADE_MARKS:
                raise TLSError("something between this PC and the server weakened the secure connection")
            if found.get(0xff01, b"\x00") != b"\x00":
                raise TLSError("server answer doesn't match the request")
            return self._handshake12(suite, server_random, 23 in found, transcript + [raw])
        if version != 0x0304:
            raise TLSError("server doesn't support TLS 1.3")
        self.version = version
        if session_id != self._session_id:
            raise TLSError("server answer doesn't match the request")
        if suite not in SUITES or compression != 0:
            raise TLSError("server chose an unsupported cipher")
        if share is None:
            raise TLSError("server sent no key")
        group, peer = share
        try:
            if group == GROUP_X25519 and len(peer) == 32:
                shared = crypto.x25519(x_priv, peer)
                if shared == b"\x00" * 32:
                    raise ValueError("weak key")
            elif group == GROUP_P256:
                shared = crypto.P256.ecdh(p_priv, peer)
            else:
                raise ValueError("unsupported group")
        except ValueError as e:
            raise TLSError("bad key from the server (%s)" % e)
        self.suite, self.group = suite, group
        hname = SUITES[suite][2]
        hlen = crypto.HASH_LEN[hname]
        transcript.append(raw)

        def th():
            return crypto.digest(hname, b"".join(transcript))

        zero = b"\x00" * hlen
        early = crypto.hkdf_extract(hname, zero, zero)
        derived = crypto.hkdf_expand_label(hname, early, b"derived", crypto.digest(hname, b""), hlen)
        hs_secret = crypto.hkdf_extract(hname, derived, shared)
        c_hs = crypto.hkdf_expand_label(hname, hs_secret, b"c hs traffic", th(), hlen)
        s_hs = crypto.hkdf_expand_label(hname, hs_secret, b"s hs traffic", th(), hlen)
        derived = crypto.hkdf_expand_label(hname, hs_secret, b"derived", crypto.digest(hname, b""), hlen)
        master = crypto.hkdf_extract(hname, derived, zero)
        self._read_keys = _Keys(suite, s_hs)

        certs, leaf = None, None
        while True:
            mtype, body, raw = self._read_handshake()
            if mtype == 8:          # EncryptedExtensions
                transcript.append(raw)
            elif mtype == 13:       # CertificateRequest
                raise TLSError("server asked for a client certificate")
            elif mtype == 11:       # Certificate
                r = _Reader(body)
                r.vec8()
                lst = _Reader(r.vec24())
                certs = []
                while not lst.done():
                    certs.append(lst.vec24())
                    lst.vec16()
                leaf = self._check_certificates(certs)
                transcript.append(raw)
            elif mtype == 15:       # CertificateVerify
                if leaf is None:
                    raise TLSError("server didn't send a certificate")
                r = _Reader(body)
                scheme, sig = r.u16(), r.vec16()
                self._check_cert_verify(leaf, scheme, sig, th())
                transcript.append(raw)
            elif mtype == 20:       # Finished
                if leaf is None:
                    raise TLSError("server didn't prove its identity")
                fk = crypto.hkdf_expand_label(hname, s_hs, b"finished", b"", hlen)
                if not crypto.const_eq(body, crypto.hmac(hname, fk, th())):
                    raise TLSError("server's handshake check failed")
                transcript.append(raw)
                break
            else:
                raise TLSError("unexpected handshake message %d" % mtype)

        c_ap = crypto.hkdf_expand_label(hname, master, b"c ap traffic", th(), hlen)
        s_ap = crypto.hkdf_expand_label(hname, master, b"s ap traffic", th(), hlen)
        self._write_record(CT_CCS, b"\x01")
        self._write_keys = _Keys(suite, c_hs)
        fk = crypto.hkdf_expand_label(hname, c_hs, b"finished", b"", hlen)
        fin = b"\x14" + _u24(crypto.hmac(hname, fk, th()))
        self._write_record(CT_HANDSHAKE, fin)
        self._read_keys = _Keys(suite, s_ap)
        self._write_keys = _Keys(suite, c_ap)
        self._hash_name = hname
        self.leaf = leaf
        return self

    def _check_certificates(self, certs):
        now = self.now if self.now is not None else time.time()
        try:
            return x509.verify_chain(certs, self.host, self.roots, now)
        except x509.CertError as e:
            raise TLSError("can't trust %s: %s" % (self.host, e))

    # ---------------- TLS 1.2 (only with allow_tls12) ----------------

    def _expect(self, wanted, transcript):
        mtype, body, raw = self._read_handshake()
        if mtype == 13:
            raise TLSError("server asked for a client certificate")
        if mtype != wanted:
            raise TLSError("unexpected handshake message %d" % mtype)
        transcript.append(raw)
        return body

    def _handshake12(self, suite, server_random, extended, transcript):
        """Everything after the ServerHello (RFC 5246 with RFC 8422 key exchange)."""
        kind, key_len, hname, auth = SUITES_12[suite]
        r = _Reader(_Reader(self._expect(11, transcript)).vec24())
        certs = []
        while not r.done():
            certs.append(r.vec24())
        leaf = self._check_certificates(certs)

        body = self._expect(12, transcript)          # ServerKeyExchange
        r = _Reader(body)
        if r.u8() != 3:
            raise TLSError("server chose an unsupported key exchange")
        group, peer = r.u16(), r.vec8()
        params = body[:r.pos]
        scheme, sig = r.u16(), r.vec16()
        if not r.done():
            raise TLSError("unexpected answer from the server")
        self._check_key_signature(leaf, auth, scheme, sig, self._client_random + server_random + params)
        try:
            if group == GROUP_X25519 and len(peer) == 32:
                priv, pub = crypto.x25519_keypair()
                shared = crypto.x25519(priv, peer)
                if shared == b"\x00" * 32:
                    raise ValueError("weak key")
            elif group in (GROUP_P256, GROUP_P384):
                curve = crypto.P256 if group == GROUP_P256 else crypto.P384
                priv, pub = curve.keypair()
                shared = curve.ecdh(priv, peer)
            else:
                raise ValueError("unsupported group")
        except ValueError as e:
            raise TLSError("bad key from the server (%s)" % e)
        self._expect(14, transcript)                 # ServerHelloDone
        if self._hs_buf:
            raise TLSError("unexpected answer from the server")

        cke = b"\x10" + _u24(_u8(pub))
        self._write_record(CT_HANDSHAKE, cke)
        transcript.append(cke)
        if extended:
            master = prf12(hname, shared, b"extended master secret",
                           crypto.digest(hname, b"".join(transcript)), 48)
        else:
            master = prf12(hname, shared, b"master secret", self._client_random + server_random, 48)
        iv_len = 4 if kind == "aes" else 12
        block = _Reader(prf12(hname, master, b"key expansion", server_random + self._client_random,
                              2 * (key_len + iv_len)))
        c_key, s_key, c_iv, s_iv = (block.take(n) for n in (key_len, key_len, iv_len, iv_len))

        fin = b"\x14" + _u24(prf12(hname, master, b"client finished",
                                   crypto.digest(hname, b"".join(transcript)), 12))
        self._write_record(CT_CCS, b"\x01")
        self._write_keys = _Keys12(kind, c_key, c_iv)
        self._write_record(CT_HANDSHAKE, fin)
        transcript.append(fin)

        self._next_read_keys = _Keys12(kind, s_key, s_iv)
        expected = prf12(hname, master, b"server finished", crypto.digest(hname, b"".join(transcript)), 12)
        body = self._expect(20, transcript)
        if self._read_keys is None or not crypto.const_eq(body, expected):
            raise TLSError("server's handshake check failed")
        self.suite, self.group, self.leaf = suite, group, leaf
        self._hash_name = hname
        return self

    def _check_key_signature(self, leaf, auth, scheme, sig, signed):
        """The server signs its half of the key exchange, which proves it owns the certificate."""
        info = SIG_SCHEMES.get(scheme) or SIG_SCHEMES_12.get(scheme)
        if info is None:
            raise TLSError("server used an unsupported signature")
        kind, hname, _ = info
        key = leaf.public_key
        ok = (key.kind == auth and (kind == "ecdsa") == (auth == "ecdsa")
              and key.verify(hname, signed, sig, pss=kind == "pss"))
        if not ok:
            raise TLSError("server's signature check failed")

    def _check_cert_verify(self, leaf, scheme, sig, transcript_hash):
        info = SIG_SCHEMES.get(scheme)
        if info is None:
            raise TLSError("server used an unsupported signature")
        kind, hname, curve = info
        key = leaf.public_key
        content = b"\x20" * 64 + b"TLS 1.3, server CertificateVerify\x00" + transcript_hash
        if kind == "ecdsa":
            ok = key.kind == "ecdsa" and key.curve.name == curve and key.verify(hname, content, sig)
        else:
            ok = key.kind == "rsa" and key.verify(hname, content, sig, pss=True)
        if not ok:
            raise TLSError("server's signature check failed")

    # ---------------- application data ----------------

    def sendall(self, data):
        self._write_record(CT_APP, bytes(data))

    def recv(self, n=65536):
        while not self._app_buf:
            if self._closed:
                return b""
            try:
                ctype, data = self._read_record()
            except EOFError:
                return b""
            except TLSError as e:
                if "closed the connection" in str(e):
                    self._closed = True   # some servers just close without close_notify
                    return b""
                raise
            if ctype == CT_APP:
                self._app_buf += data
            elif ctype == CT_HANDSHAKE:
                self._post_handshake(data)
            else:
                raise TLSError("unexpected record")
        out, self._app_buf = self._app_buf[:n], self._app_buf[n:]
        return out

    def _post_handshake(self, data):
        if self.version == 0x0303:
            return   # a request to renegotiate: allowed to be ignored
        r = _Reader(data)
        while not r.done():
            mtype = r.u8()
            body = r.take(r.u24())
            if mtype == 24 and body:   # KeyUpdate: the server's keys change
                hname = self._hash_name
                secret = crypto.hkdf_expand_label(hname, self._read_keys.secret, b"traffic upd", b"",
                                                  crypto.HASH_LEN[hname])
                self._read_keys = _Keys(self.suite, secret)
            # NewSessionTicket (4) and others: not needed

    def close(self):
        try:
            if self._write_keys is not None and not self._closed:
                self._write_record(CT_ALERT, b"\x01\x00")
        except (OSError, socket.error):
            pass
        try:
            self.sock.close()
        except (OSError, socket.error):
            pass
