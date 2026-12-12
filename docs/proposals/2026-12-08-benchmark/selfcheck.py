"""Can a local model catch unsupported sentences in a local draft? Sentence-level claim check on saved drafts.
Labels (ground truth) were assigned by reading each sentence against the same sources; see LABELS."""
import json
import re
import sys
import urllib.request

sys.path.insert(0, sys.argv[1])
from bench import COURSE, SRC

with open(sys.argv[2]) as f:
    R = json.load(f)
MODEL = sys.argv[3]
# (draft id, sentence substring, supported?) — judged against the draft's own SOURCES + COURSE FACTS
LABELS = [
    ("xstore", "practice their skills without impacting real-time data", True),
    ("xstore", "managers can oversee operations from a central location or remotely", False),
    ("xstore", "tools for managing inventory, tracking sales data, and generating reports", False),
    ("xstore", "supports shift management and employee scheduling", False),
    ("xstore", "return workflows are streamlined", True),
    ("xstore", "practical insights and hands-on experience through real-world scenarios", False),
    ("tosca", "commercial, model-based test automation tool", True),
    ("tosca", "automatically identifies test cases based on application behavior", False),
    ("tosca", "open-source project designed for automating web browsers", True),
    ("tosca", "offers comprehensive training in both Tricentis Tosca and Selenium", False),
    ("pbi", "external users do not require Pro licenses", True),
    ("pbi", "It supports collaboration and real-time updates", False),
]
SCHEMA = {"type": "object", "properties": {"verdict": {"type": "string", "enum": ["supported", "unsupported"]}},
          "required": ["verdict"]}
SOURCES = {"xstore": (["XSTORE"], 154), "tosca": (["TOSCA", "SELENIUM"], 152), "pbi": (["PBI"], 170)}


def sentence(did, frag):
    text = next(d["text"] for d in R["qwen2.5:latest"]["drafts"] if d["id"] == did)
    for s in re.split(r"(?<=[.!?])\s+|\n", text):
        if frag in s:
            return s.strip()
    raise SystemExit(f"not found: {frag}")


ok = fa = fr = 0
for did, frag, truth in LABELS:
    keys, course = SOURCES[did]
    src = "\n".join(f"[S{i + 1}] {SRC[k]}" for i, k in enumerate(keys)) + f"\n[C] {COURSE[course]}"
    p = (f"SOURCES:\n{src}\n\nSENTENCE: {sentence(did, frag)}\n\nIs every factual detail in the sentence directly "
         f"stated in the sources? General wording is fine, but any product feature, capability or claim about "
         f"CyberAscent that the sources do not state makes it 'unsupported'. JSON only.")
    body = {"model": MODEL, "stream": False, "format": SCHEMA, "options": {"num_ctx": 8192, "temperature": 0},
            "messages": [{"role": "system", "content": "You are a strict fact-checker. Output JSON only."},
                         {"role": "user", "content": p}]}
    if MODEL.startswith(("qwen3", "gemma4")):  # thinking models: answer directly, as in production
        body["think"] = False
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    v = json.loads(json.load(urllib.request.urlopen(req, timeout=300))["message"]["content"])["verdict"]
    good = v == ("supported" if truth else "unsupported")
    ok += good
    fa += (not truth and v == "supported")
    fr += (truth and v != "supported")
    print(f"{'OK ' if good else 'XX '} truth={'S' if truth else 'U'} got={v[:5]} | {frag[:60]}")
print(f"{MODEL}: {ok}/{len(LABELS)} correct; unsupported passed as supported: {fa}; supported flagged: {fr}")
