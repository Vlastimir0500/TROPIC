"""Fills the Markdown reports with the generated values, so that no result is typed by hand.
   python -m tropic.summaries"""
import re
from tropic.design import ROOT

OUT = ROOT / "reports"


def values():
    t = (OUT / "generated/tropic_values.tex").read_text(encoding="utf8")
    return {k: plain(v) for k, v in re.findall(r"\\setval\{([^}]*)\}\{(.*)\}$", t, re.M)}


def plain(s):
    for a, b in (("$-$", "-"), ("\\,\\%", " %"), ("\\%", "%"), ("\\,", " "), ("--", "-"), ("``", '"'), ("''", '"'), ("~", " ")):
        s = s.replace(a, b)
    return s


T = {}
T["EXECUTIVE_SUMMARY.md"] = """# TROPIC: executive summary

Rattan Deep, University of Arizona, December 2026. Preliminary, not peer reviewed, not endorsed by any group.

**Question.** When does a faster post-quantum signature verifier make a blockchain node faster, and how few fresh measurements are needed to predict it when the state of the machine changes?

**Answer.** Faster verification helps only while verification is the slowest stage, and then by at most the ratio to the next stage. On the one laptop tested this can be predicted from isolated measurements. When the operating system throttles the process, the old calibration fails and four short probes repair it.

| Result | Value |
|---|---|
| Median throughput error on {v1.validation} held-out configurations | {v1.mdape} % (95 % interval {v1.mdape_ci}) |
| Limiting stage identified, clear cases | {v1.h2} |
| Pairs in which a faster library gained nothing once another stage limited | {v1.h3} |
| Error with four probes on new workloads | {v2.p4} % |
| Error with all {v2.probes} probes / with the old calibration | {v2.full} % / {v2.v1} % |
| Measuring time, four probes / all | {v2.cost4} s / {v2.costfull} s |
| Earlier 3.16-fold speed-up, controlled test | {f.total22} ({f.total22_ci}) |
| The same change inside a pipeline: no link limit, 1 Gbit/s, 100 Mbit/s | {w.0}, {w.1e9}, {w.1e8} |

**What did not work, or was not better**

* Choosing probes by the limiting stage, our own idea, did not beat a standard D-optimal design (median {v2.dopt} %) and tied with mRMR.
* The claim that a pairwise graph objective is inferior was not supported on running pipelines.
* The textbook bottleneck formula has a median error of {v1.ideal} %, close to the proposed model. The proposed model is better mainly in the worst cases ({v1.max} % against {v1.idealmax} %).
* Most of the gain over the old calibration comes from throttled states ({x.ecov1} % down to {x.ecop4} %). In ordinary warm states it is small ({x.seenv1} % down to {x.seenp4} %) and its interval includes zero.
* Where verification limits, the median error is {v1.procpu} %, and predictions are usually too high.
* The emulated link loses about {l.us} us per transaction. This was found after the evaluation; the scores were left as they were.

**Scope.** One laptop, one operating system, an application-level testbed with emulated link and storage limits. Not a deployed blockchain.
"""
T["LIMITATIONS.md"] = """# Limitations

1. **One machine.** Every measurement comes from one Intel Core Ultra 9 185H laptop. WSL runs on the same processor and is not a replication. Nothing shows that the numbers, or the chosen probes, carry over.
2. **Not a blockchain.** The testbed has no consensus, peers, mempool, state execution or real network. Link and storage limits are emulated, except for buffered and durable file writes.
3. **The emulated link is inexact.** It loses about {l.us} us per transaction. In link-limited runs it delivered {l.median} % of the configured rate in the median and {l.min} % at worst. The frozen scores include this as error. An exploratory correction is in `results/tropic/link_overhead.json`.
4. **Too optimistic where verification limits.** The median error there is {v1.procpu} %; {v1.cpuover} configurations were overpredicted. Calibration never loaded both core classes together.
5. **Durable writes** are poorly predicted: errors up to {v1.durmax} %.
6. **The state model was corrected once** after it failed on training data. The correction was committed before any evaluation epoch existed.
7. **The benefit of fresh probes is concentrated** in throttled states. Outside them the mean gain is {x.seendiff} points ({x.seendiff_ci}).
8. **Small samples.** Six processes per campaign. Epochs within a process are not independent. There is no correction for multiple tests.
9. **Preregistration is a local Git record**, not an entry in a public registry. A reader has to trust the commit times.
10. **Libraries.** Speeds belong to particular builds on Windows; two lack optimised code there. Schemes have different security categories. This is not a ranking of schemes.
11. **Mathematics.** The results are standard or elementary and have not been checked by a specialist.
12. **Literature search** used the web and arXiv, not a systematic database search. Some sources were available only as abstracts.
13. **No quantum computing.** QAOA was not run, so nothing is claimed about how it would perform. The argument against it here is that exact or near-exact classical solutions are cheap at this size.
"""
T["CORRECTIONS.md"] = """# Corrections to earlier claims

| Earlier claim | Corrected statement | Evidence |
|---|---|---|
| Falcon-512 verifies in about 8.9 us | 29.8 us with PQClean (AVX2), 7.6 us with fn-dsa on a P-core of this laptop | `results/claims.json` |
| Ed25519 verifies in about 44 us | 26.1 us with ed25519-dalek, 55.8 us with AWS-LC on Windows | same |
| Falcon-512 verifies 4.9 times faster than Ed25519 | Not a property of the algorithms. Between 0.8 and 7.3 depending on the two libraries | same |
| Falcon-512 needs 16.3 times the bytes of Ed25519 | Confirmed: 16.2 | same |
| The revised benchmark made verification 3.16 times faster | Verification itself did not change. Persistent workers ({f.structure}) and pinned threads ({f.placement}) raised throughput. Controlled factor {f.total22} ({f.total22_ci}) | `results/tropic/factorial.json` |
| Verification drifts from 39 to 79 us | True of one run. In repetitions the peak was {drift.pmin} to {drift.pmax} times the starting value, and the increase was not steady | `data/tropic/drift` |
| The pairwise graph objective is much worse (stated while the work was in progress) | By the model's own criterion, yes ({v2.qj} times). On running pipelines the difference was {v2.h8} points ({v2.h8_ci}) | `results/tropic/v2_evaluation_verdicts.json` |
| The emulated link delivers the configured rate | It delivers {l.median} % in the median | `results/tropic/link_overhead.json` |
"""
T["MEETING_BRIEF.md"] = """# Meeting brief

For the weekly meeting on 23 December 2026. Read [`TROPIC_Research_Paper.pdf`](TROPIC_Research_Paper.pdf) pages 1 and 2, then Tables 2, 6 and 7.

**In one sentence.** A one-line bottleneck formula, fed with isolated measurements, predicted when faster signature verification helps ({v1.mdape} % median error), and four short probes kept it usable when the machine changed state.

**Show**

1. Figure 3: a faster library gains nothing until verification is the limit, and then no more than predicted (worst excess {v1.boundmax} %).
2. Table 7: our selection rule against eight others. It does not beat D-optimal design.
3. Figure 11: where fresh probes matter, and where they do not.

**Say before being asked**

* One laptop. A testbed, not a blockchain.
* The mathematics is elementary. The resemblance to tropical geometry is one of form; no theorem of Professor Yu's is used.
* The 3.16-fold speed-up was thread management, not cryptography.
* An AI assistant was used extensively. The paper says so.

**Ask**

1. Is Theorem 1 already known in this form?
2. Is there a natural way to treat regime changes along a path of machine states that says more than the polyhedral statement in Proposition 3?
3. Which second machine would be the most informative test?

**Likely hard questions** are answered in [`TROPIC_Research_Defense.pdf`](TROPIC_Research_Defense.pdf).
"""


