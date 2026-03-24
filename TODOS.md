# Sierra — TODOS

## P1 — Phase 2

### Workflow Diff (Behavioral Change Detection)
Run Sierra before and after a code change to show what business logic changed, not what lines changed. Git shows syntax changes; Sierra would show semantic changes. Potential killer feature for code review.
- **Effort:** M (human: ~2 weeks / CC: ~1 day)
- **Depends on:** Validated discovery accuracy (>80% on real repos)
- **Context:** Deferred from CEO review expansion #4. Requires running discovery twice and diffing structured output. Doubles LLM cost per use.

## P2 — Enhancements

### Conversation-first UX (REPL Mode)
Add a REPL mode where `sierra <path>` drops into an interactive conversation about the codebase. User asks questions about workflows, requests generation on the fly.
- **Effort:** S (human: ~1 week / CC: ~4 hours)
- **Depends on:** Working discovery pipeline
- **Context:** Deferred from CEO review expansion #1. More aligned with original "agentic conversational workflow" vision. Build as a REPL loop around existing LLM calls.

### Workflow Health Check
After discovering workflows, flag quality issues: no error handling, untested paths, dead code paths, circular dependencies. A prompt addition, not new engineering.
- **Effort:** XS (human: ~2 days / CC: ~1 hour)
- **Depends on:** Working discovery pipeline
- **Context:** Deferred from CEO review expansion #2.

### Regex Pre-pass for Cost Reduction
Before sending files to the LLM, run a trivial regex pass: count class/function definitions, check import patterns, filter out files with zero business logic signals. ~20 lines of code that cuts token costs ~50%.
- **Effort:** XS (human: ~2 hours / CC: ~15 min)
- **Depends on:** Working discovery pipeline
- **Context:** Flagged by outside voice during CEO review. Not AST — just string matching.

### OpenAI-as-Analyzer Backend
Support using OpenAI (or other LLM providers) for the analysis step, not just generation. Removes the Anthropic API key requirement for users in other ecosystems.
- **Effort:** S (human: ~3 days / CC: ~2 hours)
- **Depends on:** External user feedback requesting it
- **Context:** Flagged by outside voice. Known adoption barrier. Only build if users ask.
