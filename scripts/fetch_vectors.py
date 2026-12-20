"""Build tests/vectors/*.json from official known-answer sources.

Usage: python scripts/fetch_vectors.py [--cache DIR]

Downloads (or reads from --cache) the original files, keeps the test groups the suite
uses, and records the SHA-256 of every original in tests/vectors/PROVENANCE.json.
Vectors are copied verbatim; nothing is recomputed here.
"""
import argparse, hashlib, io, json, pathlib, re, urllib.request, zipfile

ACVP = "https://raw.githubusercontent.com/usnistgov/ACVP-Server/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/"
WYCH = "https://raw.githubusercontent.com/C2SP/wycheproof/cb2308fa39a7451e03405ef4796d62dc9924d82d/testvectors_v1/"
SRC = {
    "ML-DSA-keyGen-FIPS204.json": ACVP + "ML-DSA-keyGen-FIPS204/internalProjection.json",
    "ML-DSA-sigGen-FIPS204.json": ACVP + "ML-DSA-sigGen-FIPS204/internalProjection.json",
    "ML-DSA-sigVer-FIPS204.json": ACVP + "ML-DSA-sigVer-FIPS204/internalProjection.json",
    "SLH-DSA-sigVer-FIPS205.json": ACVP + "SLH-DSA-sigVer-FIPS205/internalProjection.json",
    "SLH-DSA-keyGen-FIPS205.json": ACVP + "SLH-DSA-keyGen-FIPS205/internalProjection.json",
    "ed25519_test.json": WYCH + "ed25519_test.json",
    "ecdsa_secp256k1_sha256_bitcoin_test.json": WYCH + "ecdsa_secp256k1_sha256_bitcoin_test.json",
    "ecdsa_secp256r1_sha256_test.json": WYCH + "ecdsa_secp256r1_sha256_test.json",
    "mldsa_44_verify_test.json": WYCH + "mldsa_44_verify_test.json",
    "mldsa_65_verify_test.json": WYCH + "mldsa_65_verify_test.json",
    "mldsa_87_verify_test.json": WYCH + "mldsa_87_verify_test.json",
    "falcon-round3.zip": "https://falcon-sign.info/falcon-round3.zip",
    "rfc8032.txt": "https://www.rfc-editor.org/rfc/rfc8032.txt",
    "rfc6979.txt": "https://www.rfc-editor.org/rfc/rfc6979.txt",
}
OUT = pathlib.Path(__file__).resolve().parent.parent / "tests" / "vectors"


def rfc8032(text):
    text = text.replace("\r", "")
    # Drop page breaks so hex that spans a page is contiguous.
    text = re.sub(r"\n+Josefsson & Liusvaara.*\n\f?\n?RFC 8032.*\n+", "\n", text)
    sec = text[text.index("\n7.1.  Test Vectors for Ed25519"):]
    sec = sec[: sec.index("\n7.2.  Test Vectors for Ed25519ctx")]
    out = []
    for block in re.split(r"-----TEST ", sec)[1:]:
        hexof = lambda a, b: re.sub(r"\s", "", re.search(a + r":?\s*((?:\s*[0-9a-f]+\s*\n)*)\s*" + b, block).group(1))
        n = int(re.search(r"MESSAGE \(length (\d+) byte", block).group(1))
        out.append({
            "name": block.split("\n")[0].strip("- "),
            "sk": hexof("SECRET KEY", "PUBLIC KEY"), "pk": hexof("PUBLIC KEY", "MESSAGE"),
            "msg": hexof(r"MESSAGE \(length \d+ bytes?\)", "SIGNATURE"),
            "sig": re.sub(r"\s", "", re.search(r"SIGNATURE:?\s*((?:\s*[0-9a-f]+\s*\n)+)", block).group(1)),
        })
        v = out[-1]
        assert (len(v["sk"]), len(v["pk"]), len(v["msg"]), len(v["sig"])) == (64, 64, 2 * n, 128), v["name"]
    return out


def rfc6979_p256(text):
    sec = text[text.index("\nA.2.5.  ECDSA, 256 Bits (Prime Field)"):]
    sec = sec[: sec.index("\nA.2.6.  ")]
    g = lambda p: re.search(p, sec).group(1)
    out = {"x": g(r"x = ([0-9A-F]{64})"), "ux": g(r"Ux = ([0-9A-F]{64})"), "uy": g(r"Uy = ([0-9A-F]{64})"), "tests": []}
    for msg in ("sample", "test"):
        m = re.search(r'With SHA-256, message = "%s":\s+k = [0-9A-F]+\s+r = ([0-9A-F]+)\s+s = ([0-9A-F]+)' % msg, sec)
        out["tests"].append({"msg": msg, "r": m.group(1), "s": m.group(2)})
    return out


