"""Builds dist/TROPIC_Reproducible_Research.zip from the files tracked by Git at HEAD."""
import hashlib, pathlib, subprocess, zipfile
ROOT = pathlib.Path(__file__).resolve().parent.parent
git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout
assert not git("status", "--porcelain"), "commit first"
out = ROOT / "dist/TROPIC_Reproducible_Research.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    files = git("ls-files", "-z").split("\0")[:-1]
    for f in files:
        z.write(ROOT / f, "TROPIC/" + f)
    z.writestr("TROPIC/GIT_REVISION.txt", git("log", "-1", "--format=%H %cI") + git("log", "--format=%h %cI %s%d"))
print(len(files), "files,", round(out.stat().st_size / 1e6, 1), "MB, sha256", hashlib.sha256(out.read_bytes()).hexdigest())
