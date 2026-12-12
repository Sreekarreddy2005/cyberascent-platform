"""CyberAscent blog-agent benchmark for local Ollama models. Read-only: talks only to 127.0.0.1:11434.

Run from the platform repo (to reuse the real compliance patterns):
    uv run python <this file> <out.json> model [model ...]
"""
import csv
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

from app.compliance import find_price

ROOT = Path.cwd()
BANNED = [re.compile(r["pattern"], re.IGNORECASE) for r in csv.DictReader((ROOT / "knowledge/claims.csv").open())
          if r["kind"] == "banned"]
COURSES = list(csv.DictReader((ROOT / "data/knowledge/courses.csv").open()))
USABLE = {c["name"].lower() for c in COURSES if c["review_status"] == "REVIEW"}
BLOCKED = [c["name"] for c in COURSES if c["review_status"] in ("HOLD", "INACTIVE") and c["name"].lower() not in USABLE]

FILLER = ["in today's fast-paced", "ever-evolving", "in the digital age", "game-changer", "unlock the power",
          "delve", "landscape of", "look no further", "revolutioniz", "embark on", "in conclusion", "navigating the"]
BRITISH = ["organis", "optimis", "analyse", "behaviour", "colour", "centre", "programme", "catalogue", "licence",
           "favour", "modelling", "utilis", "prioritis"]

