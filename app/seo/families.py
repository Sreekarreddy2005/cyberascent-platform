"""Course families for niche-first prioritisation (Wave 3 proposal §6).

Tier 1 families are where the evidence (Search Console, GA4 form starts) and the competition say we can win first.
Tier 3 are broad terms dominated by vendors and MOOCs: never chased now. Everything else falls back to the
catalogue category (Tier 2). The list is re-scored once real volume data exists; it is deliberately short.
"""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Family:
    id: str
    label: str
    tier: int
    pattern: str  # matched against queries, URLs and course names (case-insensitive)
    why: str

    def matches(self, text: str) -> bool:
        return bool(re.search(self.pattern, text or "", re.IGNORECASE))


FAMILIES: tuple[Family, ...] = (
    Family("actimize", "NICE Actimize / AML", 1, r"actimize|\baml\b|anti[- ]money|\bsam\b.*\brcm\b",
           "Vendor training is gated; competitors are generic. Most course form starts across four URLs."),
    Family("xstore", "Oracle Xstore POS", 1, r"x ?store|xstore",
           "Our only query near page one (position 18); partner-oriented vendor training."),
    Family("abinitio", "Ab Initio / ETL", 1, r"ab[- ]?initio|datastage|informatica|\betl\b",
           "Highest course form starts on one URL; few credible providers."),
    Family("powerbi_embedded", "Power BI Embedded", 1, r"power ?bi[- ]embedded|powerbi[- ]embedded",
           "Top organic landing page; a specific developer niche."),
    Family("collibra", "Collibra / data governance", 1, r"collibra|data governance",
           "Organic landings and form starts; growing governance demand."),
    Family("test_automation", "Test automation (Tosca, accelQ, Selenium)", 1,
           r"tosca|accel ?q|selenium|sdet|test automation|automation test",
           "Tool-specific live training; form starts and impressions."),
    Family("salesforce_dev", "Salesforce Commerce Cloud / Lightning", 1,
           r"salesforce[- ](commerce|lightning|developer|vlocity)|commerce cloud|\blwc\b",
           "Trailhead dominates certification; live developer training less so."),
    Family("tableau", "Tableau", 3, r"tableau", "Positions 55–65 against vendors and MOOCs."),
    Family("aws_devops", "AWS / DevOps", 3, r"\baws\b|devops", "Broad terms dominated by large providers."),
    Family("hadoop", "Hadoop", 3, r"hadoop", "Declining, broad, dominated by MOOCs."),
    Family("sharepoint", "SharePoint", 3, r"sharepoint", "Broad term dominated by Microsoft and MOOCs."),
)
BY_ID = {f.id: f for f in FAMILIES}


def family_of(*texts: str) -> Family | None:
    """First family that matches any of the texts (query, URL, course name), Tier 1 before Tier 3."""
    for f in FAMILIES:
        if any(f.matches(t) for t in texts if t):
            return f
    return None


def tier_of(*texts: str) -> int:
    f = family_of(*texts)
    return f.tier if f else 2


BRANDED = re.compile(r"cyber ?ascent|cyberascent|cyber-ascent", re.IGNORECASE)


def branded(query: str) -> bool:
    return bool(BRANDED.search(query or ""))
