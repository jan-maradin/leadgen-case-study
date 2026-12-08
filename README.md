# leadgen: evidence-first B2B lead discovery (case study)

leadgen finds companies that have a reason to buy **right now**. It backs every claim with a source and a verbatim quote, then drafts a first email that a human reviews before anything is sent.

It is the opposite of a mass-mailing tool. If the system cannot find a real, recent reason to reach out, the lead gets the status `no_hook` and no email is drafted.

The product repository is private because it holds customer configuration and data about real companies. This repository shows how the system works, the eval results, and selected pieces of the real code.

> **Pilot customer:** [PrTronic](https://www.prtronic.at/) (industrial displays, LED walls, digital signage), Slovenian market, five sectors in parallel\
> **Status:** M0–M2 done, M3 (drafts) in review with the customer, M4 (dashboard) in progress\
> **Author:** [Jan Maradin](https://github.com/jan-maradin) (design, code, evals, customer work)

![Offers screen: every offer the system extracted shows the source page and the quote it came from](docs/images/offers.jpg)
<sub>Dashboard, offers screen (Slovenian UI). The panel "Od kod to vemo" ("how we know this") shows the source page and the exact quote behind the extracted offer.</sub>

## How it works

```mermaid
flowchart LR
    subgraph Inputs
        R["Trigger radar<br/>news, local media, job ads"]
        S["Sector scan<br/>companies in a chosen sector"]
    end
    R --> V["Source check<br/>own crawler: quote + date"]
    V --> C["Company + website"]
    S --> C
    C --> P["Profile<br/>facts with source + quote"]
    P --> F["Scoring 1–5<br/>trigger + fit + reach,<br/>with a breakdown"]
    F --> K["Contact<br/>person or general inbox"]
    K --> D["Draft + critic"]
    D --> H{"Human review<br/>approve / edit / reject"}
```

1. **Trigger radar (main input).** Scans Slovenian news feeds and job ads for fresh events in the customer's sectors: openings, new locations, moves, renovations, expansions. Grok web search fills gaps for sectors with no feed results.
2. **Source check.** The own crawler re-reads every source. The model must return a verbatim quote and the page must carry a publication date; **code** verifies that the quote really is on the page ([`evidence.py`](snippets/evidence/evidence.py)). A model's summary is never treated as evidence.
3. **Profile.** The crawler picks the relevant subpages using sitemap rules, a checklist and the LLM for the remainder only. The model extracts facts; each fact carries `source_url` and a quote.
4. **Scoring.** Rating 1–5 from points (trigger 40, fit with the customer's offers 30, size 10, reachability 20), with a breakdown a salesperson can read.
5. **Contacts and drafts.** Recipients come from the company's own site. Two-step drafting: a brief, then the email, then a critic that flags weak claims. Nothing is sent in v1.0: a person approves, edits or rejects every draft in the dashboard.

## Results from the pilot (November 2026)

Measured on real Slovenian companies and reviewed by me, not only by an LLM judge.

| Step | Result |
|---|---|
| Company profiles (52 private clinics) | **224 / 225 claims correct** in a manual review of 20 profiles |
| Trigger radar, first live run | 19 fresh triggers, **95 % real and fresh**, **$0.075 per trigger** |
| Radar source check (dev set) | precision 5/5, recall 5/7, stale events refused 4/4 |
| Offer extraction from the customer's site (`extract_offers.v4`) | 8/8 offers found in each of 3 runs, 0 rejected |
| Lead scoring (holdout, 22 clinics) | Spearman 0.74 against my ranking; all 9 companies I would call rated 4–5 |
| Cost discipline | M3 (contacts + drafts) built and evaluated on **$1.76** of a $2 budget |

**What the evals also showed (and what I did with it):**
- On the scoring holdout, **rules alone ranked as well as rules + LLM** (τ-b 0.65 vs 0.64). The LLM stays only because its explanation of *which offer fits* feeds the draft. This gets re-checked against real reply rates in M5.
- Website discovery (`find_site.v2`) **fails its own bar** (2/4 correct, needs ≥ 80 % on ≥ 6). So it only proposes a site and a human confirms it.
- The draft critic flagged 18 of 19 first drafts as "review carefully". Either the critic is too strict or the drafts are weak; the customer's blind review decides which before tuning.
- The crawler does not execute JavaScript, so JS-only sites get `no_content`. It was measured on 10 clinics before deciding not to add Playwright yet.

## Engineering

**Prompts are code.** There are 29 versioned prompts (`extract_profile.v1` → `v5`, …; two of them are in [`snippets/prompts/`](snippets/prompts/)). Each step has a golden set split into `tune` and a frozen `holdout`, and the results are committed to the repository. The scoring eval refuses to call the model if the labels are not committed ([`holdout_lock.py`](snippets/evals/holdout_lock.py)), so the holdout cannot be quietly edited after seeing results.

**Multi-tenant by configuration, not code.** Everything specific to a customer lives in `tenants/<slug>/`: sectors, trigger types, scoring weights, tone, legal rules per country, draft composition. A new sector is a YAML file ([example](snippets/config/segment-private-healthcare.yaml)); adding a customer needs no code change. Principles 1–3 (evidence, no hook → no draft, human approval) cannot be switched off by config.

**Compliance is designed in.** Channel rules per country live in config (Austria: no cold email or calls under § 174 TKG 2021). The crawler respects `robots.txt` and `Crawl-delay`, rate-limits per host and refuses to run without an honest User-Agent with a contact ([`crawler/`](snippets/crawler/)). Google Maps is not scraped; discovery uses the official Places API. Portals whose terms forbid bots are excluded at search time.

**Observable, cheap and safe to run.**
- Every run records prompt version, model, cost, duration, result counts and `code_version`. There are monthly cost limits per customer and a hard spend cap on the radar, and steps are idempotent.
- Postgres (Supabase, 27 tables) uses row-level security per tenant. The pipeline runs as a restricted role that cannot change the schema or delete data, and admin accounts require TOTP 2FA with an audit log.
- CI on every push runs ruff, 300+ `pytest` tests (including schema tests on a throwaway Postgres), eslint, `tsc`, 300+ `vitest` tests, a production build and a secret scan.

**Working with Claude Code.** `CLAUDE.md` holds the product principles and working rules. Hooks run a secret scan before every commit, and skills log, scan and push each change. Every architectural decision goes to a decision log together with the alternatives considered.

## Stack

| Part | Tech |
|---|---|
| Pipeline | Python 3.12, uv, pydantic, httpx, selectolax, trafilatura, psycopg 3 |
| LLM | xAI Grok (`grok-4.3`, web search) behind a provider-agnostic layer; Gemini as candidate |
| Database | Supabase Postgres with RLS, SQL migrations |
| Dashboard | Next.js 16, React 19, TypeScript, Tailwind, Radix UI, Supabase Auth, Vitest |
| Ops | GitHub Actions, Dependabot; n8n for schedules (planned) |

## This repository

```
snippets/
  evidence/   verbatim-quote check shared by every LLM step, with safe repair of loosely copied quotes
  crawler/    polite fetching: robots.txt (RFC 9309), per-host rate limit, honest User-Agent
  evals/      holdout lock: the eval refuses to run until labels are committed and complete
  prompts/    two production prompts: profile extraction (v5) and trigger source check (v2)
  config/     a sector as configuration: discovery queries, trigger types, scoring weights, contact roles
docs/images/  screenshots
```

The code is copied from the product repository as it is, so imports point to its private package. The eval file is an excerpt and is marked as such.
