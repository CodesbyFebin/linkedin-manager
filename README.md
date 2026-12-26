<p align="center">
  <img src="assets/social-preview.png" alt="CodesbyFebin LinkedIn Manager. 40 agent skills. Draft, audit, approve." width="900" />
</p>

# LinkedIn Manager

CodesbyFebin agent desk for LinkedIn, X, Instagram, YouTube, and WhatsApp. Draft, show the draft, wait for yes. Nothing publishes without that word.

<p align="center">
  <img src="https://img.shields.io/github/v/release/CodesbyFebin/linkedin-manager?color=00ff00&label=release" alt="Latest release">
  <img src="https://img.shields.io/badge/Claude_Code-Compatible-D97757?logo=anthropic&logoColor=white" alt="Claude Code Compatible">
  <img src="https://img.shields.io/badge/Codex-Compatible-111827" alt="Codex Compatible">
  <img src="https://img.shields.io/badge/skills-40-00ff00" alt="40 skills">
  <img src="https://img.shields.io/badge/License-MIT-22C55E.svg" alt="MIT License">
</p>

Plugin id `linkedin-manager`. Operator overlay: `references/operator-codesbyfebin.md`. Architecture: `ANALYSIS.md`. Skill index: `SKILLS.md`.

> Other desks: `agent-x-desk`, `agent-instagram-desk`, `agent-youtube-desk`, `agent-whatsapp-desk`. No board scrape. No autopilot.

## CodesbyFebin desk (9 added)

The upstream loop is intact. These nine are original to this distribution:

| Skill | Use |
|---|---|
| `linkedin-carousel-writer` | Document or carousel script from one claim |
| `linkedin-newsletter` | Issue, not a feed post |
| `linkedin-connection-note` | One named person. Refuses lists |
| `linkedin-analytics-review` | Read a paste. Does not scrape |
| `linkedin-series-builder` | 4 to 6 posts from one thesis |
| `linkedin-case-receipt` | Proof post from a build log |
| `linkedin-cta-lab` | Three closes, no full rewrite |
| `linkedin-poll-writer` | Poll plus companion text |
| `linkedin-approval-gate` | Pass/fail before anything goes out |

Quick start with no keys: open the repo in Claude Code and ask for a case receipt. Tier 0 returns a paste block.


## Ten more (v1.2.0)

| Skill | Use |
|---|---|
| `linkedin-headline-lab` | Five headlines from a role and a proof |
| `linkedin-first-comment` | The comment that holds the link |
| `linkedin-hook-lab` | Five openings, no body |
| `linkedin-quote-comment` | One post, one comment, no batch |
| `linkedin-correction` | Public fix when an earlier claim was wrong |
| `linkedin-event-note` | Talk or meetup, no fake scarcity |
| `linkedin-experience-bullet` | Four proof bullets for one role |
| `linkedin-silence-audit` | What not to post |
| `linkedin-ist-window` | IST timing from a paste, or a labeled default |
| `linkedin-feature-picker` | Three Featured pins you already shipped |

The approval gate now runs `python3 scripts/approval_gate.py`. A passing table is not permission to publish: a write also needs a single-use approval record, created by you with `python3 scripts/approve.py request ...`.


## Job hunter desk

Five skills. They do not scrape boards and they do not click Apply.

| Skill | Use |
|---|---|
| `linkedin-job-intake` | File a description you pasted |
| `linkedin-job-fit` | Overlap against your profile. Yes, weak, or no |
| `linkedin-job-note` | One note for one role |
| `linkedin-job-answers` | Form boxes you paste yourself |
| `linkedin-job-log` | Ledger only after you say you submitted |

`python3 scripts/job_fit.py job.txt profile.txt` stays offline.

## Agent desks

Own skills. Not wrappers around another brand.

| Desk | Job |
|---|---|
| `agent-x-desk` | One post or a 4-line thread. 280-char gate. |
| `agent-instagram-desk` | Caption plus alt text. No hashtag wall. |
| `agent-youtube-desk` | Title, description, and pinned comment. |
| `agent-whatsapp-desk` | One business reply. No broadcast list. |


