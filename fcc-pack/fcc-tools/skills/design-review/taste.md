# Recording the user's taste

When the user says they like or dislike a colour, font or look, save it in the project as
`taste.md` (a few lines: "likes: ...", "dislikes: ..."). Read it at the start of any UI work.
Only record what the user actually said.

## Starting `.claude/design.json`

Copy this into the project, then replace the values with the palette and fonts chosen for it.
Without this file the design check is off.

```json
{
  "tokens_file": "src/tokens.css",
  "fonts": ["Your display font", "Your body font"],
  "allow_hex": ["#000000", "#ffffff"],
  "contrast": [["--text", "--bg"], ["--muted", "--bg"]],
  "min_contrast": 4.5
}
```

The tokens file must declare the colours as 3 or 6 digit hex custom properties, for example
`--bg: #f4f1ea;`, so the contrast check can read them. Fonts listed here are the only first-choice
fonts allowed in `font-family`; generic fallbacks (sans-serif, system-ui) and `var(...)` are fine.
Turn the design check off by deleting the file.
