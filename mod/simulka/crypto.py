"""Small pure-Python cryptography for Simulka's own secure connections.

The Sims 4 ships Python without OpenSSL (no `ssl`, no `_hashlib`), so the
mod brings what TLS 1.3 needs: SHA-2, HMAC/HKDF, X25519, NIST P-256/P-384
(ECDH and ECDSA verification), RSA signature verification, AES-GCM and
ChaCha20-Poly1305. Only standard integer maths is used; everything here is
checked against published test vectors in tests/test_tls.py.

Written for Python 3.7 (the game's version): no pow(x, -1, m), no math.isqrt.
"""
import os
import struct

# --------------------------------------------------------------------------
# Hashes: the game's hashlib if it works, else pure Python
# --------------------------------------------------------------------------

_K256 = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]

_K512 = [
    0x428a2f98d728ae22, 0x7137449123ef65cd, 0xb5c0fbcfec4d3b2f, 0xe9b5dba58189dbbc, 0x3956c25bf348b538,
    0x59f111f1b605d019, 0x923f82a4af194f9b, 0xab1c5ed5da6d8118, 0xd807aa98a3030242, 0x12835b0145706fbe,
    0x243185be4ee4b28c, 0x550c7dc3d5ffb4e2, 0x72be5d74f27b896f, 0x80deb1fe3b1696b1, 0x9bdc06a725c71235,
    0xc19bf174cf692694, 0xe49b69c19ef14ad2, 0xefbe4786384f25e3, 0x0fc19dc68b8cd5b5, 0x240ca1cc77ac9c65,
    0x2de92c6f592b0275, 0x4a7484aa6ea6e483, 0x5cb0a9dcbd41fbd4, 0x76f988da831153b5, 0x983e5152ee66dfab,
    0xa831c66d2db43210, 0xb00327c898fb213f, 0xbf597fc7beef0ee4, 0xc6e00bf33da88fc2, 0xd5a79147930aa725,
    0x06ca6351e003826f, 0x142929670a0e6e70, 0x27b70a8546d22ffc, 0x2e1b21385c26c926, 0x4d2c6dfc5ac42aed,
    0x53380d139d95b3df, 0x650a73548baf63de, 0x766a0abb3c77b2a8, 0x81c2c92e47edaee6, 0x92722c851482353b,
    0xa2bfe8a14cf10364, 0xa81a664bbc423001, 0xc24b8b70d0f89791, 0xc76c51a30654be30, 0xd192e819d6ef5218,
    0xd69906245565a910, 0xf40e35855771202a, 0x106aa07032bbd1b8, 0x19a4c116b8d2d0c8, 0x1e376c085141ab53,
    0x2748774cdf8eeb99, 0x34b0bcb5e19b48a8, 0x391c0cb3c5c95a63, 0x4ed8aa4ae3418acb, 0x5b9cca4f7763e373,
    0x682e6ff3d6b2b8a3, 0x748f82ee5defb2fc, 0x78a5636f43172f60, 0x84c87814a1f0ab72, 0x8cc702081a6439ec,
    0x90befffa23631e28, 0xa4506cebde82bde9, 0xbef9a3f7b2c67915, 0xc67178f2e372532b, 0xca273eceea26619c,
    0xd186b8c721c0c207, 0xeada7dd6cde0eb1e, 0xf57d4f7fee6ed178, 0x06f067aa72176fba, 0x0a637dc5a2c898a6,
    0x113f9804bef90dae, 0x1b710b35131c471b, 0x28db77f523047d84, 0x32caab7b40c72493, 0x3c9ebe0a15c9bebc,
    0x431d67c49c100d4c, 0x4cc5d4becb3e42b6, 0x597f299cfc657e2a, 0x5fcb6fab3ad6faec, 0x6c44198c4a475817]

_IV256 = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]
_IV512 = [0x6a09e667f3bcc908, 0xbb67ae8584caa73b, 0x3c6ef372fe94f82b, 0xa54ff53a5f1d36f1,
          0x510e527fade682d1, 0x9b05688c2b3e6c1f, 0x1f83d9abfb41bd6b, 0x5be0cd19137e2179]
