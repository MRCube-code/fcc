---
name: free-model-tiers
description: How the Haiku, Sonnet, Opus and Fable entries map to groups of free models, how fallback works, and how to change a group. Use when asked about model choice, limits, fallback, or editing MODEL_* settings.
---

# Free model tiers

Claude Code's `/model` shows Haiku, Sonnet, Opus and Fable. The gateway maps each to
its own comma-separated group in `.env`:

- `MODEL_HAIKU`: fastest, lighter models
- `MODEL_SONNET`: average
- `MODEL_OPUS`: stronger, not the fastest
- `MODEL_FABLE`: strongest, slowest
- `MODEL`: default and last resort

If the first model of a group is rate limited, refuses the request size or is down
before it starts answering, the gateway tries the next one in the same group, then
`MODEL`. `AUTO_SWITCH=false` turns that off. Choosing a `claude-fcc/provider/model`
entry in `/model` uses that model first, with the same fallback.

Rules to keep:
- Group ranking is a judgement from size and speed, not a benchmark.
- Only models that are free to use belong in a group. A catalogue listing is not proof;
  check the provider's own pricing page. `FREE_MODELS_ONLY=true` refuses the rest.
- Groq's free plan allows 8k tokens a minute, so Groq requests are shrunk
  (`LEAN_PROVIDERS`); keep Groq models last in a group.
- Some free endpoints log prompts (NVIDIA's does). Keep private code away from them.
- After editing `.env`, restart the gateway. Read only the `MODEL*` lines
  (`grep '^MODEL' .env`); `.env` also holds API keys, never print it.
