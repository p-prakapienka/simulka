"""A small TLS 1.3 client in pure Python, for game builds without the ssl module.

Supports what Google (Gemini) and Cloudflare (Groq) servers use: X25519 or
P-256 key exchange, AES-GCM or ChaCha20-Poly1305, ECDSA or RSA-PSS server
signatures. Certificates are checked against the bundled root list (x509.py).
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
GROUP_X25519 = 0x001d
GROUP_P256 = 0x0017
SIG_SCHEMES = {
    0x0403: ("ecdsa", "sha256", "P-256"),
    0x0503: ("ecdsa", "sha384", "P-384"),
    0x0804: ("pss", "sha256", None),
    0x0805: ("pss", "sha384", None),
    0x0806: ("pss", "sha512", None),
}
# also listed so servers may send RSA PKCS#1 signed certificates
SIG_SCHEMES_OFFERED = [0x0403, 0x0503, 0x0804, 0x0805, 0x0806, 0x0401, 0x0501, 0x0601]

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


class TLSClient(object):
    def __init__(self, sock, host, roots, now=None):
        self.sock = sock
        self.host = host
        self.roots = roots
        self.now = now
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
                continue   # middlebox compatibility message, ignored in TLS 1.3
            if self._read_keys is None:
                if ctype == CT_ALERT:
                    self._alert(payload)
                return ctype, payload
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
            version = 0x0301 if ctype == CT_HANDSHAKE else 0x0303
            self.sock.sendall(struct.pack(">BHH", ctype, version, len(data)) + data)
            return
        out = []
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
        exts += _ext(10, _u16(struct.pack(">HH", GROUP_X25519, GROUP_P256)))
        exts += _ext(13, _u16(b"".join(struct.pack(">H", s) for s in SIG_SCHEMES_OFFERED)))
        exts += _ext(16, _u16(_u8(b"http/1.1")))
        exts += _ext(43, _u8(struct.pack(">H", 0x0304)))
        exts += _ext(45, _u8(b"\x01"))
        shares = struct.pack(">H", GROUP_X25519) + _u16(x_pub) + struct.pack(">H", GROUP_P256) + _u16(p_pub)
        exts += _ext(51, _u16(shares))
        self._session_id = crypto.random_bytes(32)
        body = (b"\x03\x03" + crypto.random_bytes(32) + _u8(self._session_id) +
                _u16(b"".join(struct.pack(">H", s) for s in SUITES)) + b"\x01\x00" + _u16(exts))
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
        r.take(2)
        if r.take(32) == HRR_RANDOM:
            raise TLSError("server asked for unsupported connection settings")
        if r.vec8() != self._session_id:
            raise TLSError("server answer doesn't match the request")
        suite = r.u16()
        if suite not in SUITES or r.u8() != 0:
            raise TLSError("server chose an unsupported cipher")
        version, share = None, None
        exts = _Reader(r.vec16())
        while not exts.done():
            kind, data = exts.u16(), exts.vec16()
            if kind == 43:
                version = struct.unpack(">H", data)[0]
            elif kind == 51:
                kr = _Reader(data)
                share = (kr.u16(), kr.vec16())
        if version != 0x0304:
            raise TLSError("server doesn't support TLS 1.3")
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
                now = self.now if self.now is not None else time.time()
                try:
                    leaf = x509.verify_chain(certs, self.host, self.roots, now)
                except x509.CertError as e:
                    raise TLSError("can't trust %s: %s" % (self.host, e))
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
