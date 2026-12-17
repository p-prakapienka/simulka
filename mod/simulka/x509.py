"""Certificate checking for Simulka's own secure connections.

Checks what a browser checks before trusting a server: the certificate is
for the host we asked for, every certificate is within its dates, each one is
signed by the next, intermediates are allowed to act as CAs, and the chain
ends in a root from the bundled Mozilla/certifi list (cacert.pem).
"""
import base64
import calendar
import struct

from simulka import crypto


class CertError(Exception):
    pass


# --------------------------------------------------------------------------
# DER
# --------------------------------------------------------------------------

def der_read(data, pos=0):
    """Returns (tag, value_start, value_end, next_pos)."""
    if pos + 2 > len(data):
        raise CertError("truncated certificate data")
    tag = data[pos]
    ln = data[pos + 1]
    pos += 2
    if ln & 0x80:
        n = ln & 0x7f
        if n == 0 or n > 4 or pos + n > len(data):
            raise CertError("bad length in certificate data")
        ln = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    end = pos + ln
    if end > len(data):
        raise CertError("truncated certificate data")
    return tag, pos, end, end


def der_items(data, start, end):
    """Yields (tag, value_start, value_end, whole_start) for each element."""
    pos = start
    while pos < end:
        tag, vs, ve, nxt = der_read(data, pos)
        yield tag, vs, ve, pos
        pos = nxt


