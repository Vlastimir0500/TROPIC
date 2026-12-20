"""Replaces the author's local project path in data/raw by a path relative to the project.

The path occurs only in the recorded command line (header field "args", value of --out). The script refuses to write
a file in which anything else would change, and records the SHA-256 of every file before and after in
data/raw/REDACTION.json. The unredacted files remain in the Git history (tag baseline-data)."""
import hashlib, json, pathlib, re

RAW = pathlib.Path(__file__).resolve().parent.parent / "data/raw"
PATH = re.compile(rb'"[A-Z]:(?:\\\\[^"\\]+)+?\\\\(data\\\\raw\\\\[^"]*)"')
sha = lambda b: hashlib.sha256(b).hexdigest()


def strip(record):
    return {k: v for k, v in record.items() if k != "args"}


if __name__ == "__main__":
    out = {}
    for f in sorted(RAW.rglob("*.jsonl")):
        old = f.read_bytes()
        new = PATH.sub(lambda m: b'"' + m[1] + b'"', old)
        if new == old:
            continue
        a, b = ([json.loads(x) for x in t.splitlines()] for t in (old, new))
        assert len(a) == len(b) and all(strip(x) == strip(y) for x, y in zip(a, b)), f
        assert [x["args"][:-1] for x in a if "args" in x] == [x["args"][:-1] for x in b if "args" in x], f
        f.write_bytes(new)
        out[f.relative_to(RAW).as_posix()] = {"sha256_before": sha(old), "sha256_after": sha(new)}
    if out:
        (RAW / "REDACTION.json").write_text(json.dumps({"changed": "header field args, value of --out: absolute path made relative", "files": out}, indent=1) + "\n", newline="\n")
    print(len(out), "files redacted")
