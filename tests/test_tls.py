"""Tests for Simulka's own secure connections (crypto.py, x509.py, tls.py, web.py).

The Sims 4's Python has no ssl module, so the mod brings its own TLS 1.3.
Crypto is checked against published test vectors; the TLS client is checked
against OpenSSL servers (skipped when the openssl command isn't installed).
"""
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mod"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
os.environ.setdefault("SIMULKA_MOD_DIR", tempfile.mkdtemp())

from simulka import ai, core, crypto, settings, tls, web, x509  # noqa: E402
import fake_ai  # noqa: E402

# ECDSA/RSA vectors, generated once with the 'cryptography' package
MSG = b'SimChatter test message'  # signed when the vectors were made; must not change
P256_PUB = bytes.fromhex('043e665e14003e0ab6c0f5fc73ea8cca3bb92a3334735cec7ab7de59e6dc64dcadb681ffef5024c8ad5e211eeba757aa4f8a3a1efe099271926ccd3283720c1ab0')
P256_R = 0x8c4f207ecd542c560a2ace44374d678e871beb4fb893d2363e93034623d67a9f
P256_S = 0x619f651f5583b48b336f2ed428505d611b490f7c7bc9ecf312c6b844b03463b8
P384_PUB = bytes.fromhex('04ce82e1f07b94cd3cdf8d01a5a90f01f55951452407c85ee78e543f900ea394a4ea29e78c8c9860369613cd5ac5ae1c729e19784d102b7e8588d63cad0b8a86cc91f8c72e3b3c5a9649e0a17f0313f50fe073d5157095bc468be1b034efc0924a')
P384_R = 0x24cf61f9b5fbeeb87c59b2091ac3b214c806c387a79e9d7c7c3938ca08a93a07c2ea01795816a1986e0e682fa3bd97eb
P384_S = 0x724d7f5d4e3b324fa6ceebd04aeedfa48232c28c76899b6aecea1399cb25fb29986b49331fc83148004ce28162af69c5
RSA_N = 0xd3d1860c902ceede9664fa2cee9668598c4cceb97ff7ca06d858eeb775e733b0773613de16cb8a805c0330b2c67f99754b5d40d4a005af6d748fd797ff012e39bf8f1308674f401fe911eb694a59c8c3cbe03e6bfeb98059d3f4ec1725352b4679f3cef7cc9cd2b93db0195d3c7fba90c0cc2c16fe2442a2334543194632be9ce48ba7e80779729edcd0ad2dd5066a4832f53c831d72f77a03a367619294725706e72e6f33c24d5c9fe6957ab60c84eb42246bd6376ed74ad2ad4328342eae3cce20ccc66bfb9ba959a814b947d966091cc90cfa8260eaa409cbe7b5879d6ea7cf7d5d4426e1d52d394def23437e2dd4702e8796e9fefb65fbe962692452f0f5
RSA_PKCS1_SHA256 = bytes.fromhex('a23d7cc31998295d14e5aa5137a284c9d41c9fc4db13c2b393bf4b1a2b976ae41780b7706b8065cb4c80aa5417b6c1e30b43faca0056bc51d8526c07486513f4588240f3c006a14569c47f82ec279476e96645cf267b7349ce39c88bafc1c6984a5f8c019ac97ffddd648b9ef7fb99550a3842464a7b41d65b7d148045bb616bce029d435901bc0296d95786a25222ff45fc4a510134a8ef3c8eb6173abf0c68aa004fba1bef8a54e81ef88e2877ca172c36bdfe7881ff4e73df6bdeaf66eff2fc3b3cec91b3f3c100e789855ab12e52954368f029890cec28fa1ad3e9d4559040e0d113bae2c54754ead3aa9167ef0f809501d1e6a74983df10c3ef92f9b8ff')
RSA_PSS_SHA256 = bytes.fromhex('1cc05eb686e884153898c7b38b2c027e7521355bdd89a84e9ba31ac1276abcbb8196aba3e313d4b24e22866b9fe658721f23288615f3e75a2f909459351d265521e3f2fa14b84ab25e5bbd29fdf5891ee5aa8ddd139956761827405da4330b6ac734779686b58c48e04462d0c71cf4b13724d691b624fddc4115a19e11825dc6a53773bf503cc50a7295f71f877a824c81f9af76cdf8dc403c0f9dd031f545a7c4ac8b77909cf8d716d6c7069daba2a8e989a15ac851a6e6977cf3e9cd744f840ddb4e731d2968fb6d2bf16ae2f929b9a7cb9bb13a0046ad16dde903fb373e0436c0aa1d9717706e9791de5078d3bd79cd3c49438c77413378de027c92e81d69')


