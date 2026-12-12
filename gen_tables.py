#!/usr/bin/env python3
"""Writes tables/practice.tex, the survey of what isolation serverless and agent systems say they use,
from the verified rows in study/lit/*_practice.csv (via figures/paper_data.py). Rerun after editing
the CSVs:  python3 gen_tables.py
Production systems are named; research systems, frameworks and benchmarks are cited by number only, to
keep the table to one column."""
import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "figures"))
import paper_data as D                                    # noqa: E402

# rows from the strongest boundary to the weakest; the second label says what separates tenants
ORDER = [("firecracker", "Firecracker microVM", "hardware VM"),
         ("kata-or-lightweight-vm", "Kata, other light VM", "hardware VM"),  # some sources say only "microVM"
         ("hyper-v-or-vm", "Hyper-V, other full VM", "hardware VM"),      # or only "virtual machine"
         ("gvisor", "gVisor", "user-space kernel"),
         ("container", "container", "namespaces, cgroups"),
         ("os-sandbox", "OS sandbox", "kernel policy"),   # Seatbelt, bubblewrap, Landlock: not only a syscall filter
         ("process", "process", "none"),
         (("v8-isolate", "wasm"), "V8 isolate, Wasm", "runtime"),
         (("unikernel", "other"), "unikernel, other", "varies")]
NAMED = {"production", "open-source", "production-sandbox", "agent-product"}
SKIP_KINDS = {"security", "trace"}                         # defenses above the OS; a workload trace
SKIP_KEYS = {"kim2019functionbench", "vswarm2026github", "jonas2019cloud",   # benchmarks and a position paper,
             "meng2026talaria",                                              # GPU serving without a sandbox,
             "aws2026microvms", "microsoft2026sessions",                     # products listed on the agent side,
             "google2026functions", "google2026sandboxes",                   # inherit Cloud Run / not named,
             "vhive2026github", "openai2024swebenchverified",                # counted once, via their papers
             "openhands2026runtime", "sweagent2026docs"}
#   (ustiugov2021benchmarking, jimenez2024swebench, wang2025openhands, yang2024sweagent).
#   SKIP_KEYS drops table rows only; survey.bib keeps every entry.
SKIP_ISO = {"none-or-unspecified"}                         # e.g. LLM-serving papers that run no tools
# Rows whose sandbox is another platform's: AgentX and FAME run their tools as AWS Lambda functions,
# and Lambda runs every function in a Firecracker microVM (Lambda's security overview). They keep their
# kind (research-system), so they count in the agent research column.
VIA = {"tokal2025agentx": ("firecracker", "AgentX (on Lambda)"), "kollorath2026fame": ("firecracker", "FAME (on Lambda)")}
SHORT = {"aws2022security": "Lambda", "aws2026snapstart": "Lambda SnapStart", "aws2025tenant": "Lambda tenant mode",
         "aws2026managed": "Lambda Managed Instances", "brooker2023ondemand": "Lambda container images",
         "google2026execution": "Cloud Run gen1", "google2026security": "Cloud Run gen2",
         "microsoft2024flex": "Azure Functions", "cloudflare2026security": "Cloudflare Workers",
         "fastly2026sandbox": "Fastly Compute", "spin2026http": "Spin", "apache2026openwhisk": "OpenWhisk",
         "knative2026serving": "Knative", "openfaas2026stack": "OpenFaaS", "fission2026executor": "Fission",
         "vhive2026github": "vHive", "alibaba2026dataplane": "Alibaba Function Compute", "flyio2026architecture": "Fly.io",
         "cadden2020seuss": "SEUSS", "alpernas2018secure": "Trapeze", "mei2025aios": "AIOS",
         "miniswe2026docs": "mini-SWE-agent", "huggingface2026smolagents": "smolagents",
         "kondrashov2026rethinking": "Aries", "langchain2026deepagents": "Deep Agents",
         "aws2026agentcore": "AgentCore", "aws2026lambdamicrovms": "Lambda MicroVMs", "e2b2026infra": "E2B",
         "vercel2026sandbox": "Vercel Sandbox", "google2026gkeagentsandbox": "GKE Agent Sandbox",
         "modal2026sandboxes": "Modal", "kubernetes2026agentsandbox": "K8s agent-sandbox",
         "cloudflare2026sandbox": "Cloudflare Sandbox", "docker2026sandboxes": "Docker Sandboxes",
         "northflank2026agentinfra": "Northflank", "microsoft2026dynamicsessions": "Azure dynamic sessions",
         "cognition2026devin": "Devin", "github2026copilotcloudagent": "Copilot agent", "google2026jules": "Jules",
         "manus2026sandbox": "Manus", "openai2026codeinterpreter": "Code Interpreter",
         "openai2026codexcloud": "Codex Cloud", "runloop2026devbox": "Runloop",
         "anthropic2026codeexecution": "Claude code execution", "anthropic2026managedagents": "Claude Managed Agents",
         "daytona2026sandboxes": "Daytona", "google2026geminicli": "Gemini CLI",
         "openai2026codexcloudlegacy": "Codex Cloud (legacy)", "anthropic2026claudecodesandbox": "Claude Code",
         "cursor2026runmodes": "Cursor", "github2026copilotsandboxes": "Copilot CLI",
         "openai2026codexsecurity": "Codex CLI", "langchain2026sandbox": "langchain-sandbox",
         "openai2026hostedsandboxes": "OpenAI hosted sandboxes", "microsoft2026acasandboxes": "ACA Sandboxes"}


