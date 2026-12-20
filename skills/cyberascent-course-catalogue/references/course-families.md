# Course families and tiers

Summary of `app/seo/families.py` (Wave 3 strategy, section 6). The code wins on any difference.

- **Tier 1:** where our own evidence (Search Console, GA4 form starts) and the competition say CyberAscent can win
  first. Prioritise.
- **Tier 2:** every other course, grouped by its catalogue category. Prioritise by evidence.
- **Tier 3:** broad terms dominated by vendors and MOOCs. Not chased now.

Patterns are matched case-insensitively against queries, URLs and course names; the first match wins, Tier 1
before Tier 3.

| Family id | Label | Tier | Matches | Why |
|---|---|---|---|---|
| actimize | NICE Actimize / AML | 1 | actimize, AML, anti-money laundering, SAM … RCM | Vendor training is gated; competitors are generic; most course form starts |
| xstore | Oracle Xstore POS | 1 | xstore, x store | Our query nearest page one; partner-oriented vendor training |
| abinitio | Ab Initio / ETL | 1 | ab initio, DataStage, Informatica, ETL | Highest form starts on one course URL; few credible providers |
| powerbi_embedded | Power BI Embedded | 1 | power bi embedded | Top organic landing page; a specific developer niche |
| collibra | Collibra / data governance | 1 | collibra, data governance | Organic landings and form starts; growing governance demand |
| test_automation | Test automation (Tosca, accelQ, Selenium) | 1 | tosca, accelq, selenium, sdet, test automation | Tool-specific live training; form starts and impressions |
| salesforce_dev | Salesforce Commerce Cloud / Lightning | 1 | salesforce commerce / lightning / developer / vlocity, commerce cloud, LWC | Trailhead dominates certification; live developer training less so |
| tableau | Tableau | 3 | tableau | Positions 55–65 against vendors and MOOCs |
| aws_devops | AWS / DevOps | 3 | aws, devops | Broad terms dominated by large providers |
| hadoop | Hadoop | 3 | hadoop | Declining, broad, dominated by MOOCs |
| sharepoint | SharePoint | 3 | sharepoint | Broad term dominated by Microsoft and MOOCs |

Branded queries ("cyberascent", "cyber ascent") are excluded from demand analysis.

## Topical pillars used by the blog

From `app/research/topics.py` (course-master categories → pillar):

| Pillar | Categories |
|---|---|
| Data, BI and governance | Business Intelligence, Database Technologies, Big Data, ETL |
| Test automation | QA/Testing, Selenium |
| Cloud and identity | Cloud Computing, IAM Technologies, Networking |
| Enterprise apps | Microsoft, Middleware Technologies, ORACLE Technologies, ERP, CRM, AML & Compliance |