def falcon(rsp, keep=40):
    out, cur = [], {}
    for line in rsp.splitlines():
        if " = " in line:
            k, v = line.split(" = ", 1)
            cur[k] = v.strip()
            if k == "sm":
                sm, mlen = bytes.fromhex(cur["sm"]), int(cur["mlen"])
                slen = int.from_bytes(sm[:2], "big")
                nonce, msg, esig = sm[2:42], sm[42:42 + mlen], sm[42 + mlen:]
                assert msg == bytes.fromhex(cur["msg"]) and len(esig) == slen
                out.append({"count": int(cur["count"]), "pk": cur["pk"], "msg": cur["msg"],
                            "nonce": nonce.hex(), "esig": esig.hex()})
                cur = {}
                if len(out) == keep:
                    break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=pathlib.Path)
    cache = ap.parse_args().cache
    OUT.mkdir(parents=True, exist_ok=True)
    raw, prov = {}, {}
    for name, url in SRC.items():
        if cache and (cache / name).exists():
            data = (cache / name).read_bytes()
        else:
            data = urllib.request.urlopen(url, timeout=120).read()
            if cache:
                (cache / name).write_bytes(data)
        raw[name] = data
        prov[name] = {"url": url, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    js = lambda n: json.loads(raw[n])
    put = lambda n, o: (OUT / n).write_text(json.dumps(o, separators=(",", ":")) + "\n", newline="\n")
    pure = lambda g: g.get("signatureInterface") == "external" and g.get("preHash") == "pure"

    put("mldsa_keygen.json", [{"set": g["parameterSet"], **{k: t[k] for k in ("tcId", "seed", "pk", "sk")}}
                              for g in js("ML-DSA-keyGen-FIPS204.json")["testGroups"] for t in g["tests"][:10]])
    put("mldsa_siggen.json", [{"set": g["parameterSet"], "rnd": t.get("rnd", "00" * 32),
                               **{k: t[k] for k in ("tcId", "pk", "sk", "message", "context", "signature")}}
                              for g in js("ML-DSA-sigGen-FIPS204.json")["testGroups"] if pure(g) for t in g["tests"][:8]])
    keep = ("tcId", "testPassed", "pk", "message", "context", "signature", "reason")
    put("mldsa_sigver.json", [{"set": g["parameterSet"], **{k: t[k] for k in keep}}
                              for g in js("ML-DSA-sigVer-FIPS204.json")["testGroups"] if pure(g) for t in g["tests"]])
    sets = ("SLH-DSA-SHA2-128s", "SLH-DSA-SHA2-128f")
    put("slhdsa_sigver.json", [{"set": g["parameterSet"], **{k: t[k] for k in keep}}
                               for g in js("SLH-DSA-sigVer-FIPS205.json")["testGroups"]
                               if pure(g) and g["parameterSet"] in sets for t in g["tests"]])
    put("slhdsa_keygen.json", [{"set": g["parameterSet"], **{k: t[k] for k in ("tcId", "skSeed", "skPrf", "pkSeed", "sk", "pk")}}
                               for g in js("SLH-DSA-keyGen-FIPS205.json")["testGroups"]
                               if g["parameterSet"] in sets for t in g["tests"]])

    def wych(src, dst, key):
        put(dst, [{"pk": key(g), **{k: t.get(k, "") for k in ("tcId", "comment", "msg", "ctx", "sig", "result")}, "flags": t["flags"]}
                  for g in js(src)["testGroups"] for t in g["tests"]])
    wych("ed25519_test.json", "wycheproof_ed25519.json", lambda g: g["publicKey"]["pk"])
    wych("ecdsa_secp256k1_sha256_bitcoin_test.json", "wycheproof_secp256k1.json", lambda g: g["publicKey"]["uncompressed"])
    wych("ecdsa_secp256r1_sha256_test.json", "wycheproof_p256.json", lambda g: g["publicKey"]["uncompressed"])
    for n in (44, 65, 87):
        wych(f"mldsa_{n}_verify_test.json", f"wycheproof_mldsa{n}.json", lambda g: g["publicKey"])

    put("rfc8032.json", rfc8032(raw["rfc8032.txt"].decode()))
    put("rfc6979_p256.json", rfc6979_p256(raw["rfc6979.txt"].decode()))
    with zipfile.ZipFile(io.BytesIO(raw["falcon-round3.zip"])) as z:
        for n in (512, 1024):
            put(f"falcon{n}_kat.json", falcon(z.read(f"falcon-round3/KAT/falcon{n}-KAT.rsp").decode()))
    (OUT / "PROVENANCE.json").write_text(json.dumps(prov, indent=2) + "\n", newline="\n")
    for p in sorted(OUT.glob("*.json")):
        d = json.loads(p.read_text())
        print(f"{p.name:32} {p.stat().st_size:>9} bytes {len(d):>5} entries")


if __name__ == "__main__":
    main()