def table(name):
    rows = re.findall(r"^(.*?) \\\\$", (OUT / f"generated/{name}.tex").read_text(encoding="utf8"), re.M)
    rows = [[plain(c.replace("$^\\dagger$", "†").replace("---", "–")).strip() for c in r.split(" & ")] for r in rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in [rows[0], ["---"] + ["---:"] * (len(rows[0]) - 1), *rows[1:]])


def readme(V):
    t = (ROOT / "tropic/README.template.md").read_text(encoding="utf8")
    t = re.sub(r"\{table:(\w+)\}", lambda m: table(m[1]), t)
    return re.sub(r"\{([a-z0-9]+\.[A-Za-z0-9_]+)\}", lambda m: V[m[1]], t)


def main():
    V = values()
    (ROOT / "README.md").write_text(readme(V), encoding="utf8", newline="\n")
    weekly = plain(re.sub(r"\\val\{([^}]*)\}", lambda m: V[m[1]], (OUT / "paper/weekly.tex").read_text(encoding="utf8"))).strip()
    n = len(weekly.split())
    assert 120 <= n <= 170 and "\\" not in weekly, (n, weekly)
    (OUT / "WEEKLY_PROGRESS_REPORT.md").write_text("# Weekly progress report\n\n" + weekly + "\n", encoding="utf8", newline="\n")
    for f, t in T.items():
        (OUT / f).write_text(re.sub(r"\{([a-z0-9]+\.[A-Za-z0-9_]+)\}", lambda m: V[m[1]], t), encoding="utf8", newline="\n")
    print("wrote", ", ".join(["README.md", "WEEKLY_PROGRESS_REPORT.md", *T]), f"(weekly: {n} words)")


if __name__ == "__main__":
    main()