_IV384 = [0xcbbb9d5dc1059ed8, 0x629a292a367cd507, 0x9159015a3070dd17, 0x152fecd8f70e5939,
          0x67332667ffc00b31, 0x8eb44a8768581511, 0xdb0c2e0d64f98fa7, 0x47b5481dbefa4fa4]


def _sha256_py(data):
    m = 0xFFFFFFFF
    h = list(_IV256)
    ml = len(data) * 8
    data = bytes(data) + b"\x80" + b"\x00" * ((55 - len(data)) % 64) + struct.pack(">Q", ml)
    for off in range(0, len(data), 64):
        w = list(struct.unpack(">16I", data[off:off + 64]))
        for i in range(16, 64):
            x, y = w[i - 15], w[i - 2]
            s0 = ((x >> 7 | x << 25) ^ (x >> 18 | x << 14) ^ (x >> 3)) & m
            s1 = ((y >> 17 | y << 15) ^ (y >> 19 | y << 13) ^ (y >> 10)) & m
            w.append((w[i - 16] + s0 + w[i - 7] + s1) & m)
        a, b, c, d, e, f, g, hh = h
        for i in range(64):
            s1 = ((e >> 6 | e << 26) ^ (e >> 11 | e << 21) ^ (e >> 25 | e << 7)) & m
            t1 = (hh + s1 + ((e & f) ^ (~e & g)) + _K256[i] + w[i]) & m
            s0 = ((a >> 2 | a << 30) ^ (a >> 13 | a << 19) ^ (a >> 22 | a << 10)) & m
            t2 = (s0 + ((a & b) ^ (a & c) ^ (b & c))) & m
            a, b, c, d, e, f, g, hh = (t1 + t2) & m, a, b, c, (d + t1) & m, e, f, g
        h = [(x + y) & m for x, y in zip(h, (a, b, c, d, e, f, g, hh))]
    return struct.pack(">8I", *h)


def _sha512_py(data, iv=_IV512, out_words=8):
    m = 0xFFFFFFFFFFFFFFFF
    h = list(iv)
    ml = len(data) * 8
    data = bytes(data) + b"\x80" + b"\x00" * ((111 - len(data)) % 128) + struct.pack(">QQ", 0, ml)
    for off in range(0, len(data), 128):
        w = list(struct.unpack(">16Q", data[off:off + 128]))
        for i in range(16, 80):
            x, y = w[i - 15], w[i - 2]
            s0 = ((x >> 1 | x << 63) ^ (x >> 8 | x << 56) ^ (x >> 7)) & m
            s1 = ((y >> 19 | y << 45) ^ (y >> 61 | y << 3) ^ (y >> 6)) & m
            w.append((w[i - 16] + s0 + w[i - 7] + s1) & m)
        a, b, c, d, e, f, g, hh = h
        for i in range(80):
            s1 = ((e >> 14 | e << 50) ^ (e >> 18 | e << 46) ^ (e >> 41 | e << 23)) & m
            t1 = (hh + s1 + ((e & f) ^ (~e & g)) + _K512[i] + w[i]) & m
            s0 = ((a >> 28 | a << 36) ^ (a >> 34 | a << 30) ^ (a >> 39 | a << 25)) & m
            t2 = (s0 + ((a & b) ^ (a & c) ^ (b & c))) & m
            a, b, c, d, e, f, g, hh = (t1 + t2) & m, a, b, c, (d + t1) & m, e, f, g
        h = [(x + y) & m for x, y in zip(h, (a, b, c, d, e, f, g, hh))]
    return struct.pack(">8Q", *h)[:out_words * 8]


_PY_HASHES = {
    "sha256": _sha256_py,
    "sha384": lambda d: _sha512_py(d, _IV384, 6),
    "sha512": _sha512_py,
}
HASH_LEN = {"sha256": 32, "sha384": 48, "sha512": 64}
BLOCK_LEN = {"sha256": 64, "sha384": 128, "sha512": 128}
_HASH_FUNCS = {}


