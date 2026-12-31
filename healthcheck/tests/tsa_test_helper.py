"""Test-only deterministic RFC 3161 TSA builder (pure stdlib, loopback HTTP tests)."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

TEST_RSA_N = 0xad47b8247071a6f0f5774f44c21bb01b7c4ebe62e22e22ee4c841d6f9c870001613671353cc3ce00b4144e472211e8861deb577318ad123b292a6faaef28b476e00b631e46cde1cc83f4c176d866fa5685b0e32c34275ee02db9f04fcb1e41ab168eda0d268add4b5be5878f68c3f8266b392283a3ed99a0319e1ab8ddb554f6ceb3ee08c5e4d8686353e6c827666f7fb4942feab5c1827a5fcda5eb5dfde9e3ba9a6a248206622986c804822caea3e873e553cfd93536e39ac947adbb2fe377332a211364d06e7a1fa19815d5e626f0bc6699062adfcb3cb11d9db2b59b91f6d8b376884f7be87219c82dd5e4172e50e16754bfe9323638ed3b526e0cf2432d
TEST_RSA_E = 65537
TEST_RSA_D = 0xa7f68b121744b353823c8243ddfbc4baffc5bc5a516ff340163f41e13c52c7b88ea89d17c3acf0f4519a153e7251f5987b4bf25a88a2cab739f1fe882c86c2573059195cf1b90394a09c1123c82419a8e0b253a23773aa4d97455321a57bd09faca00fd10b793384a6b158b3b413b1685c2ae7bfbe98c37f3a594d01c136d2014a49750c945f75d21364e653809fe640391ea4b1e790508eb1b8aebee2cd4a8138938a3b76fde2e1ba78a1ac507ff6dee793e4c5ff97926cf08fd5051ad5ff1a3a832193b235869cbf797d231ccdedb928c9ee86d52d08aaad4dd9d8de41e74ec4c11466bb1d559fa3179cd933d56e3d06b70e2538b31f851f9ba3cd1a19c4c1

N = "2.16.840.1.101.3.4.2.1"
SHA1_OID = "1.3.14.3.2.26"
RSA_OID = "1.2.840.113549.1.1.1"
SHA256_RSA = "1.2.840.113549.1.1.11"


def tlv(tag: int, content: bytes) -> bytes:
    n = len(content)
    if n < 128:
        hdr = bytes([tag, n])
    elif n < 256:
        hdr = bytes([tag, 0x81, n])
    else:
        hdr = bytes([tag, 0x82]) + n.to_bytes(2, "big")
    return hdr + content


def seq(*parts: bytes) -> bytes:
    return tlv(0x30, b"".join(parts))


def oid(text: str) -> bytes:
    nums = [int(x) for x in text.split(".")]
    out = bytearray([40 * nums[0] + nums[1]])
    for v in nums[2:]:
        st = [v & 127]
        v >>= 7
        while v:
            st.append(128 | (v & 127))
            v >>= 7
        out.extend(reversed(st))
    return tlv(6, bytes(out))


def integer(v: int) -> bytes:
    b = v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")
    if b[0] & 0x80:
        b = b"\x00" + b
    return tlv(2, b)


def alg(h: str) -> bytes:
    return seq(oid(N if h == "sha256" else SHA1_OID), tlv(5, b""))


def rsa_sign(data: bytes, h: str) -> bytes:
    prefix = bytes.fromhex("3031300d060960864801650304020105000420" if h == "sha256" else "3021300906052b0e03021a05000414")
    t = prefix + hashlib.new(h, data).digest()
    k = (TEST_RSA_N.bit_length() + 7) // 8
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return pow(int.from_bytes(em, "big"), TEST_RSA_D, TEST_RSA_N).to_bytes(k, "big")


def read_tlv(buf: bytes, pos: int):
    tag = buf[pos]
    pos += 1
    lb = buf[pos]
    pos += 1
    if lb & 128:
        cnt = lb & 127
        n = int.from_bytes(buf[pos:pos + cnt], "big")
        pos += cnt
    else:
        n = lb
    return tag, pos, pos + n


def make_cert() -> tuple[bytes, bytes, bytes]:
    name = seq(tlv(0x31, seq(seq(oid("2.5.4.3"), tlv(0x0C, b"Verovo Test TSA")))))
    validity = seq(tlv(0x18, b"20200101000000Z"), tlv(0x18, b"20400101000000Z"))
    spki = seq(seq(oid(RSA_OID), tlv(5, b"")),
               tlv(3, b"\x00" + seq(integer(TEST_RSA_N), integer(TEST_RSA_E))))
    tbs = seq(tlv(0xA0, integer(2)), integer(7001), seq(oid(SHA256_RSA), tlv(5, b"")), name, validity, name, spki)
    cert = seq(tbs, seq(oid(SHA256_RSA), tlv(5, b"")), tlv(3, b"\x00" + rsa_sign(tbs, "sha256")))
    import hashlib as _h
    cert_pin = _h.sha256(cert).hexdigest()
    return cert, name, bytes.fromhex(cert_pin)


def build_tsr(imprint: bytes, nonce: Optional[int], h: str = "sha256") -> tuple[bytes, str]:
    cert, name, pin = make_cert()
    fields = [integer(1), oid("1.2.3.4"), seq(alg("sha256"), tlv(4, imprint)), integer(55501),
              tlv(0x18, datetime.now(timezone.utc).strftime("%Y%m%d%H%M%SZ").encode("ascii"))]
    if nonce is not None:
        fields.append(integer(nonce))
    econtent = seq(*fields)
    md = hashlib.new(h, econtent).digest()
    ct_attr = seq(oid("1.2.840.113549.1.9.3"), tlv(0x31, oid("1.2.840.113549.1.9.16.1.4")))
    md_attr = seq(oid("1.2.840.113549.1.9.4"), tlv(0x31, tlv(4, md)))
    body = b"".join(sorted([ct_attr, md_attr]))
    sig = rsa_sign(tlv(0x31, body), h)
    si = seq(integer(1), seq(name, integer(7001)), alg(h), tlv(0xA0, body),
             seq(oid(RSA_OID), tlv(5, b"")), tlv(4, sig))
    encap = seq(oid("1.2.840.113549.1.9.16.1.4"), tlv(0xA0, tlv(4, econtent)))
    sdata = seq(integer(3), tlv(0x31, alg(h)), encap, tlv(0xA0, cert), tlv(0x31, si))
    ci = seq(oid("1.2.840.113549.1.7.2"), tlv(0xA0, sdata))
    return seq(seq(integer(0)), ci), pin


def reply_for_request(req: bytes) -> bytes:
    top = read_tlv(req, 0)
    fields = []
    pos = top[1]
    while pos < top[2]:
        t, s, e = read_tlv(req, pos)
        fields.append((t, s, e))
        pos = e
    mi = []
    pos = fields[1][1]
    while pos < fields[1][2]:
        t, s, e = read_tlv(req, pos)
        mi.append((t, s, e))
        pos = e
    imprint = req[mi[1][1]:mi[1][2]]
    nonce = int.from_bytes(req[fields[2][1]:fields[2][2]], "big")
    token, _ = build_tsr(imprint, nonce)
    return token
