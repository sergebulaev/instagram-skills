---
name: instagram-marketing
description: "Plan, draft, audit, and publish content for Instagram. Use when the user wants to write a caption with a first-125-char hook, plan a slide-by-slide carousel, reverse-engineer the hook from a viral Reel or carousel, size hashtags the 2026 way, remove AI tells from a caption, or plan a week of Reels and carousels. Instagram requires media on every post, so the skills write the caption and the user supplies the image or video; posts publish via the Publora API draft, upload, schedule flow."
---

# Instagram Marketing Skills

A bundle of 9 focused skills for Instagram content ops in 2026. Each skill
drafts, waits for your approval, and only then publishes the image or video
you supply through the
[Publora API](https://publora.com/?utm_source=github&utm_medium=skill&utm_campaign=instagram-skills);
with no key it hands back a copy-paste caption for the Instagram app.

This file describes the bundle for catalogs and for agents that load a whole
repo as one skill. The skills do not depend on it: each `skills/*/SKILL.md`
reads the rules it runs on from `references/` itself.

## When to use this bundle

- **Writing a caption** (hook in the first 125 chars, body, CTA) -> use `ig-caption-writer`
- **Planning a carousel** slide by slide (hook slide to payoff slide) -> use `ig-carousel-planner`
- **Reverse-engineering the hook** from a viral Reel or carousel -> use `ig-hook-extractor`
- **Sizing hashtags** (the 3-5 niche/mid/broad reality, not 30) -> use `ig-hashtag-strategist`
- **Removing AI tells from a caption, or auditing it before posting** -> use `ig-humanizer` (rewrite plus `--mode audit`, which folds in the post-audit sub-tool)
- **Checking a draft against your own rules, building those rules, or learning from what you changed before posting** -> use `ig-humanizer` with `--mode judge`, `--mode rubric-setup` or `--mode learn`
- **Planning a week** of Reels, carousels, and stories -> use `ig-content-planner`
- **Adapting cross-platform content** (a LinkedIn post, blog, YouTube script, or X thread) into a native Instagram carousel or caption -> use `ig-repurposer`
- **Auditing and rewriting the profile** (photo, NAME field, bio, link, highlights, first-9 grid, pinned posts) -> use `ig-profile-optimizer`
- **Reading your niche and profile stats from real data** (scan a hashtag for what is working, pull follower/post stats for you or a competitor) -> use `ig-audience-insights`

## Where the rules live

| File | Holds |
|---|---|
| `references/voice-rules.md` | the voice rules every draft follows |
| `references/operating-rules.md` | the approval flow, how to run `lib/`, the media flow, URL shapes, known gotchas |
| `references/memory.md` | where your Voice Profile, rules (**rubric.md**) and approved posts live, so an update never wipes them; which rule wins |
| `references/source-grounding.md` | `[MY TAKE]` for opinions you did not give, quotes word for word |
| `references/hook-formulas.md`, `references/algorithm-heuristics.md`, `references/hashtag-strategy.md`, `references/media-workflow.md` | the research and flows the skills draw on |

## Setup

Nothing is required: with no keys every skill works in draft-only mode. A
`PUBLORA_API_KEY` and `INSTAGRAM_PLATFORM_ID` in `.env` turn on publishing and
scheduling (Business or Creator account), `APIFY_TOKEN` turns on reading
hashtags and profile stats, and `INSTAGRAM_SKILLS_CUSTOM_POSTER` points the
skills at your own poster instead. Details: `README.md` and `.env.example`.