def tex(s):
    return (s.replace("&", "\\&").replace("%", "\\%").replace("_", "\\_").replace("#", "\\#"))


def short(r):
    k = r["bibkey"].strip()
    if k in SHORT:
        return SHORT[k]
    import re as _re
    return _re.sub(r"\s*\(.*?\)", "", r["name"]).split(" / ")[0].strip()


# Camera-ready (6 pages including references): no citations inside Table 1; the repository lists every
# row's source. Set True to print the per-row citations again (the submitted version did).
CITE_ROWS = False


def products(rows):
    """Named products and open-source systems, alphabetical, each with its citation if CITE_ROWS."""
    named = sorted({(short(r), r["bibkey"].strip()) for r in rows if r["kind"].strip() in NAMED}, key=lambda x: x[0].lower())
    if not CITE_ROWS:
        return ", ".join(tex(n) for n, k in named) or "--"
    return ", ".join(f"{tex(n)}~\\cite{{{k}}}" for n, k in named) or "--"


def research(rows):
    """Research systems, frameworks and benchmarks: how many, then their citations."""
    keys = sorted({r["bibkey"].strip() for r in rows if r["kind"].strip() not in NAMED})
    if not CITE_ROWS:
        return f"{len(keys)}" if keys else "--"
    return f"{len(keys)}~\\cite{{{','.join(keys)}}}" if keys else "--"


rows = []
for r in D.practice_rows():
    if not (r.get("bibkey") and r.get("isolation")) or r["kind"].strip() in SKIP_KINDS:
        continue
    if r["bibkey"].strip() in SKIP_KEYS:
        continue
    if r["bibkey"].strip() == "agache2020firecracker" and r["kind"].strip() == "production":
        continue                                           # Lambda's historical pre-Firecracker design
    if r["bibkey"].strip() in VIA:
        r = dict(r, isolation=VIA[r["bibkey"].strip()][0], name=VIA[r["bibkey"].strip()][1])
    if r["isolation"].strip() in SKIP_ISO:
        continue
    rows.append(r)
by = collections.defaultdict(list)
for r in rows:
    by[(r["isolation"].strip(), r["side"])].append(r)
# Camera-ready: without per-row citations the research columns hold only a count, so they get narrow columns and
# the product lists get the width back; BOUNDARY_COL = False also drops the "boundary" column.
BOUNDARY_COL = True
if CITE_ROWS:   # the submitted layout; widths sum to 0.916\textwidth so that, with \tabcolsep=4pt, the table fits
    W = [0.118, 0.088, 0.18, 0.115, 0.235, 0.18]          # \textwidth (0.928 overflowed by 5.3pt)
elif BOUNDARY_COL:
    W = [0.148, 0.105, 0.25, 0.055, 0.303, 0.055]          # wide enough that no row label wraps
else:           # one column fewer frees one pair of \tabcolsep (8pt)
    W = [0.12, None, 0.305, 0.055, 0.39, 0.055]
cols = [w for w in W if w is not None]
spec = "".join(f">{{\\raggedright}}p{{{w}\\textwidth}}" for w in cols[:-1]) + \
    f">{{\\raggedright\\arraybackslash}}p{{{cols[-1]}\\textwidth}}"
