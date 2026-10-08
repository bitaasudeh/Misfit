#!/usr/bin/env python3
"""Numbers for the session mechanisms, from the real runs of bench/mechanisms.py (M1) and the two
8-session GPU replays (M4: results/e6b_reset.jsonl without offloading, results/m4_offload.jsonl with
CPU KV offloading). Prints every value with its sample size; nothing is modelled or estimated.
Usage: python3 bench/analyze_mechanisms.py
"""
import json, os, statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")


def pct(xs, p):
    xs = sorted(xs)
    k = (len(xs) - 1) * p / 100.0; f = int(k); c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def load(name):
    p = os.path.join(RES, name)
    return [json.loads(l) for l in open(p) if l.strip()] if os.path.exists(p) else []


def m1():
    allr = load("m1_versioned.jsonl")
    if not allr:
        print("M1: no results yet"); return
    R = [r for r in allr if "error" not in r]
    for r in allr:
        if "error" in r:
            print(f"  M1 error in {r['run'][-12:]} {r['instance_id']}: {r['error'][:200]}")
    steps = [x for r in R for x in r["steps"]]
    und = [r for r in R if "undo_restore" in r and "undo_rerun" in r]
    v = [x["version_s"] for x in steps]; mb = [x["diff_bytes"] / 1e6 for x in steps]
    full = [x["full_version_s"] for x in steps if "full_version_s" in x]
    rs = [r["undo_restore"]["total_s"] for r in und]; rr = [r["undo_rerun"]["total_s"] for r in und]
    print(f"M1 versioned state: {len(R)} sessions ok, {len(allr) - len(R)} failed, {len(steps)} versions")
    print(f"  version after each command (pause + Diff snapshot + disk reflink + resume): "
          f"median {1e3 * st.median(v):.1f} ms, p90 {1e3 * pct(v, 90):.1f} ms; "
          f"memory written median {st.median(mb):.1f} MB, p90 {pct(mb, 90):.1f} MB")
    print(f"  command itself: median {1e3 * st.median([x['cmd_s'] for x in steps]):.1f} ms")
    if full:
        print(f"  full version (once per session): median {st.median(full):.2f} s")
    if und:
        print(f"  undo to the middle version ({len(und)} sessions): restore median {1e3 * st.median(rs):.0f} ms "
              f"(p90 {1e3 * pct(rs, 90):.0f} ms), re-run median {st.median(rr):.1f} s (p90 {pct(rr, 90):.1f} s); "
              f"ratio of medians {st.median(rr) / st.median(rs):.0f}x")
        print(f"  next command reproduced: after restore {sum(bool(r['undo_restore']['next_ok']) for r in und)}"
              f"/{len(und)}, after re-run {sum(bool(r['undo_rerun']['next_ok']) for r in und)}/{len(und)}")


def level(name, n=8):
    lv = [r for r in load(name) if r["n"] == n]
    if not lv:
        return None
    r = lv[-1]
    rows = [x for x in r["rows"] if "error" not in x and x["turn"] > 0]
    lat = [x["latency_s"] for x in rows]
    return {"hit": sum(x["cached_tokens"] for x in rows) / sum(x["prompt_tokens"] for x in rows),
            "lat50": st.median(lat), "lat90": pct(lat, 90), "turns": len(rows),
            "errors": sum("error" in x for x in r["rows"]), "wall": r["wall_s"]}


def m4():
    b, o = level("e6b_reset.jsonl"), level("m4_offload.jsonl")
    for arm, d in (("without offloading (e6b_reset)", b), ("with CPU KV offloading (m4_offload)", o)):
        if d is None:
            print(f"M4 {arm}: no 8-session result yet"); continue
        print(f"M4 8 sessions {arm}: prefill median {d['lat50']:.2f} s, p90 {d['lat90']:.2f} s, "
              f"reported cache hits {100 * d['hit']:.1f}% of prompt tokens, {d['turns']} turns, "
              f"{d['errors']} errors, wall {d['wall']:.0f} s")
    if b and o:
        print(f"  median prefill {b['lat50']:.2f} s -> {o['lat50']:.2f} s ({b['lat50'] / o['lat50']:.1f}x)")


if __name__ == "__main__":
    m1(); m4()