def der_oid(raw):
    first = raw[0]
    parts = [min(first // 40, 2), first - 40 * min(first // 40, 2)]
    val = 0
    for b in raw[1:]:
        val = (val << 7) | (b & 0x7f)
        if not b & 0x80:
            parts.append(val)
            val = 0
    return ".".join(str(p) for p in parts)


def der_int(raw):
    return int.from_bytes(raw, "big", signed=True)


OID_RSA = "1.2.840.113549.1.1.1"
OID_RSA_PSS = "1.2.840.113549.1.1.10"
OID_EC = "1.2.840.10045.2.1"
CURVES = {"1.2.840.10045.3.1.7": crypto.P256, "1.3.132.0.34": crypto.P384}
SIG_ALGS = {
    "1.2.840.113549.1.1.11": ("rsa", "sha256"),
    "1.2.840.113549.1.1.12": ("rsa", "sha384"),
    "1.2.840.113549.1.1.13": ("rsa", "sha512"),
    "1.2.840.10045.4.3.2": ("ecdsa", "sha256"),
    "1.2.840.10045.4.3.3": ("ecdsa", "sha384"),
    "1.2.840.10045.4.3.4": ("ecdsa", "sha512"),
}
EXT_SAN = "2.5.29.17"
EXT_BASIC = "2.5.29.19"
EXT_KEY_USAGE = "2.5.29.15"
# Critical extensions we understand or that don't affect whether a chain is valid for TLS here
KNOWN_CRITICAL = {EXT_SAN, EXT_BASIC, EXT_KEY_USAGE, "2.5.29.37", "2.5.29.32", "2.5.29.30",
                  "2.5.29.36", "2.5.29.54", "2.5.29.14", "2.5.29.35"}


def _parse_time(tag, raw):
    s = raw.decode("ascii")
    if tag == 0x17:   # UTCTime YYMMDDHHMMSSZ
        year = int(s[0:2])
        year += 1900 if year >= 50 else 2000
        rest = s[2:]
    elif tag == 0x18:  # GeneralizedTime YYYYMMDDHHMMSSZ
        year = int(s[0:4])
        rest = s[4:]
    else:
        raise CertError("bad certificate time")
    if not rest.endswith("Z") or len(rest) != 11:
        raise CertError("unsupported certificate time format")
    mo, d, h, mi, se = int(rest[0:2]), int(rest[2:4]), int(rest[4:6]), int(rest[6:8]), int(rest[8:10])
    return calendar.timegm((year, mo, d, h, mi, se, 0, 0, 0))


class PublicKey(object):
    def __init__(self, kind, rsa=None, curve=None, point=None):
        self.kind = kind          # "rsa" or "ecdsa"
        self.rsa = rsa            # (n, e)
        self.curve = curve
        self.point = point

    def verify(self, hash_name, msg, sig, pss=False):
        """sig is the raw signature bytes (DER SEQUENCE{r, s} for ECDSA)."""
        if self.kind == "rsa":
            n, e = self.rsa
            if n.bit_length() < 2048:
                return False
            if pss:
                return crypto.rsa_pss_verify(n, e, hash_name, msg, sig)
            return crypto.rsa_pkcs1_verify(n, e, hash_name, msg, sig)
        try:
            tag, vs, ve, nxt = der_read(sig)
            if tag != 0x30 or nxt != len(sig):
                return False
            items = list(der_items(sig, vs, ve))
            if len(items) != 2 or items[0][0] != 2 or items[1][0] != 2:
                return False
            r = der_int(sig[items[0][1]:items[0][2]])
            s = der_int(sig[items[1][1]:items[1][2]])
        except CertError:
            return False
        return self.curve.verify(self.point, crypto.digest(hash_name, msg), r, s)


def parse_public_key(data, start, end):
    """SubjectPublicKeyInfo -> PublicKey, or None if the key type isn't supported."""
    items = list(der_items(data, start, end))
    alg = list(der_items(data, items[0][1], items[0][2]))
    oid = der_oid(data[alg[0][1]:alg[0][2]])
    bits = data[items[1][1] + 1:items[1][2]]   # skip the "unused bits" byte
    if oid == OID_RSA:
        tag, vs, ve, _ = der_read(bits)
        nums = list(der_items(bits, vs, ve))
        n = der_int(bits[nums[0][1]:nums[0][2]])
        e = der_int(bits[nums[1][1]:nums[1][2]])
        return PublicKey("rsa", rsa=(n, e))
    if oid == OID_EC and len(alg) > 1 and alg[1][0] == 0x06:
        curve = CURVES.get(der_oid(data[alg[1][1]:alg[1][2]]))
        if curve is None:
            return None
        try:
            return PublicKey("ecdsa", curve=curve, point=curve.decode_point(bits))
        except ValueError:
            return None
    return None


class Certificate(object):
    def __init__(self, der):
        self.der = der = bytes(der)
        tag, vs, ve, nxt = der_read(der)
        if tag != 0x30 or nxt != len(der):
            raise CertError("not a certificate")
        top = list(der_items(der, vs, ve))
        if len(top) != 3:
            raise CertError("not a certificate")
        t_tag, t_vs, t_ve, t_start = top[0]
        self.tbs = der[t_start:t_ve]
        alg = list(der_items(der, top[1][1], top[1][2]))
        self.sig_oid = der_oid(der[alg[0][1]:alg[0][2]])
        self.signature = der[top[2][1] + 1:top[2][2]]

        fields = list(der_items(der, t_vs, t_ve))
        i = 0
        if fields[0][0] == 0xa0:   # [0] version
            i = 1
        # serial, signature alg, issuer, validity, subject, spki
        self.issuer = der[fields[i + 2][3]:fields[i + 2][2]]
        validity = list(der_items(der, fields[i + 3][1], fields[i + 3][2]))
        self.not_before = _parse_time(validity[0][0], der[validity[0][1]:validity[0][2]])
        self.not_after = _parse_time(validity[1][0], der[validity[1][1]:validity[1][2]])
        self.subject = der[fields[i + 4][3]:fields[i + 4][2]]
        self._spki = (fields[i + 5][1], fields[i + 5][2])
        self._key = False
        self.dns_names = []
        self.ip_addresses = []
        self.is_ca = False
        self.key_usage = None
        self.unknown_critical = []
        for tag, vs, ve, _ in fields[i + 6:]:
            if tag == 0xa3:
                self._parse_extensions(der, vs, ve)

    def _parse_extensions(self, der, vs, ve):
        tag, s, e, _ = der_read(der, vs)
        for _, xs, xe, _ in der_items(der, s, e):
            parts = list(der_items(der, xs, xe))
            oid = der_oid(der[parts[0][1]:parts[0][2]])
            critical = len(parts) == 3 and der[parts[1][1]:parts[1][2]] != b"\x00"
            val_s, val_e = parts[-1][1], parts[-1][2]
            if oid == EXT_SAN:
                _, ns, ne, _ = der_read(der, val_s)
                for ntag, nvs, nve, _ in der_items(der, ns, ne):
                    if ntag == 0x82:
                        self.dns_names.append(der[nvs:nve].decode("ascii", "replace").lower())
                    elif ntag == 0x87:
                        self.ip_addresses.append(der[nvs:nve])
            elif oid == EXT_BASIC:
                _, bs, be, _ = der_read(der, val_s)
                for btag, bvs, bve, _ in der_items(der, bs, be):
                    if btag == 0x01:
                        self.is_ca = der[bvs:bve] != b"\x00"
            elif oid == EXT_KEY_USAGE:
                _, ks, ke, _ = der_read(der, val_s)
                bits = der[ks + 1:ke]
                self.key_usage = int.from_bytes((bits + b"\x00\x00")[:2], "big")
            elif critical and oid not in KNOWN_CRITICAL:
                self.unknown_critical.append(oid)

    @property
    def public_key(self):
        if self._key is False:
            self._key = parse_public_key(self.der, *self._spki)
        return self._key

    def can_sign_certs(self):
        if not self.is_ca:
            return False
        # keyCertSign is bit 5, counted from the most significant bit of the first byte
        return self.key_usage is None or bool(self.key_usage & (0x8000 >> 5))

    def signed_by(self, issuer_key):
        alg = SIG_ALGS.get(self.sig_oid)
        if alg is None or issuer_key is None or issuer_key.kind != alg[0]:
            return False
        return issuer_key.verify(alg[1], self.tbs, self.signature)

    def matches_host(self, host):
        host = host.lower().rstrip(".")
        if _is_ip(host):
            packed = _pack_ip(host)
            return packed is not None and packed in self.ip_addresses
        for name in self.dns_names:
            name = name.rstrip(".")
            if name == host:
                return True
            if name.startswith("*.") and "." in host:
                label, rest = host.split(".", 1)
                if rest == name[2:] and label and rest.count(".") >= 1:
                    return True
        return False


def _is_ip(host):
    return all(p.isdigit() for p in host.split(".")) and host.count(".") == 3


def _pack_ip(host):
    try:
        parts = [int(p) for p in host.split(".")]
        if all(0 <= p <= 255 for p in parts):
            return bytes(parts)
    except ValueError:
        pass
    return None


# --------------------------------------------------------------------------
# Trusted roots
# --------------------------------------------------------------------------

class RootStore(object):
    def __init__(self, pem_text):
        self.by_subject = {}
        for der in pem_blocks(pem_text):
            try:
                cert = Certificate(der)
            except (CertError, IndexError, ValueError):
                continue
            self.by_subject.setdefault(cert.subject, []).append(cert)
        self.count = sum(len(v) for v in self.by_subject.values())

    def issuers_of(self, cert):
        return self.by_subject.get(cert.issuer, [])


def pem_blocks(text):
    out = []
    lines = None
    for line in text.splitlines():
        line = line.strip()
        if line == "-----BEGIN CERTIFICATE-----":
            lines = []
        elif line == "-----END CERTIFICATE-----" and lines is not None:
            out.append(base64.b64decode("".join(lines)))
            lines = None
        elif lines is not None:
            lines.append(line)
    return out


def verify_chain(der_list, host, roots, now):
    """Raises CertError unless the server's certificates are valid for host. Returns the leaf."""
    if not der_list:
        raise CertError("the server sent no certificate")
    try:
        certs = [Certificate(d) for d in der_list]
    except (IndexError, ValueError, struct.error) as e:
        raise CertError("unreadable certificate (%s)" % e)
    leaf = certs[0]
    if not leaf.matches_host(host):
        raise CertError("certificate is for a different website (not %s)" % host)
    if leaf.public_key is None:
        raise CertError("unsupported certificate key type")
    current = leaf
    used = {0}
    for depth in range(8):
        if current.unknown_critical:
            raise CertError("certificate has an unsupported critical extension")
        if not (current.not_before - 300 <= now <= current.not_after + 300):
            raise CertError("certificate dates don't match this PC's date - check the PC clock")
        if depth and not current.can_sign_certs():
            raise CertError("certificate chain uses a non-CA certificate")
        for root in roots.issuers_of(current):
            if current.signed_by(root.public_key):
                return leaf
        nxt = None
        for idx, cand in enumerate(certs):
            if idx not in used and cand.subject == current.issuer and current.signed_by(cand.public_key):
                nxt = idx
                break
        if nxt is None:
            raise CertError("certificate is not from a trusted authority")
        used.add(nxt)
        current = certs[nxt]
    raise CertError("certificate chain too long")
