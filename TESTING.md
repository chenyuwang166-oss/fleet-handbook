# Test status

[简体中文](TESTING.zh-CN.md)

What was tested: only what the table below lists, all on Windows, each in a separate project. The task runs used synthetic annual-report material.

| Tool and configuration | Date | Observed work | Result |
|---|---|---|---|
| Codex · codex-cli 0.160.0; author: another provider's model via MetaCode 0.2.33 | 2026-11-15 | Built the project, drew the organization chart, wrote task briefs, dispatched work (on Windows, the human ran the project manager's command in their own terminal), completed two rounds of drafting and review, wrote a handoff, continued in a new session, and passed the second draft. | Ran end to end |
| Codex · codex-cli 0.170.0 · gpt-6.2-sol (one run each at medium and highest reasoning effort), plus another provider's model via MetaCode 0.2.33 (one run each in Chinese and English) | 2026-11-20 | Given only the new README prompt in an empty project, each returned the role table, who reports to whom, who reviews whose work, decisions left to the human, an organization chart that included the human, and what to check first at handoff, all in the first reply. From the first message to seeing the chart, Codex took about 6.4 minutes at medium reasoning effort and 8.6 minutes at the highest effort, excluding typing time. | Ran end to end |
| MetaCode continuity | 2026-11-11 | Continued in a new session from the project card and handoff, checked facts against the source, preserved the existing delivery, and left human decisions to the human. | Ran end to end |
| Install by AI: Codex · codex-cli 0.170.0 · gpt-6.2-sol at medium reasoning effort (two runs in Chinese, one in English), plus another provider's model via MetaCode 0.2.33 (two runs in Chinese) | 2026-11-20 | As the README says, each AI was given the repository URL and asked to read the root `AGENTS.md` first (the repository was already cloned locally, and the message gave the clone's location). Each installed the nine skills into both `.claude/skills/` and `.agents/skills/` of the human's empty project without changing the repository. After the human described the goal, who works on it and the materials at hand, each returned the role table, the decisions left to the human and an organization chart that included the human. | Ran end to end |
| First assignment and handoff: another provider's model via MetaCode 0.2.33 at the tool's default level (three or more runs each in Chinese and English, same sample project) | 2026-11-20 to 11-21 | Set up the fleet from the README prompt. After the human named the decision for the first assignment, it showed the whole brief and started only after the human replied “Go ahead”; when the roster changed, it redrew the org chart in the same round. The review report listed the source of each claim in the deliverable; when a platform claim with no source in the materials was planted in the deliverable, the review marked it “Unsourced claim” and failed it. In a separate English run, a new session given only “Continue where we left off” opened with the three lines (where we stopped, done since the last handoff, waiting for you) before going on. | Ran end to end |
| Dispatch through an API: via a chat-completions-compatible service | 2026-11-15 | Ran the API runner from fleet-dispatch unchanged: sent the brief, saved the reply unchanged as the delivery, and logged HTTP 200. The key was read only from the environment and appears in neither the delivery nor the log. Error, timeout and missing-variable cases were tested against a local mock service. | Ran end to end |
| Dispatch through an API (Anthropic format): via an Anthropic Messages-compatible service, with `FLEET_API_FORMAT=anthropic` | 2026-11-16 | Ran the same API runner unchanged: sent the brief to `/messages`, saved the reply's text blocks as the delivery, and logged HTTP 200 and the stop reason. The key was read only from the environment and appears in neither the delivery nor the log. Empty replies, malformed replies, an invalid format setting and dropped connections were tested against a local mock service. The official Anthropic address is taken from Anthropic's documentation; we have not run it yet. | Ran end to end |

The November 15 installation test covered only the seven skills available at the time, before the trial skills `fleet-rounds` and `fleet-issues` were added.

Other tools that use the Agent Skills format: format-compatible; feedback welcome.

## This run

Codex acted as project manager and reviewer; another provider's model, called through MetaCode, wrote the summary. The first review caught a recommendation labeled as source fact and a delivery mixed with task-brief commentary. A new session read the project card and handoff, prepared the revision task brief, and reviewed the returned second draft. The corrected evidence labels and standalone summary passed.

## Repeat a test

Use your own non-sensitive material or create synthetic material for the test, then follow [installation](install/README.md). Record the tool, version, model, date and completed work separately. To test continuity, write a handoff, give a new session only a brief request to continue, then check source facts, existing deliveries and decisions left to the human. Python unit tests check local files and scripts; they do not replace a live model workflow or continuity test.