def _pick_hash(name):
    try:
        import hashlib
        fn = getattr(hashlib, name)
        if fn(b"abc").digest() == _PY_HASHES[name](b"abc"):
            return lambda d: fn(d).digest()
    except Exception:
        pass
    return _PY_HASHES[name]


def digest(name, data):
    fn = _HASH_FUNCS.get(name)
    if fn is None:
        fn = _HASH_FUNCS[name] = _pick_hash(name)
    return fn(bytes(data))


def hmac(name, key, msg):
    block = BLOCK_LEN[name]
    if len(key) > block:
        key = digest(name, key)
    key = key + b"\x00" * (block - len(key))
    inner = digest(name, bytes(k ^ 0x36 for k in key) + msg)
    return digest(name, bytes(k ^ 0x5c for k in key) + inner)


def hkdf_extract(name, salt, ikm):
    return hmac(name, salt or b"\x00" * HASH_LEN[name], ikm)


def hkdf_expand(name, prk, info, length):
    out, block, i = b"", b"", 1
    while len(out) < length:
        block = hmac(name, prk, block + info + bytes([i]))
        out += block
        i += 1
    return out[:length]


def hkdf_expand_label(name, secret, label, context, length):
    full = b"tls13 " + label
    info = struct.pack(">H", length) + bytes([len(full)]) + full + bytes([len(context)]) + context
    return hkdf_expand(name, secret, info, length)


def random_bytes(n):
    return os.urandom(n)


def const_eq(a, b):
    if len(a) != len(b):
        return False
    r = 0
    for x, y in zip(a, b):
        r |= x ^ y
    return r == 0


def i2b(n, length):
    return n.to_bytes(length, "big")


def b2i(b):
    return int.from_bytes(b, "big")


# --------------------------------------------------------------------------
# X25519 (RFC 7748)
# --------------------------------------------------------------------------

_P25519 = 2 ** 255 - 19
_A24 = 121665


def x25519(k, u):
    k = bytearray(k)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    k = int.from_bytes(bytes(k), "little")
    u = int.from_bytes(u, "little") & ((1 << 255) - 1)
    p = _P25519
    x1, x2, z2, x3, z3, swap = u, 1, 0, u, 1, 0
    for t in range(254, -1, -1):
        bit = (k >> t) & 1
        swap ^= bit
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a = (x2 + z2) % p
        aa = a * a % p
        b = (x2 - z2) % p
        bb = b * b % p
        e = (aa - bb) % p
        c = (x3 + z3) % p
        d = (x3 - z3) % p
        da = d * a % p
        cb = c * b % p
        x3 = (da + cb) ** 2 % p
        z3 = x1 * (da - cb) ** 2 % p
        x2 = aa * bb % p
        z2 = e * (aa + _A24 * e) % p
    if swap:
        x2, x3, z2, z3 = x3, x2, z3, z2
    return (x2 * pow(z2, p - 2, p) % p).to_bytes(32, "little")


def x25519_keypair():
    priv = random_bytes(32)
    return priv, x25519(priv, (9).to_bytes(32, "little"))


# --------------------------------------------------------------------------
# NIST curves P-256 and P-384: ECDH and ECDSA verification
# --------------------------------------------------------------------------