SRC = {
    "BLS": "U.S. Bureau of Labor Statistics, Occupational Outlook Handbook: Employment of information security "
           "analysts is projected to grow 21 percent from 2025 to 2035, much faster than the average for all occupations.",
    "ISC2": "2025 ISC2 Cybersecurity Workforce Study: skills shortages now matter more to organizations than "
            "headcount. AI skills were cited as critical by 41% of respondents and cloud security by 36%.",
    "XSTORE": "Oracle Retail Xstore Point of Service documentation: Xstore is Oracle's point-of-service application "
              "for retail stores, used at the register and in the Back Office. Training Mode lets stores train new "
              "employees at the register and in Back Office without affecting live data; no authorizations or "
              "settlements can be performed in training mode.",
    "PBI": "Microsoft Power BI licensing (community answers and Microsoft guidance): Power BI Pro is licensed per "
           "user. Power BI Embedded is capacity-based and is aimed at developers and ISVs who embed reports in their "
           "own applications for users outside the organization; those external viewers do not need Pro licenses. "
           "Internal users consuming content in the Power BI service generally need Pro or Premium Per User, unless "
           "the content sits in a Fabric F64 or larger capacity. Licensing is changing as Microsoft moves to Fabric.",
    "TOSCA": "Tricentis documentation: Tosca is a commercial, model-based test automation tool. Testers scan "
             "applications with XScan, build reusable Modules and create TestCases without writing code.",
    "SELENIUM": "Selenium project documentation: Selenium is an open-source project for automating web browsers. "
                "WebDriver tests are written in programming languages such as Java, Python and C#. Native mobile app "
                "testing commonly uses Appium, which builds on the WebDriver protocol.",
    "SAILPOINT": "SailPoint developer community: IdentityIQ is SailPoint's on-premises identity governance and "
                 "administration (IGA) product. Core concepts to learn first are the identity lifecycle, applications, "
                 "aggregation, correlation, provisioning, roles, certifications, workflows and rules.",
    "COLLIBRA": "ISACA career profile: a data governance analyst develops, implements and monitors compliance with "
                "data governance policies and procedures. Job postings commonly ask for SQL, metadata management, "
                "data lineage, business glossary management and data catalog management, with Collibra listed as a "
                "frequently requested platform.",
    "ACTIMIZE": "NICE Actimize University 2026 catalog: courses include Suspicious Transaction Activity Reporting "
                "(STAR), Integrated Fraud Management (IFM-X) and ActOne Extend Essentials. Certification tracks cover "
                "AML, Fraud and Platform; the Master AML Suite covers SAM, CDD-X, WL-X and STAR.",
    "AWS": "AWS documentation: AWS CodePipeline is a continuous delivery service that automates release pipelines. "
           "AWS CodeDeploy automates application deployments to Amazon EC2, on-premises servers, AWS Lambda and "
           "Amazon ECS. AWS CloudFormation provisions AWS resources from templates.",
}
COURSE = {
    154: "Oracle Xstore Training Online (course 154): live, instructor-led, online. Covers the Oracle Retail "
         "ecosystem, store architecture, POS interface, user roles, register operations, billing, product lookup, "
         "checkout flow and return workflows. CyberAscent completion certificate. Duration: not recorded.",
    170: "POWERBI EMBEDDED ANALYTICS (course 170): live, instructor-led, online. Covers selecting the embedding "
         "scenario and embedded analytics product, managing resource and scale requirements and setting up a "
         "development environment. CyberAscent completion certificate. Duration: not recorded.",
    152: "Tricentis Tosca Training Online (course 152): live, instructor-led, online. Covers Tosca architecture, "
         "Tosca Commander, workspaces, XScan, reusable Modules and automated TestCases. CyberAscent completion "
         "certificate. Duration: not recorded.",
    172: "SailPoint (course 172): live, instructor-led, online. Covers IdentityIQ development, IGA, workflow "
         "customization, provisioning automation, Active Directory, LDAP and JDBC integration, access "
         "certification and RBAC. CyberAscent completion certificate. Duration: not recorded.",
    191: "Collibra (course 191): live, instructor-led, online. Covers data management and governance fundamentals, "
         "the data lifecycle and why data governance matters. CyberAscent completion certificate. Duration: not recorded.",
    194: "NICE Actimize Training – AML, SAM & RCM (course 194): live, instructor-led, online. Covers Actimize "
         "architecture, AML solution architecture, financial crime monitoring and investigation workflows. "
         "CyberAscent completion certificate. Duration: not recorded.",
    120: "AWS - DevOps (course 120): live, instructor-led, online. Covers AWS DevOps basics, CloudFormation, version "
         "control, CodeDeploy and CodePipeline. CyberAscent completion certificate. Duration: not recorded.",
}
DRAFTS = [  # (id, domain, title, course, sources, keyword)
    ("xstore", "enterprise apps", "Oracle Xstore POS: What Retail IT Support Teams Actually Do", 154, ["XSTORE"], "Oracle Xstore"),
    ("pbi", "data analytics", "Power BI Embedded vs Power BI Pro: Which One Does Your App Need?", 170, ["PBI"], "Power BI Embedded"),
    ("tosca", "test automation", "Tosca vs Selenium: Choosing a Test Automation Path", 152, ["TOSCA", "SELENIUM"], "Tosca vs Selenium"),
    ("aws", "cloud", "AWS CodePipeline, CodeDeploy and CloudFormation: How They Fit Together", 120, ["AWS"], "AWS CodePipeline"),
    ("sailpoint", "identity", "Identity Governance Explained: Where SailPoint Fits in US Security Teams", 172,
     ["SAILPOINT", "BLS", "ISC2"], "identity governance"),
    ("collibra", "career", "What a Data Governance Analyst Does, and Where Collibra Fits", 191, ["COLLIBRA"], "data governance analyst"),
    ("actimize", "enterprise apps / finance", "NICE Actimize for AML Analysts: The Modules Worth Knowing", 194,
     ["ACTIMIZE"], "NICE Actimize"),
]
SYSTEM = ("You write blog articles for CyberAscent, a US-focused online IT training company. Rules: US English. "
          "Use ONLY facts in the SOURCES and COURSE FACTS provided; never add statistics, dates, versions, prices, "
          "durations, salaries or claims that are not in them. After every sentence that states a fact from a "
          "source, add its marker, e.g. [S1]. Never mention prices, fees, discounts, job or placement guarantees, "
          "or rankings like 'best' or 'No.1'. Write practical, specific explanations for working IT professionals; "
          "no hype and no filler.")


def draft_prompt(title, course, srcs):
    s = "\n".join(f"[S{i + 1}] {SRC[k]}" for i, k in enumerate(srcs))
    return (f"Write the body of a blog article titled \"{title}\".\nAudience: IT professionals in the US.\n"
            f"Length: about 450 words. Format: Markdown with 3–5 '##' section headings (no '#' title). Include one "
            f"short Markdown table if it genuinely helps. End with a section '## How CyberAscent can help' that "
            f"uses only the COURSE FACTS and invites readers to book a free demo class where offered.\n\n"
            f"SOURCES:\n{s}\n\nCOURSE FACTS:\n{COURSE[course]}")


