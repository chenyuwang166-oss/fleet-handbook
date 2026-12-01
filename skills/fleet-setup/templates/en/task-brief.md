Members invoked by a command skip startup steps in the project instructions and read the files they need within the brief's Boundaries. Read root AGENTS.md and fleet/principles.md first; work from the project root.

# Task brief: 〔待定：Task name〕

- Assigned to: 〔待定：Role, and the model provider assigned to it in the roster〕
- Reasoning level: 〔待定：The tool's level name, such as high; write “Tool default” if the tool offers no choice. Default to high; a review uses at least the writer's level; give a one-sentence reason for any lower level〕
- Human approval: 〔待定：For the first brief, or a step below that the human decides, write who replied “Go ahead” and on what date; write “Awaiting approval” until then. Don't assign or start work on a brief awaiting approval, including work you would do yourself〕

## Purpose

〔待定：Goal served and why this work matters now〕

## Current state

〔待定：Known facts and project-relative material paths; distinguish Observed, Inferred, and Guessed〕

## Work required

〔待定：Delivery files, dependencies, acceptance and return criteria, handback time or stopping condition; give a goal and keep procedural constraints few〕

## Boundaries

〔待定：Permitted read and write locations. For spending, account credentials, external releases, and irreversible deletion, state existing authorization or the decision required from a human. For other matters, explain risks and consequences〕

## Handback

Save the deliverable on its own at the path specified in the brief. Save the notes in a separate Markdown file. Use the delivery filename with `-notes.md` in place of its extension. Start the notes with Complete, Incomplete, or Blocked. Give evidence locations, unfinished work, the next step, and any comments on the brief. Label each judgment Observed, Inferred, or Guessed.

If the tool can save only the entire response in one file, write the deliverable first, then put `## Notes` on its own line and include the status and notes there. On receipt, the project manager moves the text below that heading into the notes file, removes the entire notes section from the delivery file, and checks that only the deliverable remains. Then 〔待定：Review role〕 checks the source materials and deliverable against the acceptance criteria. Authors do not accept their own work.

Use the notes file to flag problems with this brief or suggest another approach. If you believe the brief should not be followed, explain why there. You may decline the task.

Write a separate review report for each task. Record the actual review date, the overall conclusion and all the checks in one results table. Keep every required change in that table, including any without a category. Trace each claim about an environment, platform, version, number (what was counted, whether duplicates were removed and which table it came from) or who owns something to the original materials, and list each claim in the review report with the file and line it came from. If you cannot find a source, mark it “Unsourced claim”, fail the item and return it to the author to fix. Count a paraphrase as sourced only when the cited line states the same fact. If that line is weaker, broader, or about something else, mark the claim “Unsourced claim”. If two searches find no source for a claim, mark it “Unsourced claim” and move on to the next claim instead of searching again. Use the example format below with this task’s date, checks and results. Enter one issue category per row, copying its short name from the opportunity log. Label both passing and failing checks whenever the category applies and was actually checked. Leave the category blank for checks that were skipped or did not apply.

```markdown
Review date: YYYY-MM-DD
Conclusion: Failed

| Check | Issue category | Result |
| --- | --- | --- |
| Delivery contains only the finished work | Notes in delivery | Passed |
| Evidence labels match the source | Evidence mislabeled | Failed |
| The test log lists every platform named in the deliverable | Unsourced claim | Failed |
```