class Curve(object):
    def __init__(self, name, p, b, n, gx, gy, size):
        self.name, self.p, self.a, self.b, self.n = name, p, p - 3, b, n
        self.g = (gx, gy)
        self.size = size

    def on_curve(self, pt):
        if pt is None:
            return False
        x, y = pt
        p = self.p
        return 0 <= x < p and 0 <= y < p and (y * y - (x * x * x + self.a * x + self.b)) % p == 0

    # Jacobian coordinates (X, Y, Z); None is the point at infinity
    def _double(self, P):
        if P is None:
            return None
        X, Y, Z = P
        p = self.p
        if Y == 0:
            return None
        zz = Z * Z % p
        m = 3 * (X - zz) * (X + zz) % p   # a = -3
        yy = Y * Y % p
        s = 4 * X * yy % p
        x3 = (m * m - 2 * s) % p
        y3 = (m * (s - x3) - 8 * yy * yy) % p
        z3 = 2 * Y * Z % p
        return (x3, y3, z3)

    def _add(self, P, Q):
        if P is None:
            return Q
        if Q is None:
            return P
        p = self.p
        X1, Y1, Z1 = P
        X2, Y2, Z2 = Q
        z1z1 = Z1 * Z1 % p
        z2z2 = Z2 * Z2 % p
        u1 = X1 * z2z2 % p
        u2 = X2 * z1z1 % p
        s1 = Y1 * Z2 * z2z2 % p
        s2 = Y2 * Z1 * z1z1 % p
        if u1 == u2:
            if s1 != s2:
                return None
            return self._double(P)
        h = (u2 - u1) % p
        r = (s2 - s1) % p
        hh = h * h % p
        hhh = h * hh % p
        v = u1 * hh % p
        x3 = (r * r - hhh - 2 * v) % p
        y3 = (r * (v - x3) - s1 * hhh) % p
        z3 = h * Z1 * Z2 % p
        return (x3, y3, z3)

    def _affine(self, P):
        if P is None:
            return None
        X, Y, Z = P
        p = self.p
        zi = pow(Z, p - 2, p)
        zi2 = zi * zi % p
        return (X * zi2 % p, Y * zi2 * zi % p)

    def mul(self, k, pt):
        R = None
        Q = (pt[0], pt[1], 1)
        for bit in bin(k)[2:]:
            R = self._double(R)
            if bit == "1":
                R = self._add(R, Q)
        return self._affine(R)

    def mul2(self, k1, P1, k2, P2):
        """k1*P1 + k2*P2 (Shamir's trick)."""
        A = (P1[0], P1[1], 1)
        B = (P2[0], P2[1], 1)
        AB = self._add(A, B)
        R = None
        for i in range(max(k1.bit_length(), k2.bit_length()) - 1, -1, -1):
            R = self._double(R)
            b1, b2 = (k1 >> i) & 1, (k2 >> i) & 1
            if b1 and b2:
                R = self._add(R, AB)
            elif b1:
                R = self._add(R, A)
            elif b2:
                R = self._add(R, B)
        return self._affine(R)

    def decode_point(self, data):
        if len(data) != 1 + 2 * self.size or data[0] != 4:
            raise ValueError("unsupported EC point encoding")
        pt = (b2i(data[1:1 + self.size]), b2i(data[1 + self.size:]))
        if not self.on_curve(pt):
            raise ValueError("EC point is not on the curve")
        return pt

    def encode_point(self, pt):
        return b"\x04" + i2b(pt[0], self.size) + i2b(pt[1], self.size)

    def keypair(self):
        while True:
            d = b2i(random_bytes(self.size)) % self.n
            if d:
                break
        return d, self.encode_point(self.mul(d, self.g))

    def ecdh(self, d, peer):
        pt = self.mul(d, self.decode_point(peer))
        if pt is None:
            raise ValueError("bad ECDH result")
        return i2b(pt[0], self.size)

    def verify(self, pub_point, hash_bytes, r, s):
        n = self.n
        if not (0 < r < n and 0 < s < n):
            return False
        e = b2i(hash_bytes[:self.size]) if len(hash_bytes) > self.size else b2i(hash_bytes)
        if len(hash_bytes) * 8 > n.bit_length():
            e = b2i(hash_bytes) >> (len(hash_bytes) * 8 - n.bit_length())
        w = pow(s, n - 2, n)
        pt = self.mul2(e * w % n, self.g, r * w % n, pub_point)
        return pt is not None and pt[0] % n == r


P256 = Curve(
    "P-256",
    0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff,
    0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b,
    0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551,
    0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
    0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5, 32)

