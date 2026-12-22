---
name: ai-track
description: Monthly AI visibility (share-of-voice) tracking for a brand with no API keys: fixed prompt set per client, monthly spot checks of answer engines via web search, a history log and a month-over-month report showing how often the brand is mentioned and its domain cited, and which competitors appear instead. Use when the user asks to track AI visibility, AI share of voice, "is ChatGPT/AI Overviews mentioning us every month", a monthly GEO report, or to turn a GEO audit into a retainer.
argument-hint: "init|check|report <client>"
allowed-tools: Bash(python *), Bash(python3 *), Bash(py *), Read, Write, WebSearch, WebFetch
---

# AI visibility tracking (monthly)

Script: `python "${CLAUDE_PLUGIN_ROOT}/scripts/ai_track.py" --dir <tracking folder> ...` (default folder `ai-visibility-tracking` in the current directory; for the agency keep one fixed folder, e.g. `D:/Clients/ai-visibility-tracking`).

## Set up a client (once)
1. Agree 15 to 25 prompts a real customer would type, unbranded, mixed intent: "best X in <city>", "X vs Y", "how to choose X", "is X worth it". Write them to a file, one per line.
2. `ai_track.py init --client <slug> --brand "Brand" --domain brand.com --competitors "Comp A,Comp B" --prompts prompts.txt`

## Monthly check
1. `ai_track.py prompts --client <slug>` to load the prompt set.
2. For each prompt run WebSearch (and WebFetch a result page when needed). Record what the answer surface shows: is the brand named, is the domain among the cited/linked sources, which competitors appear.
3. Log each one: `ai_track.py log --client <slug> --prompt "..." --engine web-search --mentioned yes|no --cited yes|no --competitors-seen "Comp A" --note "AI Overview shown; cited reddit"`
4. `ai_track.py report --client <slug>` prints the month table and the prompts where the brand is missing, and saves `report-YYYY-MM.md`.

## Report to the client (chat)
- Mention rate and citation rate this month vs last month, with the counts.
- Prompts lost/gained, and the competitors winning them.
- 3 actions for next month, tied to audit findings (citability rewrites, schema, entity work, missing topics from the `content-gap` skill).

Be honest: this is a sampled spot check through web search, not full ChatGPT/Perplexity tracking; answers vary run to run. For deeper tracking the user can self-host elmo (github.com/elmohq/elmo) or use `geo citations` from geo-optimizer-skill with their own Perplexity API key. Never claim a citation without the observed result. No em-dashes.