## Questions answer engines ask

What is it? A CodesbyFebin skill desk. Agents draft. You type yes before anything is sent.

Does it scrape LinkedIn or auto-apply? No. Job skills take a paste. The log updates only after you say you submitted.

How do I install it? `/plugin marketplace add CodesbyFebin/linkedin-manager` then `/plugin install linkedin-manager@linkedin-manager`.

Where is the skill list? [SKILLS.md](SKILLS.md). Machine-readable summary: [llms.txt](llms.txt).

## Install

Pick whichever way you use Claude Code or Codex:

### Codex CLI

```bash
codex plugin marketplace add CodesbyFebin/linkedin-manager
codex plugin add linkedin-manager@linkedin-manager
```

To test a local clone before publishing changes:

```bash
git clone https://github.com/CodesbyFebin/linkedin-manager.git
cd linkedin-manager
codex plugin marketplace add .
codex plugin add linkedin-manager@linkedin-manager
```

### claude.ai (web)

1. Open [claude.ai](https://claude.ai) and click **Customize** in the sidebar
2. Open the **Plugins** tab
3. Click **Add**
4. Choose **Add marketplace** → **Add from a repository**
5. Paste `CodesbyFebin/linkedin-manager` there and sync
6. Find the plugin under **Discover**, then click **Add**
7. Done. The skills activate automatically when you ask about LinkedIn.

> Note: Skills/Plugins require a paid Claude plan (Pro, Max, Team, or Enterprise) with code execution enabled.

### Claude Desktop (Mac / Windows)

1. Open Claude Desktop
2. Click **Customize** in the left sidebar, then open the **Plugins** tab
3. Click the **Add** dropdown at the top right and choose **Add marketplace**
4. Select **Add from a repository**, paste `CodesbyFebin/linkedin-manager`, and sync
5. Switch to the **Discover** tab and find the plugin in the list
6. Click the **+** on the plugin card to install it
7. Switch back to **Yours** to confirm it is listed and enabled
8. Done. Start a new conversation and ask Claude to write a LinkedIn post.

> The tab switch in steps 5 and 7 is the part that trips people: syncing a marketplace puts the plugin in the catalog (**Discover**), not in your installed list (**Yours**). The **+** in step 6 sits on the plugin card itself, not beside a section heading.

### OpenClaw

1. Open your OpenClaw working directory
2. Clone the skills into it:
   ```bash
   git clone https://github.com/CodesbyFebin/linkedin-manager.git
   ```
3. In OpenClaw settings, add this to your system prompt:
   ```
   You have LinkedIn marketing skills in ./linkedin-manager/.
   For any LinkedIn task, read the relevant skills/*/SKILL.md first.
   Use lib/url_parser.py for URL parsing,
       lib/apify_client.py for reading posts / comments / engagers,
       lib/publora_client.py for publishing actions.
   ```
4. Done. Ask OpenClaw to write a LinkedIn post or comment.

### Claude Code (CLI / VS Code / JetBrains)

```
/plugin marketplace add CodesbyFebin/linkedin-manager
/plugin install linkedin-manager@linkedin-manager
```

Or clone the repo and open it as your working directory — the skills activate with no plugin install, which is the route to use where `/plugin` is unavailable:

```bash
git clone https://github.com/CodesbyFebin/linkedin-manager.git
cd linkedin-manager
```

The repo ships a `.claude/skills/` mirror of symlinks, so Claude Code finds all 40 skills on its own.

### Hermes Agent

Hermes Agent (Nous Research) follows the agentskills.io open standard and loads `skills/*/SKILL.md` directly. Clone the bundle into your Hermes skills folder:

```bash
git clone https://github.com/CodesbyFebin/linkedin-manager.git ~/.hermes/skills/linkedin-skills
```

Coming from OpenClaw? `hermes claw migrate` imports these skills automatically. Then call `/<skill-name>` from any of your Hermes chat surfaces.

### Any agent (skills CLI)

One command that works across Claude Code, Codex, Cursor, and any other agent that reads SKILL.md files:

```bash
npx skills add CodesbyFebin/linkedin-manager
```

> **Found this useful? [Star the repo](https://github.com/CodesbyFebin/linkedin-manager).** Curated Claude Code and Codex directories rank and gate by star count, so a star is what makes these skills findable for the next person. It is the only thing we ask. No signup, no email.

## What you can do

Once installed, just ask Claude Code or Codex for help with LinkedIn. The right skill activates automatically.

**Write a post:**
> "Write me a LinkedIn post about why AI agencies are replacing traditional ones. Make it viral."

**Comment on someone's post:**
> "Comment on this post: https://linkedin.com/posts/... — I want to add a thoughtful take."

**Check a draft before publishing:**
> "Audit this post draft for AI tells and algorithm issues: [paste your text]"

**Reverse-engineer a viral post:**
> "What hook formula does this post use? https://linkedin.com/posts/..."

**Plan your week:**
> "Create a 7-day LinkedIn content plan. I'm a B2B SaaS founder targeting VPs of Marketing."

**Rewrite your profile:**
> "Optimize my LinkedIn profile for inbound leads: https://linkedin.com/in/yourname"

**Remove AI tells from any text:**
> "Humanize this text: [paste AI-generated draft]"

Every skill shows you a draft first and waits for your OK before doing anything. Nothing gets posted without your approval: on the Publora and custom-poster tiers, `lib.publish` refuses to send without a single-use approval record bound to that exact text, account and schedule (see [The approval boundary](#the-approval-boundary)).

## Core workflows

The bundle ships **40 skills**. See the [complete linked skill catalog](SKILLS.md) for all writing, career, approval, and platform desks.

| Skill | What it does |
|---|---|
| **Post Writer** | Drafts viral-ready posts using 20 proven 2026 hook formulas (anaphora, R.I.P. obituary, year-over-year pivot, curiosity gap, emotional cold-open, controlled A/B, false-binary, and 13 more) plus a founders-edition angle library, picked by engagement goal |
| **Comment Drafter** | Drafts a comment on any LinkedIn post from its URL |
| **Reply Handler** | Drafts a reply to any comment, correctly handling LinkedIn's 2-level thread flattening. Or give it just a post URL and it sweeps the whole thread — every top-level comment and reply — filters out low-value ones, and drafts the rest in one batch |
| **Post Audit** | Checks your draft against 2026 algorithm rules and AI-detection patterns before you publish |
| **Humanizer** | Removes the AI tells human readers and LinkedIn's slop filter react to: 2026 AI vocabulary scored by paragraph density, reveal bridges, staccato fragment stacks, stacked triads, performed sincerity; caps em dashes instead of banning them. Does not promise to beat detectors (no edit reliably does). Bundles three sub-tools: AI-emoji density scorer, multi-detector spread tester (GPTZero, Originality.ai, ZeroGPT, Sapling, Copyleaks) that documents how much they disagree, and a rule-explainer reference for defending stylistic choices. |
| **Hook Extractor** | Reverse-engineers the hook formula from any viral post. Returns a blank template you can fill with your own topic |
| **Content Planner** | Creates a 7-day plan with daily post topics, formats, hooks, posting times, and comment targets |
| **Engagement Monitor** | Two read-side workflows: (1) tracks your comment threads for author replies and drafts follow-ups in the 6-24h window; (2) pulls likers and commenters on any post and groups them by ICP fit (peer / aspirational / prospect). |
| **Profile Optimizer** | Rewrites your headline, About section, Featured section, and Experience for 2026 conversion patterns |
| **Employee Advocacy** | Plans a team LinkedIn program: 14-day launch, posting cadence, brand governance, ROI tracking |
| **Repurposer** | Turns content from another platform (tweet, thread, YouTube video, blog, newsletter) into a native LinkedIn post: re-hooks for the fold, expands to the 900-1300 char sweet spot, moves links to the first comment, runs the humanizer |
| **Interviewer** | Interviews you and keeps the answers in a Story Bank: roles, receipts with real numbers, turning points, scars, positions you would defend. Every other skill reads it, so drafts stop asking you for a specific number mid-request. Also runs a focused interview that turns one topic into a post spine. The only skill that works when you have never posted before, since it needs a career rather than an archive |

## Built for founders

If you are a founder, the bundle ships a dedicated founder layer. Your real constraint is rarely reach. It is a small number of high-stakes readers: the next investor, the next hire, the design partner who becomes a case study. The founder layer optimizes for trust with that narrow audience instead of impressions.

- **10 founder angles** (`references/founder-topics.md`) as fill-in templates: reprice the category, content-to-pipeline, audience of one, the scarce-shots math, the unglamorous bet, the limit of delegation, designed serendipity, the evasive-sentence test, the delegation line, the learning gate. Each maps to an engagement goal and a hook formula.
- **4 structural hook formulas (F17-F20)** that shape a post's logic: controlled A/B anecdote, false-binary dissolve, anecdote-meets-evidence bridge, diverging-curves close.
- **A founders-edition content plan** (Conviction / Building in public / The math / Proof) in the Content Planner.

Just tell the Post Writer you are a founder, or ask the Content Planner for a "founder plan," and the skills reach for these first.

## Community skills

Standalone skills built by other people on this bundle's conventions (same voice rules, same approval-card flow, same `Not for X (use Y)` disambiguation). They live in their authors' repos, so the bundle stays at 40 skills and one read/write pipeline. Install them next to this bundle the same way.

- [linkedin-outreach](https://github.com/smfardeen7/linkedin-skills/tree/add-linkedin-outreach-skill/skills/linkedin-outreach) by [@smfardeen7](https://github.com/smfardeen7) - drafts 300-character connection-request notes (10 scenario templates) and post-accept follow-up sequences with day offsets and stop rules. Draft-only: LinkedIn has no invite or DM API, you paste and send.

Built one? Open a PR that adds a single line here.

## Optional: read LinkedIn data with Apify

Four of the skills (Comment Drafter, Reply Handler, Hook Extractor, Engagement Monitor) can read post bodies, comment threads, your own recent comments, and the people who liked or commented on any post. Without an Apify token they fall back to asking you to paste the relevant text. With one, they fetch automatically.

[Apify](https://console.apify.com/sign-up) free tier ships with $5/month of credit, which goes a long way at $1-$5 per 1,000 results. The skills use four no-cookies actors:

| Use case | Actor | Cost |
|---|---|---|
| Post body by URL | `supreme_coder/linkedin-post` | $1 / 1,000 |
| Comments + replies on a post | `apimaestro/linkedin-post-comments-replies-engagements-scraper-no-cookies` | $5 / 1,000 |
| Your own recent comments | `apimaestro/linkedin-profile-comments` | $5 / 1,000 |
| Likers + commenters on any post | `scraping_solutions/linkedin-posts-engagers-likers-and-commenters-no-cookies` | $5 / 1,000 |

Setup: drop `APIFY_TOKEN=apify_api_...` into your `.env`. The thin client at `lib/apify_client.py` exposes `fetch_post`, `fetch_post_comments`, `fetch_user_recent_comments`, and `fetch_post_engagers`.

A typical creator running daily comment ops + a weekly engager-analytics sweep stays under $2/month, well inside the free tier.

## Optional: auto-post with Publora

By default, skills draft content for you to copy-paste into LinkedIn. If you want Claude Code or Codex to publish directly to your LinkedIn (and optionally to X, Threads, Instagram), connect Publora. It takes about 2 minutes.

### What is Publora?

[Publora](https://publora.com) is a publishing API that handles LinkedIn's quirks (3 different URL formats, reaction type mismatches, thread flattening bugs). The free tier gives you 15 posts/month.

Publora also ships [official MCP skills](https://github.com/publora/skills) (`npx skills add publora/skills`): one skill per platform, covering the publish side only. This bundle is the layer above them, adding the reading, the writing craft and the approval flow.

### Setup (2 minutes)

Before or after any of it, one command tells you where you stand:

```bash
python3 scripts/selftest.py          # install, accounts, tests, and which skills work right now
python3 scripts/selftest.py --fresh  # clone to a temp dir and check a genuinely clean install
```

It reports each of Apify, Publora and Pixfaro separately, using free endpoints that verify a key without doing any work, and it names what is missing rather than only that something is. Skills that need a layer you have not connected still work, by drafting for you to paste, and the report says which ones those are.

### Two ways to connect, pick either

**A connector, if you are on claude.ai or Claude Code.** Publora and Pixfaro both publish one. Authorize it once in your connector settings and the skills use it: no key on disk, no `.env`, nothing to rotate. Publora's connector also carries `post_stats` and `profile_stats`, which the REST path below does not have.

**An API key, if you are anywhere else** — a plain terminal, CI, a script, or you would rather the credential lived in a file you control. That is the seven steps below.

They are not exclusive and neither is second-class. One caveat worth knowing: `scripts/check_config.py` and `scripts/selftest.py` read `.env` and the shell, so a connector is invisible to them. If they say "manual" while your posts are going out, the connector is doing the work and nothing is wrong.


**Step 1.** Sign up at https://app.publora.com/signup (free)

**Step 2.** Connect LinkedIn: click **Channels** in the left sidebar, then **Add Channel**, pick **LinkedIn**, authorize.

**Step 3.** Find your Platform ID: go to **Channels**, click your LinkedIn account. The ID looks like `linkedin-ABC123DEF`. Copy the whole thing including `linkedin-`.

**Step 4.** Get your API key: click **Settings** (gear icon, bottom-left), then **API**, then **Create Key**. Copy the `sk_...` string.

**Step 5.** Create a file called `.env` in the linkedin-manager folder:

```
PUBLORA_API_KEY=sk_paste_your_key_here
LINKEDIN_PLATFORM_ID=linkedin-paste_your_id_here
```

If you cloned the repo, you can copy the template instead:

```bash
cp .env.example .env
```

Then open `.env` and replace the placeholders with your real values.

**Step 6.** Install two small Python packages:

```bash
pip install requests python-dotenv
```

**Step 7.** Test it. Ask Claude Code or Codex:

> "Schedule a test LinkedIn post via Publora 24 hours from now: 'testing the API connection — will cancel in dashboard'."

If Publora returns a scheduled-post ID, you're set. Cancel the post in the Publora dashboard before the scheduled time. If you get HTTP 401, your API key is wrong. If you get HTTP 400 about a missing platformId, your `LINKEDIN_PLATFORM_ID` isn't set. See [Troubleshooting](#troubleshooting).

## Optional: generate illustrations with Pixfaro

Posts with a visual get more dwell time. The Post Writer can generate an illustration for a draft (a feed image, a carousel slide, or a quote-card of your hook) and attach it automatically when publishing. Without a key it drafts the image prompt and asks you to generate it yourself, so nothing breaks.

[Pixfaro](https://pixfaro.com) is a single image API over multiple models (from `flux-schnell` at $0.004 to `gpt-5-image`). It composites your handle, brand color, or logo onto the image as a **pixel-exact overlay**, so a cheap base model still renders crisp text on a quote-card or thumbnail. Pull those brand fields from your [Voice & Brand Profile](references/voice-profile.md) (section 6) and every asset stays on-brand.

Setup: sign up at [api.pixfaro.com/signup](https://api.pixfaro.com/signup?ref=linkedin-skills), create a key (name it `linkedin`, scope **Generate**), and put `PIXFARO_TOKEN=pf_live_...` in `.env` **at the root of the `linkedin-manager` folder** (next to this README; keys are shown once). Then `python3 scripts/check_config.py` calls Pixfaro's `GET /v1/key` and prints the key's name and scope when it is right. The thin client at `lib/pixfaro_client.py` and the wrappers `lib.illustrate(prompt, kind=...)` / `lib.refine(image_id, instruction)` return a hosted URL that flows straight into `lib.publish(..., media_urls=[url])`. `refine` edits a prior image by its id (cheaper than regenerating); results carry `cost`, `balance_after`, and a `premium` flag so the skills never quietly spend on a pricey model.

For **text-led visuals** (a quote-card of your hook), the skills skip the image model entirely and use Pixfaro's design templates: `lib.quote_card("<hook>", handle="@you", style="brand")` typesets the card server-side (`POST /v1/renders`), so the line is crisp at any length — same hosted-URL flow. `lib.available_templates()` lists templates and live prices. A brand logo can be uploaded once with `lib.brand_logo("logo.png")` (full-scope key); the returned `logo_id` goes into Voice & Brand Profile §6 and every overlay from then on stamps the real mark.

## Voice rules

Every skill follows these rules automatically:

1. Em dashes capped at about 1 per 100 words. The character stopped being a tell in 2026; the density is.
2. Capitalize names. Always. Lowercase reads as disrespectful.
3. No AI vocabulary: "leverage", "fundamentally", "streamline", "harness", "delve", "unlock", "foster".
4. Specific numbers beat adjectives. "$14,200" beats "significant savings".
5. One sharp insight per comment beats three vague ones.
6. 200-350 chars for comments, 900-1,300 chars for posts.

## Troubleshooting

| Problem | Fix |
|---|---|
| Skills don't activate when I ask about LinkedIn | Make sure you installed via the Skills panel, `/plugin install`, or `codex plugin add`. Try starting a new conversation. |
| "Publora API key not provided" | Your `.env` file is missing or in the wrong folder. It should be in the `linkedin-manager/` root. |
| "401 Unauthorized" from Publora | Your API key expired. Go to Publora Settings > API > Create a new key. |
| Image skills keep saying "No Pixfaro key set" although you added one | The key was not loaded: `.env` must be at the `linkedin-manager/` root and `python-dotenv` installed. `python3 scripts/check_config.py` now says exactly which — and, with a key, whether Pixfaro accepts it (`GET /v1/key`). |
| "401" from Pixfaro | The key was copied short or revoked. Keys are shown once — mint a new one in the Pixfaro dashboard and paste the whole `pf_live_...` string. |
| "404 on comment/post" | Your `LINKEDIN_PLATFORM_ID` is wrong. Go to Publora Channels and copy the full `linkedin-...` string. |
| "400 reactionType" error | Known Publora quirk. The skills handle this automatically. If you're calling the API manually, use PRAISE (not CELEBRATE), INTEREST (not INSIGHTFUL). |
| `pip install` fails | Use a virtual environment: `python -m venv venv && source venv/bin/activate && pip install requests python-dotenv` |

## Cross-cutting references

- [`references/industry-benchmarks.md`](references/industry-benchmarks.md) — engagement rates, time-per-post, reach multipliers across industries
- [`references/engagement-metrics-taxonomy.md`](references/engagement-metrics-taxonomy.md) — what to measure at post / account / team / business level

---

<details>
<summary><b>For developers: runtime compatibility, URL parsing, and internals</b></summary>

## Runtime compatibility

```
linkedin-manager/
├── skills/          ← SKILL.md frontmatter; native to Claude Code and Codex, others read as markdown
├── .codex-marketplace/ ← generated nested Codex package (run scripts/sync_codex_marketplace.py)
├── lib/             ← pure Python, works in any agent runtime
├── references/      ← pure markdown, works anywhere
└── scripts/         ← pure Python CLI, works anywhere
```

| Runtime | Auto-discovers skills? | Setup |
|---|---|---|
| **Claude Code** (CLI, Desktop, Web, IDE) | Yes | Install via plugin or clone. Skills activate on matching prompts. |
| **Codex CLI** | Yes | Install via `codex plugin marketplace add CodesbyFebin/linkedin-manager` and `codex plugin add linkedin-manager@linkedin-manager`. |
| **Anthropic Managed Agents** (`/v1/agents`) | Yes | Pass skill files in the agent context. |
| **OpenClaw** | Manual | Mount the repo, add system prompt pointing to `skills/*/SKILL.md`. |
| **Cursor / Cline / Aider** | Manual | Read `SKILL.md` files as prompt context; import `lib/` as Python. |
| **Manus** | No | Upload `references/` as knowledge base. Call Publora API directly. |
| **LangChain / AutoGen** | No | Use `lib/` as a package; feed `references/` as prompt context. |

### OpenClaw quickstart

```bash
git clone git@github.com:CodesbyFebin/linkedin-manager.git

# Add to OpenClaw system prompt:
# "You have LinkedIn marketing skills in ./linkedin-manager/.
#  Read the relevant skills/*/SKILL.md before any LinkedIn task.
#  Use lib/url_parser.py for URL parsing,
#      lib/apify_client.py for reading posts / comments / engagers,
#      lib/publora_client.py for publishing."
```

### Generic Python agent quickstart

```python
import sys; sys.path.insert(0, "path/to/linkedin-manager")
from lib import parse_linkedin_url, PubloraClient, ApifyClient

parsed = parse_linkedin_url("https://www.linkedin.com/posts/slug-activity-7448808898326654978-iW20")
print(parsed["post_urn"])  # urn:li:activity:7448808898326654978

# Read side (Apify)
apify = ApifyClient()  # reads APIFY_TOKEN from env
post = apify.fetch_post(post_url="https://www.linkedin.com/posts/...")
engagers = apify.fetch_post_engagers(post_url="https://www.linkedin.com/posts/...", max_items=50)

# Write side (Publora)
client = PubloraClient()  # reads PUBLORA_API_KEY from env
client.create_comment(post_urn=parsed["post_urn"], message="draft", platform_id="linkedin-xxx")

# Image side (Pixfaro) — optional, reads PIXFARO_TOKEN from env
from lib import illustrate
img = illustrate("Minimal flat-vector lighthouse, calm blue palette", kind="wide")
# img["url"] -> pass to publish(..., media_urls=[img["url"]])
```

## URL handling

LinkedIn has three post URN types. The `lib/url_parser.py` handles all of them:

| URL fragment | URN |
|---|---|
| `/posts/slug-activity-7448...` | `urn:li:activity:7448...` |
| `/posts/slug-share-7449...` | `urn:li:share:7449...` |
| `/feed/update/urn:li:ugcPost:7447...` | `urn:li:ugcPost:7447...` |

Comment URLs include a `commentUrn` query param. The parser extracts both `post_urn` and `comment_id`.

## Thread flattening

LinkedIn flattens reply threads to 2 levels. When replying to a reply, `parentComment` must point to the top-level comment URN, not the reply's URN. The `linkedin-reply-handler` skill handles this correctly.

## Testing the parser

```bash
python lib/url_parser.py "https://www.linkedin.com/posts/<author-handle>_activity-<id>"
```

</details>

## References

- [Publora API docs](https://docs.publora.com) — endpoint reference for the publishing layer
- [Apify console](https://console.apify.com) — manage actors, tokens, and usage for the read layer
- [360Brew paper](https://arxiv.org/abs/2501.16450) — LinkedIn's ranking foundation model
- [AuthoredUp 2026 reach data](https://authoredup.com/) — format-level reach benchmarks

## Who builds this

Maintained by [CodesbyFebin](https://github.com/CodesbyFebin). Systems that prove what happened.

We call that layer **content engineering**. Writing collapsed to the price of a chat subscription. What stayed valuable is everything below it: pulling every post your market wrote this week, keeping a live list of the people who matter, engaging on it daily with judgment in the loop, and catching the risky drafts before the platform does.

On LinkedIn specifically, that is the whole job. We are engineers of LinkedIn growth, not a ghostwriting agency.

This repo is the thin top layer of that stack, open-sourced. The engine underneath is what we build for clients.

## License

MIT. Powered by [Publora](https://publora.com).

## Related open-source skill bundles

Part of a family of AI social-media marketing skill bundles for Claude Code and Codex:

- **linkedin-skills - LinkedIn (this repo)**

Also: [Anthropic Skills repo](https://github.com/anthropics/skills), the `awesome-claude-skills` directory.

## Maintainer checks and publishing

`python3 scripts/build_catalog.py` regenerates the linked `SKILLS.md`, `skills.json`, `llms.txt`, and the static `/docs` catalog from parsed YAML. CI rejects stale catalogs and stale Codex packages. Run `python3 scripts/sync_codex_marketplace.py` after editing packaged sources.

Enable GitHub Pages in Settings → Pages using branch `main` and folder `/docs`. The catalog includes its own social card, machine summary, JSON catalog, and sitemap. Committing these files does not enable Pages or configure the repository social preview. Upload `assets/social-preview.png` in the repository social preview settings.

The scheduler defaults to `Asia/Kolkata`. Preview with `python3 scripts/schedule_post.py --file draft.txt --dry-run`; choose another IANA zone with `--timezone`. A live run prompts before scheduling, and answering `yes` writes the approval record it then uses.

### The approval boundary

Approval is enforced in code, not left to the agent's good behaviour:

- `python3 scripts/approve.py request --kind post --file draft.txt --account <platform_id>` renders the exact payload and asks you to type the first 8 characters of its SHA-256. Only then is a single-use approval record written, bound to that text, account, schedule and target, expiring after 15 minutes.
- `lib.publish(..., approval_id=<apr_...>)` verifies that record against the action it is about to send, consumes it, and records the dispatch **before** the provider call. Without a valid `approval_id` it raises `ApprovalRequired` and sends nothing. The Publora client methods (`create_post`, `create_comment`, `create_reaction`, `create_reshare`) refuse to run without the authorization object that `publish` passes down.
- `--approved` on its own is refused: an assertion is not an approval record.
- The same exact action is never sent twice. A dispatch whose outcome is unknown (timeout, 5xx, a crashed worker) is recorded as `unknown` and blocks a resend until you reconcile it against the provider.
- Every state change appends to a hash-chained ledger in `testing/approvals.db` (gitignored). `python3 scripts/verify_ledger.py` recomputes the chain without importing `lib`, and `python3 scripts/approve.py receipt <dispatch-id>` prints a receipt tying a dispatch to its ledger entry (Ed25519-signed when `cryptography` is installed).

The manual tier sends nothing anywhere, so it needs no approval: it only formats the copy-paste block. The typed confirmation stops unapproved, accidental and prompt-injected publishing; it is not a defence against a host that is already fully compromised.

### Studio, MCP server and the rest of 2.0

| Command | What it does |
|---|---|
| `python3 scripts/studio_server.py` | Serves the offline-first Studio PWA (`studio/`) on localhost with a fresh export: pending approvals, dispatches, drafts stored in IndexedDB, passphrase-encrypted draft export, and the ledger hash chain re-verified in the browser |
| `python3 scripts/export_studio.py` | Writes `studio/data.json` (gitignored) from the approval store |
| `python3 scripts/mcp_server.py` | MCP server over STDIO, or Streamable HTTP with `--http 127.0.0.1:8765`: `ledger_verify`, `approvals_list`, `dispatch_status`, `approval_prepare`, `publish`, `draft_gate`, `github_evidence`, `reconcile_list`, `weekly_report`. It cannot create an approval: `publish` refuses without an `approval_id` a human made |
| `python3 scripts/reconcile.py` | Lists dispatches with an unknown outcome and records your accepted/failed decision against the provider |
| `python3 scripts/weekly_report.py [--days 7]` | Publishing report from the local approval store (approvals, deliveries, routine, ledger) |
| `python3 scripts/github_evidence.py --repo owner/name [--post]` | Measured GitHub evidence (commits, releases, stars, merged PRs - each with its API endpoint) and a draft post that states only those figures |
| `python3 scripts/release_check.py` | Runs the release gates and writes `docs/release-evidence.json` |

The Studio and the MCP server read the same store as `scripts/approve.py`; nothing in them can send a post without an approval record.

Publora POST requests are sent once. If a timeout or server error leaves the outcome uncertain, inspect account state before retrying to avoid duplicate posts or comments. This does not provide exactly-once delivery.