P384 = Curve(
    "P-384",
    2 ** 384 - 2 ** 128 - 2 ** 96 + 2 ** 32 - 1,
    0xb3312fa7e23ee7e4988e056be3f82d19181d9c6efe8141120314088f5013875ac656398d8a2ed19d2a85c8edd3ec2aef,
    0xffffffffffffffffffffffffffffffffffffffffffffffffc7634d81f4372ddf581a0db248b0a77aecec196accc52973,
    0xaa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab7,
    0x3617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f, 48)


# --------------------------------------------------------------------------
# RSA signature verification (PKCS #1 v1.5 and PSS)
# --------------------------------------------------------------------------

_DIGEST_INFO = {
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
    "sha384": bytes.fromhex("3041300d060960864801650304020205000430"),
    "sha512": bytes.fromhex("3051300d060960864801650304020305000440"),
}


def _rsa_open(n, e, sig):
    k = (n.bit_length() + 7) // 8
    if len(sig) != k:
        return None
    s = b2i(sig)
    if s >= n:
        return None
    return i2b(pow(s, e, n), k)


def rsa_pkcs1_verify(n, e, hash_name, msg, sig):
    em = _rsa_open(n, e, sig)
    if em is None:
        return False
    t = _DIGEST_INFO[hash_name] + digest(hash_name, msg)
    expected = b"\x00\x01" + b"\xff" * (len(em) - len(t) - 3) + b"\x00" + t
    return len(em) >= len(t) + 11 and const_eq(em, expected)


def _mgf1(hash_name, seed, length):
    out, i = b"", 0
    while len(out) < length:
        out += digest(hash_name, seed + struct.pack(">I", i))
        i += 1
    return out[:length]


def rsa_pss_verify(n, e, hash_name, msg, sig, salt_len=None):
    em = _rsa_open(n, e, sig)
    if em is None:
        return False
    hlen = HASH_LEN[hash_name]
    if salt_len is None:
        salt_len = hlen
    em_bits = n.bit_length() - 1
    em_len = (em_bits + 7) // 8
    em = em[-em_len:] if len(em) > em_len else em
    if em_len < hlen + salt_len + 2 or em[-1] != 0xbc:
        return False
    masked, h = em[:em_len - hlen - 1], em[em_len - hlen - 1:-1]
    zero_bits = 8 * em_len - em_bits
    if masked[0] >> (8 - zero_bits) if zero_bits else 0:
        return False
    db = bytes(a ^ b for a, b in zip(masked, _mgf1(hash_name, h, len(masked))))
    db = bytes([db[0] & (0xff >> zero_bits)]) + db[1:]
    ps_len = em_len - hlen - salt_len - 2
    if db[:ps_len] != b"\x00" * ps_len or db[ps_len] != 1:
        return False
    salt = db[ps_len + 1:]
    m2 = b"\x00" * 8 + digest(hash_name, msg) + salt
    return const_eq(digest(hash_name, m2), h)


# --------------------------------------------------------------------------
# AES (encryption only, as GCM needs) and AES-GCM
# --------------------------------------------------------------------------

def _make_aes_tables():
    sbox = [0] * 256
    p = q = 1
    while True:
        p = (p ^ (p << 1) ^ (0x1b if p & 0x80 else 0)) & 0xff
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xff
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1 | q >> 7) & 0xff) ^ ((q << 2 | q >> 6) & 0xff) ^ \
            ((q << 3 | q >> 5) & 0xff) ^ ((q << 4 | q >> 4) & 0xff)
        sbox[p] = x ^ 0x63
        if p == 1:
            break
    sbox[0] = 0x63
    t0 = []
    for s in sbox:
        s2 = ((s << 1) ^ (0x1b if s & 0x80 else 0)) & 0xff
        t0.append((s2 << 24) | (s << 16) | (s << 8) | (s2 ^ s))
    t1 = [(t >> 8 | t << 24) & 0xffffffff for t in t0]
    t2 = [(t >> 16 | t << 16) & 0xffffffff for t in t0]
    t3 = [(t >> 24 | t << 8) & 0xffffffff for t in t0]
    return sbox, t0, t1, t2, t3


