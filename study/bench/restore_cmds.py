"""The first run cut every recorded command at 2,000 characters (as agent_run.py does). The model's own message
holds the whole command, so put it back; a replay needs the whole command."""
import json, re, glob, sys
ACTION = re.compile(r"```mswea_bash_command\s*\n(.*?)\n```", re.S)
n = 0
for f in sorted(glob.glob(sys.argv[1] + "/*.json")):
    t = json.load(open(f))
    acts = [a[0].strip() for a in (ACTION.findall(m["content"]) for m in t["messages"] if m["role"] == "assistant") if len(a) == 1]
    cmds = t["tool_calls"]
    assert len(acts) == len(cmds), f
    changed = 0
    for a, c in zip(acts, cmds):
        assert a[:2000] == c["command"][:2000], f
        if a != c["command"]:
            c["command"] = a; changed += 1
    for s in t["steps"]:
        if s.get("tool_call"):
            pass
    if changed:
        t["commands_restored_from_messages"] = changed
        json.dump(t, open(f, "w")); n += changed
print("restored", n, "commands in", sys.argv[1])
