"""One entry point for TROPIC.

  python reproduce.py check     validate the delivered results from raw data (about five minutes)
  python reproduce.py report    rebuild tables, figures and PDFs from stored results
  python reproduce.py all       repeat the study on this machine in a NEW data folder (about 3.5 hours)

`all` never overwrites data: it moves data/tropic and results/tropic aside first. Keep the machine idle and on
mains power. Requirements are in REPRODUCE.md. Nothing is uploaded."""
import os, pathlib, shutil, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parent
os.chdir(ROOT)
VENV = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")


def sh(*a, **k):
    print("==>", *a, flush=True)
    if subprocess.run([str(x) for x in a], **k).returncode:
        sys.exit(f"failed: {' '.join(map(str, a))}")


def env():
    if not VENV.exists():
        sh(sys.executable, "-m", "venv", ".venv")
        sh(VENV, "-m", "pip", "install", "-r", "environment/python-requirements.txt")


def py(*a):
    sh(VENV, "-m", *a)


def report():
    py("tropic.tables"); py("tropic.summaries"); py("tropic.figures")
    bash = shutil.which("bash")
    sh(bash, "scripts/build_pdfs.sh") if bash else print("bash not found: PDFs not rebuilt")


def everything():
    e = dict(os.environ, CARGO_TARGET_DIR=str(ROOT / "target-tropic"))
    sh("cargo", "build", "--release", "--locked", "--bin", "tropic", "--example", "clock", env=e)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for d in ("data/tropic", "results/tropic"):
        if pathlib.Path(d).exists():
            pathlib.Path(d).rename(f"{d}_before_{stamp}")
    shutil.copytree(f"data/tropic_before_{stamp}/drift", "data/tropic/drift", ignore=shutil.ignore_patterns("repeat_*"))
    time.sleep(90)
    py("tropic.campaign", "calibration", "5")
    py("tropic.design", "heldout")
    py("tropic.campaign", "heldout", "6"); py("tropic.evaluate")
    sh(shutil.which("bash"), "scripts/drift.sh")
    py("tropic.campaign", "factorial", "8"); py("tropic.factorial")
    py("tropic.plans", "training"); py("tropic.campaign", "training", "3"); py("tropic.crossval"); py("tropic.evaluate_v2", "freeze")
    py("tropic.plans", "evaluation"); py("tropic.campaign", "evaluation", "6")
    py("tropic.evaluate_v2", "score", "evaluation"); py("tropic.explore_v2"); py("tropic.link_overhead")
    report()


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) == 2 else ""
    if what not in ("check", "report", "all"):
        sys.exit(__doc__)
    env()
    {"check": lambda: py("tropic.verify"), "report": report, "all": everything}[what]()