_SBOX, _T0, _T1, _T2, _T3 = _make_aes_tables()


class AES(object):
    def __init__(self, key):
        if len(key) not in (16, 24, 32):
            raise ValueError("bad AES key length")
        nk = len(key) // 4
        self.rounds = nk + 6
        w = list(struct.unpack(">%dI" % nk, key))
        rcon = 1
        sb = _SBOX
        for i in range(nk, 4 * (self.rounds + 1)):
            t = w[i - 1]
            if i % nk == 0:
                t = ((sb[(t >> 16) & 255] << 24) | (sb[(t >> 8) & 255] << 16) |
                     (sb[t & 255] << 8) | sb[t >> 24]) ^ (rcon << 24)
                rcon = ((rcon << 1) ^ (0x1b if rcon & 0x80 else 0)) & 0xff
            elif nk > 6 and i % nk == 4:
                t = (sb[t >> 24] << 24) | (sb[(t >> 16) & 255] << 16) | (sb[(t >> 8) & 255] << 8) | sb[t & 255]
            w.append(w[i - nk] ^ t)
        self.rk = w

    def encrypt_block(self, block):
        rk = self.rk
        T0, T1, T2, T3, sb = _T0, _T1, _T2, _T3, _SBOX
        s0, s1, s2, s3 = struct.unpack(">4I", block)
        s0 ^= rk[0]
        s1 ^= rk[1]
        s2 ^= rk[2]
        s3 ^= rk[3]
        k = 4
        for _ in range(self.rounds - 1):
            t0 = T0[s0 >> 24] ^ T1[(s1 >> 16) & 255] ^ T2[(s2 >> 8) & 255] ^ T3[s3 & 255] ^ rk[k]
            t1 = T0[s1 >> 24] ^ T1[(s2 >> 16) & 255] ^ T2[(s3 >> 8) & 255] ^ T3[s0 & 255] ^ rk[k + 1]
            t2 = T0[s2 >> 24] ^ T1[(s3 >> 16) & 255] ^ T2[(s0 >> 8) & 255] ^ T3[s1 & 255] ^ rk[k + 2]
            t3 = T0[s3 >> 24] ^ T1[(s0 >> 16) & 255] ^ T2[(s1 >> 8) & 255] ^ T3[s2 & 255] ^ rk[k + 3]
            s0, s1, s2, s3 = t0, t1, t2, t3
            k += 4
        out = []
        for a, b, c, d in ((s0, s1, s2, s3), (s1, s2, s3, s0), (s2, s3, s0, s1), (s3, s0, s1, s2)):
            out.append(((sb[a >> 24] << 24) | (sb[(b >> 16) & 255] << 16) |
                        (sb[(c >> 8) & 255] << 8) | sb[d & 255]) ^ rk[k])
            k += 1
        return struct.pack(">4I", *out)


_GCM_R = 0xE1 << 120


def _gf_mult(x, y):
    z = 0
    v = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= v
        v = (v >> 1) ^ _GCM_R if v & 1 else v >> 1
    return z


class AESGCM(object):
    tag_len = 16

    def __init__(self, key):
        self.aes = AES(key)
        self.h = b2i(self.aes.encrypt_block(b"\x00" * 16))

    def _ghash(self, aad, ct):
        h = self.h
        y = 0
        for data in (aad, ct):
            for i in range(0, len(data), 16):
                blk = data[i:i + 16]
                y = _gf_mult(y ^ b2i(blk + b"\x00" * (16 - len(blk))), h)
        y = _gf_mult(y ^ ((len(aad) * 8) << 64 | (len(ct) * 8)), h)
        return y

    def _ctr(self, j0, data):
        out = bytearray()
        prefix, ctr = j0[:12], b2i(j0[12:])
        enc = self.aes.encrypt_block
        for i in range(0, len(data), 16):
            ctr = (ctr + 1) & 0xffffffff
            ks = enc(prefix + struct.pack(">I", ctr))
            blk = data[i:i + 16]
            out += bytes(a ^ b for a, b in zip(blk, ks))
        return bytes(out)

    def encrypt(self, nonce, plaintext, aad):
        j0 = nonce + b"\x00\x00\x00\x01"
        ct = self._ctr(j0, plaintext)
        tag = i2b(self._ghash(aad, ct) ^ b2i(self.aes.encrypt_block(j0)), 16)
        return ct + tag

    def decrypt(self, nonce, data, aad):
        if len(data) < 16:
            raise ValueError("record too short")
        ct, tag = data[:-16], data[-16:]
        j0 = nonce + b"\x00\x00\x00\x01"
        expected = i2b(self._ghash(aad, ct) ^ b2i(self.aes.encrypt_block(j0)), 16)
        if not const_eq(tag, expected):
            raise ValueError("bad record authentication tag")
        return self._ctr(j0, ct)


