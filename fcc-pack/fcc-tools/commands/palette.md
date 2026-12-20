---
description: Generate a deliberate colour palette and type scale with checked contrast, then apply it as CSS variables
argument-hint: <brand colour as #hex, or a mood and hue>
---

Brief: $ARGUMENTS

1. Pick a seed colour (the user's brand colour, otherwise choose a hue that fits the subject and say why).
2. Generate tokens: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/palette.py" --seed "#hex" --mode light|dark --scale 1.25`.
   Read the contrast lines and the notes. If a note warns about a common default, change the seed or mode.
3. Put the variables in one tokens file and use only the variables elsewhere. Choose one display font and one body
   font that are free to use (Google Fonts or Fontsource) and load them.
4. To judge any pair of colours: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/palette.py" --check "#fg" "#bg"` (4.5:1 minimum for text).
5. Screenshot the result and look at it before saying it is done (see the design-review skill).