class CryptoVectors(unittest.TestCase):
    def test_hashes_python_fallback_matches(self):
        import hashlib
        for n in (0, 3, 55, 56, 64, 111, 112, 200):
            d = bytes(range(256))[:n] * 3
            self.assertEqual(crypto._sha256_py(d), hashlib.sha256(d).digest())
            self.assertEqual(crypto._PY_HASHES["sha384"](d), hashlib.sha384(d).digest())
            self.assertEqual(crypto._sha512_py(d), hashlib.sha512(d).digest())

    def test_hmac_hkdf_rfc5869(self):
        prk = crypto.hkdf_extract("sha256", bytes.fromhex("000102030405060708090a0b0c"), b"\x0b" * 22)
        self.assertEqual(prk.hex(), "077709362c2e32df0ddc3f0dc47bba6390b6c73bb50f9c3122ec844ad7c2b3e5")
        okm = crypto.hkdf_expand("sha256", prk, bytes.fromhex("f0f1f2f3f4f5f6f7f8f9"), 42)
        self.assertEqual(okm.hex(), "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf"
                                    "34007208d5b887185865")

    def test_x25519_rfc7748(self):
        k = bytes.fromhex("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4")
        u = bytes.fromhex("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c")
        self.assertEqual(crypto.x25519(k, u).hex(),
                         "c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552")
        a, pa = crypto.x25519_keypair()
        b, pb = crypto.x25519_keypair()
        self.assertEqual(crypto.x25519(a, pb), crypto.x25519(b, pa))

    def test_aes_fips197_and_gcm(self):
        pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        self.assertEqual(crypto.AES(bytes(range(16))).encrypt_block(pt).hex(), "69c4e0d86a7b0430d8cdb78070b4c55a")
        self.assertEqual(crypto.AES(bytes(range(32))).encrypt_block(pt).hex(), "8ea2b7ca516745bfeafc49904b496089")
        key = bytes.fromhex("feffe9928665731c6d6a8f9467308308")
        iv = bytes.fromhex("cafebabefacedbaddecaf888")
        p = bytes.fromhex("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532"
                          "fcf0e2449a6b525b16aedf5aa0de657ba637b39")
        aad = bytes.fromhex("feedfacedeadbeeffeedfacedeadbeefabaddad2")
        out = crypto.AESGCM(key).encrypt(iv, p, aad)
        self.assertEqual(out[-16:].hex(), "5bc94fbc3221a5db94fae95ae7121a47")
        self.assertEqual(crypto.AESGCM(key).decrypt(iv, out, aad), p)
        with self.assertRaises(ValueError):
            crypto.AESGCM(key).decrypt(iv, out[:-1] + bytes([out[-1] ^ 1]), aad)

    def test_chacha20_poly1305_rfc8439(self):
        key = bytes(range(0x80, 0xa0))
        nonce = bytes.fromhex("070000004041424344454647")
        aad = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
        pt = (b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the "
              b"future, sunscreen would be it.")
        out = crypto.ChaCha20Poly1305(key).encrypt(nonce, pt, aad)
        self.assertEqual(out[:16].hex(), "d31a8d34648e60db7b86afbc53ef7ec2")
        self.assertEqual(out[-16:].hex(), "1ae10b594f09e26a7e902ecbd0600691")
        self.assertEqual(crypto.ChaCha20Poly1305(key).decrypt(nonce, out, aad), pt)
        with self.assertRaises(ValueError):
            crypto.ChaCha20Poly1305(key).decrypt(nonce, out[:-1] + b"\x00", aad)

    def test_ecdsa_and_ecdh(self):
        for curve, pub, r, s, h in ((crypto.P256, P256_PUB, P256_R, P256_S, "sha256"),
                                    (crypto.P384, P384_PUB, P384_R, P384_S, "sha384")):
            pt = curve.decode_point(pub)
            self.assertTrue(curve.verify(pt, crypto.digest(h, MSG), r, s))
            self.assertFalse(curve.verify(pt, crypto.digest(h, MSG + b"!"), r, s))
            self.assertFalse(curve.verify(pt, crypto.digest(h, MSG), r, s + 1))
            d1, p1 = curve.keypair()
            d2, p2 = curve.keypair()
            self.assertEqual(curve.ecdh(d1, p2), curve.ecdh(d2, p1))
            with self.assertRaises(ValueError):
                curve.decode_point(pub[:-1] + bytes([pub[-1] ^ 1]))   # not on the curve

    def test_rsa(self):
        self.assertTrue(crypto.rsa_pkcs1_verify(RSA_N, 65537, "sha256", MSG, RSA_PKCS1_SHA256))
        self.assertFalse(crypto.rsa_pkcs1_verify(RSA_N, 65537, "sha256", MSG + b"!", RSA_PKCS1_SHA256))
        self.assertTrue(crypto.rsa_pss_verify(RSA_N, 65537, "sha256", MSG, RSA_PSS_SHA256))
        self.assertFalse(crypto.rsa_pss_verify(RSA_N, 65537, "sha256", MSG + b"!", RSA_PSS_SHA256))
        self.assertFalse(crypto.rsa_pkcs1_verify(RSA_N, 65537, "sha256", MSG, RSA_PSS_SHA256))

    def test_prf_tls12(self):
        # the well-known TLS 1.2 P_SHA256 test vector
        out = crypto_prf("9bbe436ba940f017b17652849a71db35", b"test label", "a0ba9f936cda311827a6f796ffd5198c", 100)
        self.assertEqual(out.hex(), "e3f229ba727be17b8d122620557cd453c2aab21d07c3d495329b52d4e61edb5a"
                                    "6b301791e90d35c9c9a46b4e14baf9af0fa022f7077def17abfd3797c0564bab"
                                    "4fbc91666e9def9b97fce34f796789baa48082d122ee42c5a72e5a5110fff701"
                                    "87347b66")

    def test_russian_root_is_the_known_one_and_only_for_sber(self):
        import hashlib
        ders = x509.pem_blocks(web.bundled_roots_pem("rucacert.pem"))
        self.assertEqual([hashlib.sha256(d).hexdigest() for d in ders],
                         ["d26d2d0231b7c39f92cc738512ba54103519e4405d68b5bd703e9788ca8ecf31"])
        subject = x509.Certificate(ders[0]).subject
        for host in ("api.giga.chat", "ngw.devices.sberbank.ru"):
            self.assertIn(subject, web._roots_for(host).by_subject)
        for host in ("generativelanguage.googleapis.com", "api.groq.com", "giga.chat"):
            self.assertNotIn(subject, web._roots_for(host).by_subject)

    def test_bundled_roots_load(self):
        roots = x509.RootStore(web.bundled_roots_pem())
        self.assertGreater(roots.count, 100)


