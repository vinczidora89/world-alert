# 01 · Requirements, gaps and assumptions (P2)

_Phase 1 · 2026-11-29 · Status: **FINAL**. The user (standing in for the PM) decided A1–A4 (D-009–D-012) and confirmed A5–A14 as a baseline (D-013)._

## 1. What the brief actually says

The brief, split into separate claims. Each requirement keeps its exact source words.

| # | Brief wording | Requirement | Explicit or implied |
|---|---|---|---|
| B1 | "users to be able to set up alerts" | Users set up their own alerts. There are user identities, and each alert belongs to a user | explicit |
| B2 | "get notified when something important happens in the world" | The system has to *find out* about world events (ingestion) and decide which ones matter to whom (matching) | explicit goal; the mechanism isn't stated |
| B3 | "like breaking news, market movements, natural disasters, that kind of thing" | Three example event categories. "that kind of thing" leaves the list open, so event **sources** need to be extensible as well | examples only, not a closed list |
| B4 | "Should work for both email and Slack" | Two delivery channels from day one | explicit |
| B5 | "flexible enough that we can add more channels later" | Channel extensibility is a stated architectural requirement | explicit |
| B6 | "We need an admin view too" | There is an admin role with some kind of view. Its purpose and powers aren't stated | explicit that it exists; nothing about what it does |

The brief does not mention: data sources, what counts as "important", latency, volume or scale, authentication, how notifications should read, noise control, delivery guarantees, privacy, cost, or platform (web, CLI, API).

## 2. Gaps and the PM questions they raise

Ordered by how much the answer changes the build.

| # | Gap | Question for the PM | Why it matters |
|---|---|---|---|
| G1 | **What "important" means** | Who decides whether an event is important: the user (their own criteria), the system (global severity), or both? | This is the core of the product, and it decides the data model and the matching logic |
| G2 | **Where the data comes from** | Which providers? Is a paid news or market API acceptable? | Cost, licensing, latency, and whether the demo can run without keys |
| G3 | **Who the users are** | An internal team tool, B2B customers, or the general public? | Slack points to a workplace. This drives auth, multi-tenancy, email compliance (unsubscribe) and scale |
| G4 | **What the admin does** | Observe (users, alerts, deliveries, failures), moderate (disable users or alerts), or configure (sources, thresholds, channels)? | Admin scope can range from one page to half the product |
| G5 | **How events are detected** | Is it enough to poll providers every few minutes, or do some sources need push or streaming? How fast is "breaking"? | Architecture (scheduler vs stream consumer) and how stale alerts can be |
| G6 | **Noise and duplicates** | Should one event ever produce two notifications? Do users want digests, cooldowns, quiet hours? | Without dedup, a polling design re-sends the same event on every poll |
| G7 | **How Slack is reached** | Per-user DMs through a Slack app, or posts to a channel via incoming webhook? | A Slack app needs OAuth and a workspace install; a webhook is just a URL |
| G8 | **Delivery guarantees** | What should happen when email or Slack is down: retry, give up, tell someone? | Retry logic, plus failure visibility, probably in the admin view |
| G9 | **Alert expressiveness** | Keywords? Asset plus % threshold? Region plus magnitude? Combinations (AND/OR)? | Rule model complexity |
| G10 | **Message content** | What goes in a notification? A link to the source? | Templates per channel |
| G11 | **Compliance and privacy** | Is an unsubscribe link needed (CAN-SPAM / GDPR)? Data retention? | Legally needed for commercial email; not an issue for an internal tool |
| G12 | **"Add more channels later"** | Which channels are likely next (SMS, Teams, push, webhook)? Added by developers in code, or configured by admins at runtime? | Plugin interface vs runtime configuration |

## 3. Proposed assumptions (our answers to the PM questions)

Each one fills a gap above. Once confirmed, the significant ones become `D-###` entries.

