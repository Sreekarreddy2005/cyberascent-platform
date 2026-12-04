"""Sample approval items for local development and demos. Every one is marked SAMPLE in the portal and
never published (no connector accepts is_sample items). Two deliberately fail a check."""
from datetime import timedelta

from app.security import utcnow


def _at(days, hour):
    return (utcnow() + timedelta(days=days)).replace(hour=hour - 5, minute=30, second=0, microsecond=0)


SAMPLES = [
    dict(external_ref="sample-li-001", module="social", kind="social_post", channel="linkedin",
         scheduled_for=_at(1, 10),
         title="Five skills a cloud security fresher needs in 2027",
         body="Breaking into cloud security? Hiring managers keep asking for the same five things: IAM "
              "fundamentals, network basics, one cloud platform in depth, scripting, and a habit of reading "
              "logs. Our AWS DevOps track covers all five with hands-on labs.",
         rationale="Cloud security posts had the highest engagement on LinkedIn over the last 30 days."),
    dict(external_ref="sample-ig-002", module="social", kind="social_post", channel="instagram",
         scheduled_for=_at(2, 18),
         title="SAP FICO: what a day in the job looks like",
         body="From month-end close to vendor payments: a quick look at what SAP FICO consultants actually do. "
              "Swipe to see the five modules you will work with.",
         rationale="SAP FICO pages are the most visited course pages from organic search."),
    dict(external_ref="sample-fb-003", module="social", kind="social_post", channel="facebook",
         scheduled_for=_at(3, 11),
         title="Data analytics batch starting soon",
         body="Join our data analytics course with 100% placement guarantee! Special offer: ₹4,999 only "
              "for the first 20 students.",
         rationale="Data analytics enquiries rose last month; a batch announcement converts well on Facebook."),
    dict(external_ref="sample-blog-004", module="blog", kind="blog_post", channel="blog",
         scheduled_for=_at(4, 9),
         title="SAP FICO vs SAP MM: which should you learn first?",
         body="Both modules lead to strong careers, but they suit different backgrounds. If you come from "
              "commerce or accounting, FICO builds on what you know. If you have worked in purchasing or "
              "logistics, MM is the natural fit. This guide compares the day-to-day work, the learning curve "
              "and the roles each one opens.",
         meta={"meta_title": "SAP FICO vs SAP MM: Which to Learn First | CyberAscent",
               "meta_description": "Compare SAP FICO and SAP MM: daily work, learning curve and career paths."},
         rationale="Search Console shows rising impressions for “sap fico vs mm” with no page ranking for it."),
    dict(external_ref="sample-li-005", module="social", kind="social_post", channel="linkedin",
         scheduled_for=_at(5, 10),
         title="We are India's No.1 IT training institute",
         body="Thousands of students trust India's No.1 IT training institute. Enrol today.",
         rationale="Brand awareness post."),
]