# --------------------------------------------------------------------------
# ChaCha20-Poly1305 (RFC 8439)
# --------------------------------------------------------------------------

def _chacha_block(key_words, counter, nonce_words):
    m = 0xffffffff
    s = [0x61707865, 0x3320646e, 0x79622d32, 0x6b206574] + key_words + [counter] + nonce_words
    x = list(s)

    def qr(a, b, c, d):
        x[a] = (x[a] + x[b]) & m
        t = x[d] ^ x[a]
        x[d] = ((t << 16) | (t >> 16)) & m
        x[c] = (x[c] + x[d]) & m
        t = x[b] ^ x[c]
        x[b] = ((t << 12) | (t >> 20)) & m
        x[a] = (x[a] + x[b]) & m
        t = x[d] ^ x[a]
        x[d] = ((t << 8) | (t >> 24)) & m
        x[c] = (x[c] + x[d]) & m
        t = x[b] ^ x[c]
        x[b] = ((t << 7) | (t >> 25)) & m

    for _ in range(10):
        qr(0, 4, 8, 12)
        qr(1, 5, 9, 13)
        qr(2, 6, 10, 14)
        qr(3, 7, 11, 15)
        qr(0, 5, 10, 15)
        qr(1, 6, 11, 12)
        qr(2, 7, 8, 13)
        qr(3, 4, 9, 14)
    return struct.pack("<16I", *[(a + b) & m for a, b in zip(x, s)])


def chacha20(key, counter, nonce, data):
    kw = list(struct.unpack("<8I", key))
    nw = list(struct.unpack("<3I", nonce))
    out = bytearray()
    for i in range(0, len(data), 64):
        ks = _chacha_block(kw, (counter + i // 64) & 0xffffffff, nw)
        out += bytes(a ^ b for a, b in zip(data[i:i + 64], ks))
    return bytes(out)


def poly1305(key, msg):
    r = int.from_bytes(key[:16], "little") & 0x0ffffffc0ffffffc0ffffffc0fffffff
    s = int.from_bytes(key[16:], "little")
    p = (1 << 130) - 5
    acc = 0
    for i in range(0, len(msg), 16):
        n = int.from_bytes(msg[i:i + 16] + b"\x01", "little")
        acc = (acc + n) * r % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")


class ChaCha20Poly1305(object):
    tag_len = 16

    def __init__(self, key):
        self.key = key

    def _tag(self, nonce, aad, ct):
        otk = chacha20(self.key, 0, nonce, b"\x00" * 32)

        def pad(b):
            return b + b"\x00" * (-len(b) % 16)
        mac_data = pad(aad) + pad(ct) + struct.pack("<QQ", len(aad), len(ct))
        return poly1305(otk, mac_data)

    def encrypt(self, nonce, plaintext, aad):
        ct = chacha20(self.key, 1, nonce, plaintext)
        return ct + self._tag(nonce, aad, ct)

    def decrypt(self, nonce, data, aad):
        if len(data) < 16:
            raise ValueError("record too short")
        ct, tag = data[:-16], data[-16:]
        if not const_eq(tag, self._tag(nonce, aad, ct)):
            raise ValueError("bad record authentication tag")
        return chacha20(self.key, 1, nonce, ct)