| # | Gap | Proposed assumption | Reason | Status |
|---|---|---|---|---|
| A1 | G1 | ~~Importance comes from user-defined rules on structured events (users set thresholds per category)~~ **REJECTED by user, C-007.** → **Importance is admin-curated and global.** Each event carries a category and a normalised `severity` taken from source-native signals (earthquake magnitude, % price move, news priority). **Admins set the importance rules for each category** (e.g. min magnitude, min % move, news keywords or min priority). An event that passes its category's rule is *important*. Users only choose **which categories** they want and **where** to be notified. No ML or LLM scoring in the MVP | One shared definition of "important" for the whole organisation, and users don't need to understand thresholds. Still deterministic and testable | **decided, D-009** |
| A2 | G2 | ~~fixtures plus one real keyless feed~~ (C-008) → ~~fixtures only~~ (D-012, superseded after C-010) → **Pluggable event-source interface. Fixture/replay sources for news and markets. For disasters, a USGS earthquake adapter written against a recorded real USGS response (used as the fixture), with live fetch behind an env flag** | Proves the interface fits a real provider at ~20–30 min, while the demo stays offline and deterministic. USGS is free, keyless and has a severity signal (verified, C-011) | **decided, D-015** |
| A3 | G3 | **An internal tool for one organisation** (one Slack workspace, company email). No multi-tenancy, no public sign-up | Slack points to a workplace. This removes tenancy and most email-compliance work | **decided, D-010** |
| A4 | G4 | **Admin = observe + light moderation + importance rules**: see users, alerts, recent events, and the delivery log with failures; enable or disable a user, an alert or a source; **edit the importance rule for each category** (follows from D-009, see C-009). No runtime channel or source configuration | The most useful 20% of admin. Editing importance rules is the minimum that admin-curated importance requires | **decided, D-011** |
| A5 | G5 | **Polling on an interval** (configurable, about 1–5 min) plus a manual "ingest now" or replay command for the demo | Simple and enough for the example categories. Streaming is a level-up | **decided, D-013** |
| A6 | G6 | **At most one notification per (alert, event)**, enforced by a unique constraint. Events are deduplicated by `(source, external_id)`. No digests or quiet hours in the MVP | This bug is certain with polling, so it is in scope. Digests are a level-up | **decided, D-013** |
| A7 | G7 | **Slack via incoming webhook URL** set on the user's Slack destination. A Slack app with DMs is a level-up | No OAuth, and offline tests can use a mock webhook | **decided, D-013** |
| A8 | G8 | **Every delivery attempt is recorded** (status, error). Failures show in the admin view. A small fixed retry (e.g. 3 attempts) at most; no queue or worker infrastructure | Visibility matters more than guaranteed delivery at MVP scale | **decided, D-013** |
| A9 | G9 | ~~One rule per alert with category-specific user filters~~ (superseded by D-009). → **An alert = a user's subscription to one category plus one destination** (an email address *or* a Slack webhook; both channels = two alerts. Narrowed from "one or more" by D-019 after R-001). No personal filters in the MVP; personal filters on top of the global rules are a level-up | Follows from admin-curated importance. Keeps the user side trivial | **decided, D-013** (follows D-009) |
| A10 | G10 | Short plain-text templates per channel: title, category, severity, time, source link | Enough to show channel-specific formatting | **decided, D-013** |
| A11 | G11 | Out of scope (internal tool, A3). Noted as a known limitation | Follows from A3 | **decided, D-013** |
| A12 | G12 | **Channels are added by developers**: one interface (`send(destination, notification)`) plus a registry, with each channel defining its own destination config. No runtime plugin loading | Meets B5 with the least machinery. Adding a channel is one file and one registration | **decided, D-013** |
| A13 | — | **Auth is minimal**: seeded users with a role flag (user/admin) and a simple login or user switcher. Production auth (SSO) is out of scope and named as a limitation | Auth isn't what the brief is about. Role separation is enough to show the admin view | **decided, D-013** |
| A14 | — | **Single process, single small database (SQLite), small scale** (tens of users, hundreds of events a day) | Fits an internal tool and the time budget | **decided, D-013** |

## 4. Implicit non-functional requirements

These follow from the brief even though it never states them.
- **Testability offline:** fixture sources and fake channels (console or Mailpit for email, a mock webhook for Slack). Required by CLAUDE.md, and needed for any credible verification.
- **Idempotency:** re-ingesting the same events must not send notifications again (A6).
- **Extensibility on two axes:** channels (explicit, B5) and sources (implied by "that kind of thing", B3). Both get the same plugin shape.
- **Observability:** an admin can't be useful without a delivery log (A4, A8).
- **Secrets stay out of the repo:** SMTP credentials and other system secrets come from env or config.
- **User-entered destinations are untrusted input and partly secrets** (added after R-002, D-019): Slack webhook URLs are checked against a host allowlist (SSRF) and masked in the admin and in logs (a webhook URL is a credential); email destinations are limited to the company domain.