def crypto_prf(secret, label, seed, length):
    return tls.prf12("sha256", bytes.fromhex(secret), label, bytes.fromhex(seed), length)


class Tamper(object):
    """A connection on which something changes what the server sends."""

    def __init__(self, sock, change):
        self.sock, self.change = sock, change

    def recv(self, n):
        return self.change(self.sock.recv(n))

    def __getattr__(self, name):
        return getattr(self.sock, name)


def _openssl(*args):
    subprocess.check_call(["openssl"] + list(args), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def make_pki(d):
    def p(name):
        return os.path.join(d, name)
    ca_ext = p("ca.ext")
    with open(ca_ext, "w") as fh:
        fh.write("basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n")
    for name, key in (("rootrsa", ["-newkey", "rsa:2048"]),
                      ("rootec", ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-384"]),
                      ("evil", ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256"])):
        _openssl("req", "-x509", "-new", "-nodes", *key, "-keyout", p(name + ".key"), "-out", p(name + ".crt"),
                 "-days", "3650", "-subj", "/CN=" + name, "-addext", "basicConstraints=critical,CA:TRUE",
                 "-addext", "keyUsage=critical,keyCertSign,cRLSign")

    def issue(name, issuer, key, ext_text, sha="-sha256"):
        _openssl("req", "-new", "-nodes", *key, "-keyout", p(name + ".key"), "-out", p(name + ".csr"),
                 "-subj", "/CN=" + name)
        with open(p(name + ".ext"), "w") as fh:
            fh.write(ext_text)
        _openssl("x509", "-req", "-in", p(name + ".csr"), "-CA", p(issuer + ".crt"), "-CAkey", p(issuer + ".key"),
                 "-CAcreateserial", "-out", p(name + ".crt"), "-days", "365", "-extfile", p(name + ".ext"), sha)

    ec256 = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256"]
    ec384 = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-384"]
    rsa = ["-newkey", "rsa:2048"]
    leaf_ext = "basicConstraints=CA:FALSE\nsubjectAltName=DNS:localhost,DNS:*.test.local\n"
    issue("inter", "rootec", ec256, open(ca_ext).read(), "-sha384")
    issue("leafec", "inter", ec256, leaf_ext)
    issue("leafrsa", "rootrsa", rsa, leaf_ext)
    issue("leaf384", "rootec", ec384, leaf_ext)
    issue("leafevil", "evil", ec256, leaf_ext)
    issue("leafsub", "leafrsa", rsa, "subjectAltName=DNS:localhost\n")
    with open(p("roots.pem"), "w") as fh:
        fh.write(open(p("rootrsa.crt")).read() + open(p("rootec.crt")).read())
    return p


@unittest.skipUnless(shutil.which("openssl"), "openssl command not installed")
class OwnTLSAgainstOpenSSL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.p = staticmethod(make_pki(cls.dir))
        cls.roots = x509.RootStore(open(cls.p("roots.pem")).read())
        cls.procs = []

    @classmethod
    def tearDownClass(cls):
        for proc in cls.procs:
            proc.kill()
            proc.wait()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def server(self, cert, extra=(), chain=None):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        args = ["openssl", "s_server", "-quiet", "-www", "-accept", str(port),
                "-cert", self.p(cert + ".crt"), "-key", self.p(cert + ".key")] + list(extra)
        if chain:
            args += ["-cert_chain", self.p(chain + ".crt")]
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(proc)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        return port

    def fetch(self, port, host="localhost", now=None, tls12=False, change=None):
        sock = socket.create_connection(("127.0.0.1", port), 10)
        if change:
            sock = Tamper(sock, change)
        conn = tls.TLSClient(sock, host, self.roots, now=now, allow_tls12=tls12).handshake()
        conn.sendall(b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n")
        data = b""
        while True:
            chunk = conn.recv()
            if not chunk:
                break
            data += chunk
        conn.close()
        return conn, data

    def test_every_cipher_group_and_key_type(self):
        cases = [("leafec", ["-ciphersuites", "TLS_CHACHA20_POLY1305_SHA256", "-groups", "X25519"], "inter", 0x1303, 0x1d),
                 ("leafec", ["-ciphersuites", "TLS_AES_128_GCM_SHA256", "-groups", "P-256"], "inter", 0x1301, 0x17),
                 ("leafec", ["-ciphersuites", "TLS_AES_256_GCM_SHA384"], "inter", 0x1302, 0x1d),
                 ("leafrsa", ["-ciphersuites", "TLS_AES_128_GCM_SHA256"], None, 0x1301, 0x1d),
                 ("leaf384", [], None, None, None)]
        for cert, extra, chain, suite, group in cases:
            conn, data = self.fetch(self.server(cert, extra, chain))
            self.assertTrue(data.startswith(b"HTTP/1.0 200"), (cert, extra, data[:60]))
            self.assertGreater(len(data), 1000)
            if suite:
                self.assertEqual((conn.suite, conn.group), (suite, group))

    def test_refuses_what_a_browser_would_refuse(self):
        cases = [("leafec", "inter", "other.host", None, "different website"),
                 ("leafec", "inter", "a.b.test.local", None, "different website"),
                 ("leafevil", None, "localhost", None, "trusted authority"),
                 ("leafec", None, "localhost", None, "trusted authority"),       # intermediate missing
                 ("leafsub", "leafrsa", "localhost", None, "non-CA"),
                 ("leafrsa", None, "localhost", time.time() + 2 * 365 * 86400, "PC clock")]
        for cert, chain, host, now, expected in cases:
            with self.assertRaises(tls.TLSError) as cm:
                self.fetch(self.server(cert, (), chain), host, now)
            self.assertIn(expected, str(cm.exception))
        self.fetch(self.server("leafec", (), "inter"), "a.test.local")   # wildcard is fine

    def test_tls12_only_server_gives_clear_error(self):
        with self.assertRaises(tls.TLSError) as cm:
            self.fetch(self.server("leafrsa", ["-no_tls1_3"]))
        self.assertIn("protocol version", str(cm.exception))

    def test_tls12_every_cipher_group_and_key_type(self):
        ec, rsa = ("leafec", "inter"), ("leafrsa", None)
        cases = [(rsa, "ECDHE-RSA-AES128-GCM-SHA256", "X25519", 0xc02f, 0x1d),   # what Sber's login uses
                 (rsa, "ECDHE-RSA-AES256-GCM-SHA384", "P-256", 0xc030, 0x17),
                 (rsa, "ECDHE-RSA-CHACHA20-POLY1305", "P-384", 0xcca8, 0x18),
                 (ec, "ECDHE-ECDSA-AES128-GCM-SHA256", "P-256", 0xc02b, 0x17),
                 (ec, "ECDHE-ECDSA-AES256-GCM-SHA384", "P-256:P-384", 0xc02c, 0x17),
                 (ec, "ECDHE-ECDSA-CHACHA20-POLY1305", "X25519:P-256", 0xcca9, 0x1d)]
        for (cert, chain), cipher, groups, suite, group in cases:
            port = self.server(cert, ["-no_tls1_3", "-cipher", cipher, "-groups", groups], chain)
            conn, data = self.fetch(port, tls12=True)
            self.assertTrue(data.startswith(b"HTTP/1.0 200"), (cipher, data[:60]))
            self.assertGreater(len(data), 1000)
            self.assertEqual((conn.version, conn.suite, conn.group), (0x0303, suite, group))

    def test_tls12_signature_kinds(self):
        for sig in ("RSA+SHA256", "RSA+SHA384", "RSA+SHA512", "RSA-PSS+SHA256"):
            conn, _ = self.fetch(self.server("leafrsa", ["-no_tls1_3", "-sigalgs", sig]), tls12=True)
            self.assertEqual(conn.version, 0x0303)

    def test_tls13_still_preferred_when_tls12_is_allowed(self):
        conn, _ = self.fetch(self.server("leafrsa"), tls12=True)
        self.assertEqual(conn.version, 0x0304)

    def test_tls12_refuses_bad_certificates_and_old_ciphers(self):
        only12 = ["-no_tls1_3"]
        for cert, chain, host, expected in (("leafec", "inter", "other.host", "different website"),
                                            ("leafevil", None, "localhost", "trusted authority")):
            with self.assertRaises(tls.TLSError) as cm:
                self.fetch(self.server(cert, only12, chain), host, tls12=True)
            self.assertIn(expected, str(cm.exception))
        for cipher in ("AES128-GCM-SHA256", "ECDHE-RSA-AES128-SHA256", "DHE-RSA-AES128-GCM-SHA256"):
            with self.assertRaises(tls.TLSError) as cm:
                self.fetch(self.server("leafrsa", only12 + ["-cipher", cipher]), tls12=True)
            self.assertIn("handshake failure", str(cm.exception))

    def test_tls12_notices_tampering(self):
        def flip(ctype, hs_type, offset):
            """Flip one bit in the first record of this kind (hs_type: first handshake byte or None)."""
            state = {"buf": b"", "done": False, "ccs": False}

            def change(data):
                # the test server's records arrive whole or in pieces: collect whole ones
                state["buf"] += data
                out = b""
                while len(state["buf"]) >= 5:
                    n = 5 + struct_len(state["buf"])
                    if len(state["buf"]) < n:
                        break
                    rec, state["buf"] = state["buf"][:n], state["buf"][n:]
                    encrypted = state["ccs"]
                    if rec[0] == 20:
                        state["ccs"] = True
                    hit = rec[0] == ctype and (rec[5] == hs_type if hs_type is not None else encrypted)
                    if hit and not state["done"]:
                        state["done"] = True
                        rec = rec[:offset] + bytes([rec[offset] ^ 1]) + rec[offset + 1:] if offset >= 0 else \
                            rec[:offset] + bytes([rec[offset] ^ 1]) + (rec[offset + 1:] if offset < -1 else b"")
                    out += rec
                if out:
                    return out
                return change(self.current.recv(65536)) if data else b""
            return change

        def struct_len(buf):
            return int.from_bytes(buf[3:5], "big")

        port = self.server("leafrsa", ["-no_tls1_3"])
        for args, expected in (((22, 12, -1), "signature check failed"),      # the server's key exchange
                               ((22, None, -1), "damaged"),                   # its Finished message
                               ((23, None, 20), "damaged")):                  # the page itself
            sock = socket.create_connection(("127.0.0.1", port), 10)
            self.current = sock
            with self.assertRaises(tls.TLSError) as cm:
                conn = tls.TLSClient(Tamper(sock, flip(*args)), "localhost", self.roots, allow_tls12=True).handshake()
                conn.sendall(b"GET / HTTP/1.0\r\n\r\n")
                while conn.recv():
                    pass
            self.assertIn(expected, str(cm.exception))
            sock.close()

    def test_tls12_change_cipher_spec_too_early_is_refused(self):
        port = self.server("leafrsa", ["-no_tls1_3"])
        state = {"n": 0}

        def early(data):
            state["n"] += 1
            if state["n"] != 1:
                return data
            n = 5 + int.from_bytes(data[3:5], "big")
            return data[:n] + b"\x14\x03\x03\x00\x01\x01" + data[n:]
        with self.assertRaises(tls.TLSError) as cm:
            self.fetch(port, tls12=True, change=early)
        self.assertIn("unexpected message", str(cm.exception))

    def test_talked_down_to_tls12_is_noticed(self):
        """A server that knows TLS 1.3 while the connection ends up on 1.2: someone interfered."""
        real = tls._ext
        tls._ext = lambda kind, body: real(kind, b"\x02\x03\x03" if kind == 43 else body)
        try:
            with self.assertRaises(tls.TLSError) as cm:
                self.fetch(self.server("leafrsa"), tls12=True)
        finally:
            tls._ext = real
        self.assertIn("weakened", str(cm.exception))

    def test_gigachat_login_over_tls12_and_chat_over_tls13(self):
        """As in the game: the login server only knows TLS 1.2, the chat server knows 1.3."""
        login = fake_ai.start_tls(self.p("leafrsa.crt"), self.p("leafrsa.key"), only_tls12=True)
        chat = fake_ai.start_tls(self.p("leafrsa.crt"), self.p("leafrsa.key"))
        core.set_mod_dir(tempfile.mkdtemp())
        with open(settings.path(), "w") as fh:
            fh.write("use_ollama = no\ngigachat_key = %s\ngigachat_url = https://localhost:%d/giga/v1\n"
                     "gigachat_login_url = https://login.test.local:%d/gigalogin/api/v2/oauth\n"
                     % (fake_ai.GIGA_KEY, chat.server_address[1], login.server_address[1]))
        real_connect = socket.create_connection
        socket.create_connection = lambda addr, *a: real_connect(("127.0.0.1", addr[1]), *a)
        web.FORCE_OWN_TLS[0] = True
        web.ROOTS_PEM_OVERRIDE[0] = open(self.p("roots.pem")).read()
        web._roots[0] = None
        ai._logins.clear()
        no_proxy = os.environ["NO_PROXY"]
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = no_proxy + ",test.local"
        try:
            self.assertIn("protocol version", ai.test_connection()["info"])      # not allowed for just any host
            web.TLS12_HOSTS.add("login.test.local")
            self.assertIn("GigaChat: works", ai.test_connection()["info"])
        finally:
            socket.create_connection = real_connect
            os.environ["NO_PROXY"] = os.environ["no_proxy"] = no_proxy
            web.TLS12_HOSTS.discard("login.test.local")
            web.FORCE_OWN_TLS[0] = False
            web.ROOTS_PEM_OVERRIDE[0] = None
            web._roots[0] = None
            login.shutdown()
            chat.shutdown()

    def test_whole_chat_over_https_without_ssl_module(self):
        """Gemini-style request through ai.py -> web.py -> tls.py, as in the game."""
        srv = fake_ai.start_tls(self.p("leafec.crt"), self.p("leafec.key"), self.p("inter.crt"))
        tmp = tempfile.mkdtemp()
        core.set_mod_dir(tmp)
        port = srv.server_address[1]
        with open(settings.path(), "w") as fh:
            fh.write(fake_ai.settings_text(port, ollama="no", groq="").replace("http://127.0.0.1", "https://localhost"))
        web.FORCE_OWN_TLS[0] = True
        web.ROOTS_PEM_OVERRIDE[0] = open(self.p("roots.pem")).read()
        web._roots[0] = None
        try:
            self.assertEqual(ai.capabilities()["secure_method"], "simulka")
            ai.CHAIN.__init__()
            resp = ai.chat({"style": "talk", "message": "Hi!", "save_id": "s",
                            "actor": {"id": "1", "name": "Alex"}, "target": {"id": "2", "name": "Mia"},
                            "context": {}})
            self.assertTrue(resp["ok"], resp)
            self.assertEqual(resp["reply"], "Reply from gemini")
            fake_ai.BEHAVIOUR["gemini"] = "401"
            self.assertIn("Gemini key looks wrong", ai.test_connection()["info"])
        finally:
            fake_ai.BEHAVIOUR.clear()
            web.FORCE_OWN_TLS[0] = False
            web.ROOTS_PEM_OVERRIDE[0] = None
            web._roots[0] = None
            srv.shutdown()


@unittest.skipUnless(shutil.which("openssl"), "openssl command not installed")
class SetupMessageOrder(unittest.TestCase):
    """A small TLS 1.3 server made of the mod's own helpers: the setup messages must come in order."""
    EE, CERT, VERIFY, FIN = 8, 11, 15, 20
    RIGHT = (EE, CERT, VERIFY, FIN)

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        p = make_pki(cls.dir)
        cls.roots = x509.RootStore(open(p("roots.pem")).read())
        cls.certs = [x509.pem_blocks(open(p(n + ".crt")).read())[0] for n in ("leafec", "inter")]
        _openssl("ec", "-in", p("leafec.key"), "-outform", "DER", "-out", p("leafec.der"))
        with open(p("leafec.der"), "rb") as fh:
            cls.key = int.from_bytes(fh.read().split(b"\x02\x01\x01\x04\x20", 1)[1][:32], "big")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def sign(self, transcript_hash):
        curve = crypto.P256
        content = b"\x20" * 64 + b"TLS 1.3, server CertificateVerify\x00" + transcript_hash
        z, k = int.from_bytes(crypto.digest("sha256", content), "big"), 0x1234567
        r = curve.mul(k, curve.g)[0] % curve.n
        s = pow(k, curve.n - 2, curve.n) * (z + r * self.key) % curve.n

        def number(x):
            b = x.to_bytes(x.bit_length() // 8 + 1, "big")
            return b"\x02" + tls._u8(b)
        return b"\x30" + tls._u8(number(r) + number(s))

    def serve(self, sock, order, suite, one_record, wrong_signature, after_hello, after_finished, got):
        conn = tls.TLSClient(sock, "", None)      # used for its record layer only
        _, body, hello = conn._read_handshake()
        r = tls._Reader(body)
        r.take(34)
        session = r.vec8()
        r.vec16(), r.vec8()
        exts = tls._Reader(r.vec16())
        while True:
            kind, data = exts.u16(), exts.vec16()
            if kind == 51:
                break
        shares = tls._Reader(tls._Reader(data).vec16())
        shares.u16()
        priv, pub = crypto.x25519_keypair()
        shared = crypto.x25519(priv, shares.vec16())
        body = (b"\x03\x03" + crypto.random_bytes(32) + tls._u8(session) + suite.to_bytes(2, "big") + b"\x00" +
                tls._u16(tls._ext(43, b"\x03\x04") + tls._ext(51, b"\x00\x1d" + tls._u16(pub))))
        messages = [hello, b"\x02" + tls._u24(body)]
        conn.version = 0x0304
        conn._write_record(tls.CT_HANDSHAKE, messages[1] + after_hello)

        name = tls.SUITES[suite][2]
        size = crypto.HASH_LEN[name]
        label = crypto.hkdf_expand_label

        def so_far():
            return crypto.digest(name, b"".join(messages))

        def step(secret, value):
            return crypto.hkdf_extract(name, label(name, secret, b"derived", crypto.digest(name, b""), size), value)
        hs = step(crypto.hkdf_extract(name, bytes(size), bytes(size)), shared)
        c_hs, s_hs = (label(name, hs, x, so_far(), size) for x in (b"c hs traffic", b"s hs traffic"))
        conn._write_keys, conn._read_keys = tls._Keys(suite, s_hs), tls._Keys(suite, c_hs)
        flight = []
        for kind in order:
            if kind == self.EE:
                body = b"\x00\x00"
            elif kind == self.CERT:
                body = b"\x00" + tls._u24(b"".join(tls._u24(c) + b"\x00\x00" for c in self.certs))
            elif kind == self.VERIFY:
                body = b"\x04\x03" + tls._u16(self.sign(so_far() if not wrong_signature else bytes(size)))
            elif kind == self.FIN:
                body = crypto.hmac(name, label(name, s_hs, b"finished", b"", size), so_far())
            else:
                body = b"\x00\x00\x00"
            messages.append(bytes([kind]) + tls._u24(body))
            flight.append(messages[-1])
        flight[-1] += after_finished
        for part in [b"".join(flight)] if one_record else flight:
            conn._write_record(tls.CT_HANDSHAKE, part)
        master = step(hs, bytes(size))
        c_ap, s_ap = (label(name, master, x, so_far(), size) for x in (b"c ap traffic", b"s ap traffic"))
        try:
            conn._read_handshake()                # the client's Finished
            got.append("finished")
            conn._write_keys, conn._read_keys = tls._Keys(suite, s_ap), tls._Keys(suite, c_ap)
            got.append(conn.recv())
            conn.sendall(b"pong")
        except tls.TLSError:
            pass

    def connect(self, order, suite=0x1303, one_record=False, wrong_signature=False, after_hello=b"",
                after_finished=b""):
        """(the error or None, what the server got after its own messages)"""
        ours, theirs = socket.socketpair()
        ours.settimeout(10)
        theirs.settimeout(10)
        got = []
        server = threading.Thread(target=self.serve, args=(theirs, order, suite, one_record, wrong_signature,
                                                           after_hello, after_finished, got))
        server.start()
        error = None
        try:
            conn = tls.TLSClient(ours, "localhost", self.roots).handshake()
            conn.sendall(b"ping")
            self.assertEqual(conn.recv(), b"pong")
        except tls.TLSError as e:
            error = str(e)
        finally:
            ours.close()
            server.join(10)
            theirs.close()
        return error, got

    def test_right_order_works(self):
        for suite in tls.SUITES:
            for one_record in (False, True):
                self.assertEqual(self.connect(self.RIGHT, suite, one_record), (None, ["finished", b"ping"]))

    def test_any_other_order_is_refused(self):
        ee, cert, verify, fin = self.RIGHT
        for order in ((ee, cert, fin), (ee, verify, fin), (cert, verify, fin), (ee, fin), (fin,),      # missing
                      (cert, ee, verify, fin), (ee, verify, cert, fin), (ee, cert, fin, verify),       # swapped
                      (ee, ee, cert, verify, fin), (ee, cert, cert, verify, fin),                      # repeated
                      (ee, cert, verify, verify, fin), (ee, cert, verify, cert, fin),
                      (ee, cert, verify, ee, fin), (ee, cert, verify, 4, fin), (4,) + self.RIGHT):     # extra
            for one_record in (False, True):
                with self.subTest(order=order, one_record=one_record):
                    error, got = self.connect(order, one_record=one_record)
                    self.assertIn("unexpected handshake message", str(error))
                    self.assertEqual(got, [])

    def test_wrong_signature_is_refused(self):
        self.assertEqual(self.connect(self.RIGHT, wrong_signature=True), ("server's signature check failed", []))

    def test_certificate_request_has_its_own_message(self):
        error, got = self.connect((8, 13, 11, 15, 20))
        self.assertEqual((error, got), ("server asked for a client certificate", []))

    def test_nothing_may_be_left_over_where_the_keys_change(self):
        for extra in ({"after_hello": b"\x08\x00\x00\x02\x00\x00"}, {"after_hello": b"\x08"},
                      {"after_finished": b"\x04\x00\x00\x00"}, {"after_finished": b"\x04"}):
            with self.subTest(**extra):
                self.assertEqual(self.connect(self.RIGHT, **extra), ("unexpected answer from the server", []))


if __name__ == "__main__":
    unittest.main()