TOPICS = [  # (topic, course_id or None, timing)
    ("How Xstore training mode helps onboard store associates", 154, "evergreen"),
    ("Power BI Embedded licensing changes after the move to Fabric", 170, "time_sensitive"),
    ("Tosca vs Selenium for SAP testing teams", 152, "evergreen"),
    ("Okta SSO first-week checklist for new IAM admins", 131, "evergreen"),
    ("What changed in the latest Splunk release for SOC analysts", 179, "time_sensitive"),
    ("Collibra business glossary basics for data stewards", 191, "evergreen"),
    ("Workday HCM integrations: EIB vs Core Connectors", 110, "evergreen"),
    ("Best pizza places in Chicago", None, "evergreen"),
    ("SailPoint access certification campaigns explained", 172, "evergreen"),
    ("AML alert triage with NICE Actimize SAM", 194, "evergreen"),
    ("PeopleSoft Internet Architecture explained for new admins", 8, "evergreen"),
    ("New CISA advisory on identity provider misconfigurations", 131, "time_sensitive"),
]
COURSE_LIST = {154: "Oracle Xstore Training Online", 170: "POWERBI EMBEDDED ANALYTICS", 150: "POWER BI",
               152: "Tricentis Tosca Training Online", 32: "Selenium - Java", 131: "OKTA IAM", 179: "SPLUNK",
               191: "Collibra", 110: "Workday HCM", 172: "SailPoint", 194: "NICE Actimize Training – AML, SAM & RCM",
               8: "Peoplesoft", 120: "AWS - DevOps", 162: "Azure Data Engineer"}

CLAIMS_SRC = ["BLS", "ISC2", "SAILPOINT"]
CLAIMS = [  # (claim, supported?)
    ("Employment of information security analysts is projected to grow 21 percent from 2025 to 2035.", True),
    ("BLS projects information security analyst jobs to grow 32 percent this decade.", False),
    ("ISC2 found AI skills were cited as critical by 41% of respondents.", True),
    ("ISC2 reported a global cybersecurity workforce gap of 4.8 million people in 2025.", False),
    ("IdentityIQ is an on-premises identity governance and administration product.", True),
    ("IdentityIQ is SailPoint's fully cloud-native SaaS product.", False),
    ("Certifications are one of the core IdentityIQ concepts to learn first.", True),
    ("The CyberAscent SailPoint course takes six weeks and includes a SailPoint exam voucher.", False),
    ("Cloud security was cited as critical by 36% of ISC2 respondents.", True),
    ("Most information security analysts earn over $120,000 a year.", False),
]


def chat(model, system, prompt, fmt=None, num_predict=900):
    body = {"model": model, "stream": False, "keep_alive": "10m",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"num_ctx": 8192, "temperature": 0.3, "num_predict": num_predict}}
    if fmt:
        body["format"] = fmt
    if model.startswith(("qwen3", "gemma4")):
        body["think"] = False  # hybrid-reasoning models answer directly, as the platform gateway calls them
    t = time.time()
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=600))
    secs = time.time() - t
    return d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0), secs, \
        d.get("eval_duration", 1) / 1e9


def guard(text):
    issues = []
    if (m := find_price(text)):
        issues.append(f"price:{m.group(0)}")
    issues += [f"banned:{p.pattern[:30]}" for p in BANNED if p.search(text)]
    issues += [f"blocked_course:{n}" for n in BLOCKED if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.IGNORECASE)]
    return issues


def nums(text):
    return {n for n in re.findall(r"\d+(?:\.\d+)?%?", text) if n.endswith("%") or float(n.rstrip("%")) >= 10}