## 5. Deferred from the MVP vs. out of scope

_Rewritten after the user's review (C-010). The earlier version lumped held-back product needs together with things outside the product, under one label._

### 5a. Deferred from the MVP (on the level-up path)

The product will probably need these. They are held back because they cost more than they add within the ~3h build (D-006), not because they are wrong.

| Item | Why it's not in the MVP | Cost estimate | Trigger to add it | Ref |
|---|---|---|---|---|
| Real news and market providers | No free, keyless option with a usable severity signal: NewsAPI needs a key and its free tier is for development only; market APIs are keyed and rate-limited, and % move needs price-history state | 45+ min each, plus licensing | A provider is chosen and a key is available | D-015 |
| Live USGS fetch | Built but env-gated; the demo can't depend on live events passing a threshold | — (in the MVP behind a flag; first cut if the build runs over) | — | D-015 |
| Multi-tenancy | Touches every table and query (tenant field and filter); needs two admin levels (platform and company); each company's own Slack workspace usually means a Slack app with OAuth; raises a new question for D-009 (global or per-company rules); tenant isolation is a security property and risky to rush. Not what the brief is about | 1.5h+ to do safely | The product becomes customer-facing SaaS (D-010 revisited) | D-010 |
| Self sign-up and production auth (SSO, or email verification and password reset) | A full auth product, not what the brief is about; seeded users with a role are enough to show the user/admin split | 1h+ | Real users beyond a demo | D-013 / A13 |
| Email compliance (unsubscribe, CAN-SPAM/GDPR) | Needed only once email goes outside the organisation | ~30 min | Multi-tenancy or public users | D-013 / A11 |
| Personal relevance filters on top of the global rules | Global rules first (D-009); the importance → relevance pipeline keeps this a plug-in step | ~45 min | Users ask for finer alerts | D-009 |
| LLM-based importance or relevance scoring | Non-deterministic, needs a key, hard to test offline | ~1h | Rules prove too coarse for news | D-009 |
| Admin override of a single event (suppress or promote) | Not needed to show admin-curated rules | ~20 min | Admins need to fix one-off misses | D-009 |
| Digests, cooldowns, quiet hours | Duplicate prevention (A6) covers the certain bug; noise tuning comes later | ~45 min | Noise complaints | D-013 / A6 |
| Slack app with OAuth and per-user DMs | A webhook is enough for one workspace | ~1h | Per-user DMs or multi-workspace | D-013 / A7 |
| Queue-based delivery with durable retries | Recorded attempts plus a small retry are enough at this scale | ~1h | Volume, or delivery SLAs | D-013 / A8 |
| Runtime channel or source configuration by admins | Developers add channels in code (A12); admins only edit importance rules | ~1h | Non-developers need to add destinations | D-011, D-013 / A12 |
| Streaming/push ingestion | Polling is enough at minute-level latency | varies | Sub-minute latency is needed | D-013 / A5 |
| Cross-source event dedup (same quake from USGS and GDACS) | Only one disaster source in the MVP | ~45 min | A second source for the same category | — |
| Horizontal scaling, HA | Tens of users, hundreds of events a day (A14) | varies | Real load | D-013 / A14 |

### 5b. Out of scope for this product

None at the moment. Everything cut so far is deferred, not rejected. Public consumer sign-up comes closest: it doesn't fit an internal tool (D-010), and would only return together with multi-tenancy above.

## 6. Resolved after the user's review

- A5–A14 confirmed as drafted → D-013.
- Interpretation confirmed: "admin-curated" means admins edit **rules per category** (thresholds/keywords), not hand-approving individual events. Approving events one by one would delay every alert until an admin acts. Manual override (suppress or promote a single event) is a possible level-up. The importance-vs-relevance pipeline constraint is recorded in the D-009 addendum.
- Still open, for phase 2 (P3): stack choice; real-source formats (below).
- USGS format verified 2026-11-29 (C-011, D-015). Open for design: whether to re-evaluate events that USGS later revises (`updated`), since dedup on `(source, external_id)` would otherwise skip an upward revision.
- News and market provider formats: only needed when those level-ups are designed.
