---
name: design-review
description: Use when building or changing any visible UI (web page, app screen, landing page, poster in HTML). Picks a deliberate palette and fonts first, then looks at its own screenshots and fixes what is wrong.
---

# Design with a plan, then look at the result

Models drift to the same look. These steps make the choices deliberate and check them by eye.

## 1. Plan before any code (write it in your reply, short)
- Read `.claude/design.json` and `taste.md` in the project if they exist and obey them; they are the
  user's taste and beat anything below.
- Name 4 to 6 colour tokens with hex values and roles: background, text, muted text, one accent,
  optionally a surface and a border. One accent only. Put them in one tokens file (CSS variables)
  and use only the variables everywhere else.
- Name the type roles: one display font, one body font (can be the same family), sizes for 4 steps.
  Pick real fonts that are free (Google Fonts or Fontsource) and load them. Do not leave the
  browser default.
- State the layout idea in one line, and one thing that makes it specific to this project.
- Review the plan against these common defaults and change anything that matches without a reason
  tied to the project: warm cream background with a serif and terracotta accent; near-black with a
  single acid-green or neon accent; a newspaper/broadsheet layout; a row of three identical
  rounded cards with icons; a centred hero with two buttons and a gradient blob; the same font
  (Inter, system sans) for everything.

## 2. Build
Use the tokens file. Raw hex colours in components are a bug (the design check will flag them if
`.claude/design.json` exists). Text on its background needs a contrast ratio of at least 4.5:1.

## 3. Look
Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/shot.py <url or index.html>` and Read both PNGs (390px
phone, 1280px desktop). If you cannot see images (the model says so, or Read returns no image),
say that plainly and rely on the design check and the code instead; do not pretend to have looked.

Check: is the text readable, is there one clear focus per screen, is spacing consistent, does
anything overflow or overlap at 390px, does it look like the plan.

## 4. Fix, at most twice
Fix the real problems you saw, screenshot again, and stop after two rounds. Report what you
changed and what you left. Screenshots live in `.fcc-shots/`; do not commit them.

See `taste.md` in this folder for a starting `.claude/design.json` and how to record the user's taste.
