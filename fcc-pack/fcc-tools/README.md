# fcc-tools

Toolkit for the free-claude-code gateway (free models in Claude Code, running on a phone
under Termux or on a laptop). It adds:

- `/fcc-tools:quota`: today's requests and tokens per free model, and what is left.
- `/fcc-tools:models-health`: test which configured free models answer right now.
- Skills: `free-model-tiers` (Haiku/Sonnet/Opus/Fable groups and fallback),
  `new-project` (a safe folder for projects and parallel agents), `termux-helper`
  (paths, file copying and restarts on the phone).
- Four agents for `/multi-agents`: backend-builder, frontend-builder, test-engineer
  and integration-reviewer.

Install from a local folder: `claude plugin marketplace add ~/free-claude-code/fcc-pack`
then `claude plugin install fcc-tools@fcc-local`.
