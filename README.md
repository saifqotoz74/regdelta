# Regdelta

**Regulatory change, resolved into policy diffs.**

Banks are told what changed by the regulator. Nobody tells them which paragraph of which internal policy is now wrong. Regdelta reads new US banking rules as they are published, pulls out what they actually require, finds the internal policy sections those requirements contradict, and drafts the amendment — as a diff, with the citation, behind a review and sign-off step.

![Overview](docs/screenshots/overview.png)

## The problem

A compliance team in a mid-size bank reads regulatory change by hand. An analyst opens the Federal Register, skims a 60-page final rule, works out which of a few hundred policy paragraphs it touches, edits the policy in Word, routes it for approval, and tries to remember the whole thing when the examiner asks six months later. The failure mode is not that they never read the rule. It is that a threshold buried on page 44 changes a number in a policy nobody re-opened.

The volume is not small. US agencies published **2,441 final-rule documents in 2025** ([RegWatch, from the Federal Register API](https://www.regwatch.io/blog/how-many-regulatory-changes-per-year)). A typical institution receives roughly **234 regulatory alerts a day** across 1,374 regulators, per Thomson Reuters Regulatory Intelligence. In CUBE's [Cost of Compliance 2025](https://139546379.fs1.hubspotusercontent-eu1.net/hubfs/139546379/Cost%20of%20Compliance%20Report%202025.pdf), 82% of surveyed firms track 26–100 regulatory developments a month and 79% say more than a quarter of them require action. PwC's [Global Compliance Study 2025](https://www.pwc.de/de/risk-regulatory/global-compliance-survey/pwc-global-compliance-study-2025-fs-industry-lens.pdf) puts regulatory change at the top driver of financial-services compliance spend.

## What it does

1. **Ingest.** Polls the Federal Register API for rules and proposed rules from the OCC, FRB, FDIC, CFPB, FinCEN, SEC, NCUA, FCA and FHFA. Live, or from the 70 real documents cached in `fixtures/`.
2. **Extract.** Deterministic, no model calls: operative obligations (`must`, `shall`, `may not`), their kind (prohibition, recordkeeping, reporting, disclosure, governance, deadline), CFR amendatory instructions ("§ 1003.2 is amended by revising…"), numeric threshold moves ("$61 million from $59 million"), effective dates, and the compliance areas a rule touches.
3. **Match.** Scores every internal policy section against the rule: shared compliance areas, matched regulatory vocabulary, cited CFR parts, and — the highest-signal case — a policy that still states a number the rule has just changed.
4. **Draft.** Produces a concrete amendment per impacted section: a numeric replacement when a threshold moved, or a new clause quoting the operative sentence with its citation. Rendered as a unified diff against the policy file.
5. **Review.** An analyst edits, accepts or rejects. Accepting applies the text, bumps the policy version and writes a hash-chained audit entry. Nothing is applied silently.
6. **Export.** A per-rule evidence pack (markdown) with obligations, amendments, drafts, decisions and the audit chain.

![Review queue](docs/screenshots/proposal.png)

## Run it

```bash
pip install -r requirements.txt
python3 -m regdelta seed      # 7-policy library + 70 cached real rules, full pipeline
python3 -m regdelta serve     # http://127.0.0.1:8000
```

Live ingestion instead of the cache:

```bash
python3 -m regdelta ingest --days 120 --limit 20
```

Other commands: `python3 -m regdelta analyse` (re-run extraction, matching and drafting), `python3 -m regdelta export 2026-26085` (evidence pack to stdout), `python3 -m regdelta verify-audit` (check the hash chain). Tests: `python3 -m pytest -q`.

## What actually works

- **Real data, real text.** The 70 documents in `fixtures/` are live Federal Register records with their full raw text cached, so the demo runs offline and every finding points at a real notice.
- **The threshold case is genuinely solved end to end.** CFPB's HMDA asset-size adjustment ([2026-26085](https://www.federalregister.gov/documents/2026/12/22)) moves the exemption from $59 million to $61 million; Regdelta finds the policy section that still says $59 million, drafts the replacement, and applies it on approval with a version bump. That is the whole product thesis in one flow.
- **Obligation and amendment extraction** is rule-based and inspectable; every row links back to the sentence it came from.
- **Audit chain** is real: SHA-256 over each entry plus the previous hash, verified by `verify-audit`.
- **Tests** cover extraction, matching, drafting, the API decision path and audit-chain tampering.

## What is not solved (read this before believing the demo)

- **Clause drafting is templated, not written.** A new clause quotes the rule's operative sentence with its citation; it is a starting point an analyst must rewrite into house style. Only the numeric-threshold path produces text that could be applied as-is.
- **Precision, not recall, is the current trade-off.** Matching is deterministic keyword/area/citation scoring. It misses paraphrased obligations and it produces false positives — several of the 35 drafts in the demo are "this rule says something in an area your policy covers", not "your policy is wrong here". A production version needs an embedding or LLM pass with the same citation discipline.
- **US federal only.** No EUR-Lex, no FCA Handbook, no state regulators, no enforcement actions or guidance (which move policy more often than rules do).
- **No auth, no tenancy, no workflow routing.** Single-user SQLite, one reviewer name typed into a box. Real deployments need SSO, role separation between drafter and approver, and retention policy.
- **The policy library is a realistic seed, not a customer's.** Seven policies written to look like a mid-size bank's, not a real bank's document set.

## Market, payer, price

RegTech is estimated at **$29.3B in 2026 growing to $112.1B by 2033** ([Grand View Research](https://www.grandviewresearch.com/industry-analysis/regulatory-technology-market)); compliance software alone is put at **$39.3B in 2026** ([Grand View](https://www.grandviewresearch.com/industry-analysis/compliance-software-market-report)). Regulatory-change intelligence specifically is an established paid category: Thomson Reuters Regulatory Intelligence, CUBE, Ascent, 4CRisk, Compliance.ai.

- **Who pays:** the bank — specifically the regulatory change / compliance policy function, then the GRC platform budget. Buyer is a Chief Compliance Officer or Head of Regulatory Change.
- **What they pay today:** enterprise regulatory-intelligence subscriptions run from roughly $50k to several hundred thousand dollars a year; GRC platforms with policy modules sit in the same range. Analyst seats on the cheaper tools land in the low hundreds per month.
- **Wedge:** not "we have more alerts" — the incumbents win that. The wedge is *the diff*: turning a change into an approved policy amendment with evidence, priced per policy rather than per alert feed, sold first to mid-size banks and fintechs that cannot afford a $250k platform and currently do this in Word and email.
- **Honest read:** the category is real and funded, and this repo is a working proof of the diff flow, not a company. Nothing here is defensible on its own; the defensible asset would be a corpus of customer policy libraries with mapped controls, which compounds and which no incumbent has for the mid-market.

## Why now

Rule volume keeps climbing while compliance headcount does not, and the drafting step — the expensive, slow, human part — just became automatable in a way a CCO will accept, provided every sentence carries its citation. Regulators are also explicitly asking for evidence of a change-management process (the audit chain, not the alert feed, is what gets examined).

## The hardest part

Not reading the rule. It is deciding, defensibly, **which policy clause is now wrong**, and writing replacement text a lawyer will sign. That means high-precision matching with an explanation per hit, an audit trail that survives examination, and an editing surface that keeps the analyst in control. Getting precision wrong is worse than doing nothing: a false "no impact" finding is a supervisory finding, and a false positive trains the team to ignore the tool.

## What I would build next

1. LLM extraction and drafting with sentence-level citations, evaluated against a labelled set of ~200 rule-to-policy pairs (precision target: no false "no impact").
2. EU and UK sources (EUR-Lex, FCA Handbook, EBA), then a cross-jurisdiction view of the same obligation.
3. Policy → control → test mapping, so an accepted amendment creates the control test the internal audit function will run.
4. Change history on the rule side too: proposed rule → final rule diff, so policy teams see the change coming.
5. Multi-tenant with SSO, drafter/approver separation, and evidence-pack export in the formats examiners ask for.

## Layout

```
regdelta/
  extract.py      obligation, amendment, threshold and date extraction
  match.py        policy-section scoring and rationale
  draft.py        amendment drafting and unified diffs
  pipeline.py     ingest -> analyse -> match -> draft
  api.py          FastAPI app and routes
  web/            single-page UI (no build step)
  seed/policies/  the seven-policy demo library
fixtures/         70 real Federal Register documents + cached raw text
scripts/          screenshot capture
tests/            extraction, matching, drafting, API, audit chain
```

## Data and licence

Rule text comes from the Federal Register (public domain). The policy library is synthetic, written for this demo. Code: MIT.