bnd = BOUNDARY_COL or CITE_ROWS
first = 3 if bnd else 2
out = ["% AUTO-GENERATED by gen_tables.py from study/lit/*_practice.csv -- DO NOT EDIT BY HAND",
       "\\begin{tabular}{@{}" + spec + "@{}}",
       "\\toprule",
       (" & & " if bnd else " & ") + "\\multicolumn{2}{c}{\\textbf{serverless}} & \\multicolumn{2}{c}{\\textbf{agents}} \\\\",
       f"\\cmidrule(lr){{{first}-{first + 1}}}\\cmidrule(l){{{first + 2}-{first + 3}}}",
       "isolation & " + ("boundary & " if bnd else "") + "products & research & products & research \\\\", "\\midrule"]
for key, label, boundary in ORDER:
    keys = key if isinstance(key, tuple) else (key,)       # a row may merge related technologies
    sv = [r for k in keys for r in by.get((k, "serverless"), [])]
    ag = [r for k in keys for r in by.get((k, "agent"), [])]
    if sv or ag:
        name = f"\\textbf{{{label}}}" if sv and ag else label     # bold: used on both sides
        cells = [name] + ([boundary] if bnd else []) + [products(sv), research(sv), products(ag), research(ag)]
        out.append(" & ".join(cells) + " \\\\[1.5pt]")
out += ["\\bottomrule", "\\end{tabular}"]
(ROOT / "tables").mkdir(exist_ok=True)
(ROOT / "tables" / "practice.tex").write_text("\n".join(out) + "\n")
counts = collections.Counter((r["side"], r["isolation"]) for r in rows)
print(len(rows), "rows;", dict(sorted(counts.items())))

# counts quoted in the text, from exactly the rows in the table
RESEARCH = {"research", "framework", "benchmark", "research-system", "characterization"}
side = lambda sd: [r for r in rows if r["side"] == sd]           # noqa: E731
res = lambda sd: [r for r in side(sd) if r["kind"].strip() in RESEARCH]   # noqa: E731
M = {"NumSurvey": len(rows), "NumSurveySv": len(side("serverless")), "NumSurveyAg": len(side("agent")),
     "NumAgResearch": len(res("agent")), "NumAgResearchDocker": sum(r["isolation"] == "container" for r in res("agent")),
     "NumSvResearch": len(res("serverless")),
     "NumSvResearchDocker": sum(r["isolation"] == "container" for r in res("serverless")),
     "NumSvResearchFirecracker": sum(r["isolation"] == "firecracker" for r in res("serverless")),
     "NumAgProd": sum(r["kind"].strip() in NAMED for r in side("agent")),
     "NumAgProdVM": sum(r["kind"].strip() in NAMED and r["isolation"] in
                        ("firecracker", "gvisor", "kata-or-lightweight-vm", "hyper-v-or-vm") for r in side("agent"))}
(ROOT / "tables" / "practice-macros.tex").write_text(
    "% AUTO-GENERATED by gen_tables.py -- DO NOT EDIT BY HAND\n" +
    "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in sorted(M.items())))
print(M)

# ---------------------------------------------------------------- survey.bib
# The survey's verified BibTeX (study/lit/*.bib), merged and de-duplicated: bibtex treats a repeated key
# as an error. Keys already in the authors' own references.bib are left to that file.
import re                                                  # noqa: E402


def entries(path):
    text = path.read_text(errors="replace")
    starts = [m.start() for m in re.finditer(r"(?m)^@\w+\s*\{", text)]
    for a, b in zip(starts, starts[1:] + [len(text)]):
        chunk = text[a:b].strip()
        m = re.match(r"@\w+\s*\{\s*([^,\s]+)\s*,", chunk)
        if m:
            yield m.group(1), chunk


own = {k for k, _ in entries(ROOT / "references.bib")}
seen, out_bib, dup = set(own), ["% AUTO-GENERATED by gen_tables.py from study/lit/*.bib -- DO NOT EDIT BY HAND"], []
for f in ("serverless.bib", "agent.bib", "extra.bib"):
    path = ROOT / "study" / "lit" / f
    if not path.exists():
        continue
    for k, chunk in entries(path):
        if k in seen:
            dup.append(k)
            continue
        seen.add(k)
        out_bib.append(chunk)
(ROOT / "survey.bib").write_text("\n\n".join(out_bib) + "\n")
print(len(out_bib) - 1, "survey bib entries;", len(dup), "duplicates skipped:", sorted(set(dup))[:20])
