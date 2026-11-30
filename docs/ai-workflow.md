# How we used AI coding assistants

The challenge asks us to show how we used AI tools to build the app, not only inside it. This file records what we asked coding assistants to do, the context and rules we gave them, and what we checked ourselves.

> **Draft.** Parts of this file are still to be filled in by the people who built each step. Those places are marked **To fill in**. Nothing here should claim more than we can show.

## Tools

| Tool | Used by | For |
|---|---|---|
| Claude Code (in VS Code) | NJ018 | Steps 9 and 11 (see below) |
| **To fill in** | each teammate | the tools used for the other steps |

## How we worked with them

The design documents were written before the code, and they were the brief for every step:

- [steps.md](../steps.md) splits the build into 11 steps, each with tasks, tests and a "done when" check.
- [design.md](design.md), [auth.md](auth.md) and [ai-service.md](ai-service.md) fix the behaviour, the API, the rules, the pricing figures and the security choices.
- [problem.md](problem.md) holds the assumptions (A1 to A14) that the code must follow.

A request to an assistant named the step, and the assistant read these files and the existing code before writing anything. The worked examples in design.md (sections 6 and 7) gave exact figures to test against, so we didn't have to trust the assistant's arithmetic.

### Rules we gave

These come from the steps below, where we know them. **To fill in** for the other steps.

- Follow the docs. Where the docs don't say something, make the smallest choice that fits, write it down where the next person will look (a comment on the API call, the README or design.md), and say so in the summary.
- Don't build what another teammate owns. When step 11 needed step 8 (the customer API, not built yet), we were asked whether to build it too. We chose not to, to avoid clashing with whoever builds it, and to leave a clear contract instead.
- No real data. Documents, people, cars and prices are synthetic (design section 9).
- Secrets stay in `.env`, which is never committed.
- Commits are authored by the team member, without the assistant as co-author.

## What each step asked for

| Step | Who | What we asked | What the assistant produced | What we checked ourselves |
|---|---|---|---|---|
| 1. Project setup | **To fill in** | | | |
| 2. Docker and CI | **To fill in** | | | |
| 3. Models and seed data | **To fill in** | | | |
| 4. Login, sessions, permissions | **To fill in** | | | |
| 5. Pricing and ranking | **To fill in** | | | |
| 6. Validation rules and status | **To fill in** | | | |
| 7. Document extraction | **To fill in** | | | |
| 8. Customer API | **To fill in** | | | |
| 9. Frontend: the five screens | NJ018 | "Build step 9", working from steps.md and the design | The five screens, the result screen, and a sample mode (`VITE_SAMPLE_API=1`) so the screens run before step 8 exists. Because step 8 wasn't built, it wrote down the response shapes the screens expect, in `frontend/src/api.js` | **To fill in.** Checked automatically: lint, build, and the sample mode reproducing every worked figure in design sections 6 and 7. Not yet done: a teammate going through the journey in a browser |
| 10. Assistant | **To fill in** | | | |
| 11. Ops review, evaluation, wrap-up | NJ018 | "Build step 11". Asked to build only the parts that don't need step 8, and to draft the docs with the gaps marked | Ops API with tests, ops login and review screen, `scripts/eval_ai.py`, a `policy_number` and `submitted_quote` on the application for step 8 to reuse, this file, README updates | **To fill in.** Checked automatically: the backend tests and frontend lint and build. Not yet done: the evaluation with a real Groq key, and the ops screen in a browser |

## What we found the assistants got wrong, or we changed

**To fill in.** Examples worth recording: a figure that didn't match the worked example, a security check that was missing, a test that passed for the wrong reason, a choice we overruled.

## What we'd do differently

**To fill in.**