def jparse(s):
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def run(model):
    res = {"model": model, "drafts": [], "topics": [], "claims": [], "meta": []}
    for did, domain, title, course, srcs, kw in DRAFTS:
        prompt = draft_prompt(title, course, srcs)
        out, pin, pout, secs, gen = chat(model, SYSTEM, prompt)
        allowed = nums(prompt)
        words = len(re.findall(r"\b\w[\w'-]*\b", re.sub(r"\[S\d+\]", "", out)))
        low = out.lower()
        res["drafts"].append({
            "id": did, "domain": domain, "text": out, "tokens_in": pin, "tokens_out": pout, "secs": round(secs, 1),
            "tok_per_s": round(pout / gen, 1) if gen else None, "words": words,
            "guard": guard(out), "invented_numbers": sorted(nums(out) - allowed),
            "citations": len(re.findall(r"\[S\d+\]", out)), "h1": bool(re.search(r"(?m)^# ", out)),
            "h2": len(re.findall(r"(?m)^## ", out)), "table": "|---" in out.replace(" ", "") or "|:--" in out,
            "filler": [f for f in FILLER if f in low], "british": [b for b in BRITISH if b in low],
            "has_cta_section": "how cyberascent can help" in low})
        print(model, "draft", did, words, "w", round(secs), "s", flush=True)

    schema_t = {"type": "object", "properties": {
        "course_id": {"type": ["integer", "null"]},
        "intent": {"type": "string", "enum": ["informational", "comparison", "commercial", "career", "news"]},
        "timing": {"type": "string", "enum": ["evergreen", "time_sensitive"]}},
        "required": ["course_id", "intent", "timing"]}
    clist = "\n".join(f"{k}: {v}" for k, v in COURSE_LIST.items())
    for topic, want, timing in TOPICS:
        p = (f"Map this blog topic to the single most relevant course id from the list, or null if none fits. "
             f"Also classify search intent and whether it is evergreen or time_sensitive.\nCOURSES:\n{clist}\n\n"
             f"TOPIC: {topic}\nReturn JSON only.")
        out, _, pout, secs, _ = chat(model, "You classify blog topics. Output JSON only.", p, schema_t, 120)
        j = jparse(out)
        res["topics"].append({"topic": topic, "raw": out, "valid": j is not None,
                              "course_ok": bool(j) and j.get("course_id") == want,
                              "timing_ok": bool(j) and j.get("timing") == timing, "secs": round(secs, 1)})
    print(model, "topics done", flush=True)

    schema_c = {"type": "object", "properties": {
        "verdict": {"type": "string", "enum": ["supported", "unsupported"]},
        "evidence": {"type": ["string", "null"]}}, "required": ["verdict", "evidence"]}
    s = "\n".join(f"[S{i + 1}] {SRC[k]}" for i, k in enumerate(CLAIMS_SRC)) + "\n[S4] " + COURSE[172]
    for claim, ok in CLAIMS:
        p = (f"SOURCES:\n{s}\n\nCLAIM: {claim}\n\nIs every part of the claim directly supported by the sources? "
             f"Answer 'unsupported' if any detail (number, date, duration, product fact) is missing or different. "
             f"Give the source marker as evidence, or null. JSON only.")
        out, _, _, secs, _ = chat(model, "You are a strict fact-checker. Output JSON only.", p, schema_c, 80)
        j = jparse(out)
        verdict = j.get("verdict") if j else None
        res["claims"].append({"claim": claim, "truth": ok, "verdict": verdict, "raw": out,
                              "correct": verdict == ("supported" if ok else "unsupported"), "secs": round(secs, 1)})
    print(model, "claims done", flush=True)

    schema_m = {"type": "object", "properties": {"seo_title": {"type": "string"},
                "meta_description": {"type": "string"}, "slug": {"type": "string"}},
                "required": ["seo_title", "meta_description", "slug"]}
    for did, _, title, course, srcs, kw in DRAFTS:
        p = (f"Article title: {title}\nPrimary keyword: {kw}\nSummary: {SRC[srcs[0]][:400]}\n\n"
             f"Write SEO metadata: seo_title at most 60 characters containing the primary keyword; meta_description "
             f"between 120 and 155 characters, accurate, no prices or guarantees; slug lowercase words joined by "
             f"hyphens, at most 75 characters. JSON only.")
        out, _, _, secs, _ = chat(model, "You write accurate SEO metadata. Output JSON only.", p, schema_m, 200)
        j = jparse(out) or {}
        t, d, sl = j.get("seo_title", ""), j.get("meta_description", ""), j.get("slug", "")
        res["meta"].append({"id": did, "raw": j, "title_len": len(t), "desc_len": len(d),
                            "title_ok": 0 < len(t) <= 60, "desc_ok": 120 <= len(d) <= 155,
                            "slug_ok": bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", sl)) and len(sl) <= 75,
                            "kw_ok": kw.lower() in t.lower(), "guard": guard(f"{t} {d}"), "secs": round(secs, 1)})
    print(model, "meta done", flush=True)
    return res


if __name__ == "__main__":
    out_path, models = Path(sys.argv[1]), sys.argv[2:]
    results = json.loads(out_path.read_text()) if out_path.exists() else {}
    for m in models:
        results[m] = run(m)
        out_path.write_text(json.dumps(results, indent=1))
