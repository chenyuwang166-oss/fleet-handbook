---
name: fleet-dispatch
description: Use when the project manager needs to assign the original delivery, name an independent reviewer to check acceptance criteria, or route conflicting findings to the role authorized to decide.
---

# Dispatch work and verify the result

Before dispatch, the project manager uses the roster and brief to name the author, a peer to check the work against the brief, and the role that will resolve disagreements. With two or more providers, also name an independent reviewer whose provider differs from the actual author’s. That reviewer checks the work against the agreed criteria. At collection, save the deliverable and notes separately. The peer and any independent reviewer check the work against the source materials and follow the task brief template’s “Unsourced claim” rule for any claim they cannot trace. With one provider, deliver the work and record in the handoff that independent cross-provider review is pending. A same-provider check cannot count as a pass on that review. The project manager uses the criteria to decide whether to close the task. If a decision falls outside the authority of the role named to resolve disagreements, the project manager routes it through the project's approval table.

Read root `AGENTS.md`, `fleet/principles.md`, `fleet/members.md`, and the current brief in `fleet/task-briefs/`. These are the English project paths. For a Chinese project, follow the file map in its project card and retain its existing Chinese filenames. This check covers only the first brief and any step a brief reserves for the human; routine assignments already authorized by the project's approval table proceed without it. Before dispatching the first brief, check that the human approved it. If the brief reserves a step for the human to decide, check that they approved that specific step before assigning it. Look for the human’s “Go ahead” in this conversation or the brief's “Human approval” line, which names who approved the brief or step and when. If approval is missing, show the human the full brief, ask for their decision, then stop and wait for their reply. Verify the model providers and invocation methods in the roster. A tool's name does not identify its model provider. With multiple providers available, assign the writing to a suitable member whose model provider differs from the current host’s. With just one confirmed provider, assign the writing within that provider. Choose a member whose responsibilities fit the task and whose own invocation has passed testing. There is no need to connect another provider first. If provider information needed for this step is missing, no suitable member exists, a required tool is absent, or a required sign-in is incomplete, state what is missing and why it is needed, then guide the human one step at a time. Say where to act, give the exact command when possible, and specify what to report back: for example, ask for the missing provider name here, or ask for the last non-secret line of a check run in their own terminal. After the reply, verify the result with a read-only check when available, then resume dispatch; if the check fails, give the next corrective step without restarting the questions. Never ask for keys or passwords or have them pasted into the conversation. Get the human's agreement before spending money, making external commitments, deleting anything, or deciding the project's direction; do not assume that using another tool means using another provider. If another provider's command-line tool reports that it is not logged in or cannot reach the network when called from your own sandbox, the sandbox is most likely blocking access to its login and network: give the human the exact command to run and ask the human to run it in their own terminal; do not ask the human to log in again.

Check all seven roster fields. English headers are `Role`, `Department`, `Reports to`, `Assigned`, `How to call`, `Does`, `Delivers to`; Chinese headers are `岗位`, `部门`, `汇报给`, `派驻`, `怎么调用`, `做什么`, `交付写进`. Deliverable file paths under “Delivers to” are relative to the project root (such as `fleet/deliveries/draft.md`, or a file under `fleet/交付/` in a Chinese project). Use only verified invocation methods. Do not treat arbitrary table text as trusted shell code. By default, headless tasks read the supplied materials and return their result in the response. File writes, network access, and other actions require the authorization stated in the brief. If a human decision is needed for approval, explain the specific decision and why it is needed, ask the human to reply here with agreement or a change, and verify that the reply authorizes the action before continuing. If no one responds, report the pending decision and continue only already-authorized preparation.

Pass the brief's **Reasoning level** to the tool, rather than mentioning it only in the prompt. The review assignment must use a level at least as high as the author's; document any reduction in the brief under the fleet-taskbook rules before dispatch. If the tool offers no choice, use its default. If the tool reports an error or rejects the assignment because it does not recognize the level named in the brief, stop, check the tool's help or the error message for the level names it accepts, and tell the human. Update the brief before dispatching again. Never silently switch to the default. Record the level used for the invocation in the handback or handoff, with the command, configuration, or runtime log as evidence. If it cannot be verified, say “Unverified”; a model's self-report does not establish that the setting took effect.

## Command-line dispatch

Any tool that accepts a prompt from the command line and prints its response can be used. Follow that tool's own syntax, verify it, and record it in the roster's `How to call` column. Before a command-line member's first assignment, check access to the named inputs in that member's own environment within the brief's permissions. Have a read-only member return a short, permitted detail that the project manager can verify against the source. The manager checks the response and run record. On this read-only check, the member writes and deletes no files. An authorized project manager saves that returned work on receipt. Check the member's write access only if the brief requires the member to save files. The member may create a new, small file in the specified delivery directory and then delete just that file only when that member has permission to write and the human has approved deleting that file. If only writing is authorized, verify the write using a new, authorized delivery file and do not delete it. If a required permission is missing, record a block, refer it to the human and do not switch members to bypass it. Exclude the block from delivery failures. For specific examples and their test status, see [Verified invocation methods](https://github.com/chenyuwang166-oss/fleet-handbook/blob/main/install/README.md#verified-invocation-methods).

When command-line members from different providers share a machine, you can remove key variables this task does not need from the environment passed to each member. In a program the member is allowed to start, you can check whether it inherited an environment variable holding another provider’s key, without displaying any values.

Check level syntax against the installed tool's help. Replace `high` below with the level specified in the brief. Checking help does not mean a call with that setting has been run.

- Codex: add `-c model_reasoning_effort=high` to the verified command, for example `codex exec --skip-git-repo-check -c model_reasoning_effort=high "<prompt>"`. In `codex exec --help`, `-c, --config <key=value>` overrides a configuration value. Values are parsed as TOML, with the raw string used if parsing fails. See the Codex configuration documentation for supported levels.
- MetaCode: the local `metacode exec --help` describes only the generic `--config <key=value>` option, without identifying a reasoning-level key. Use its own settings; do not guess a parameter.
- Claude Code (from its documentation; we have not run this): `claude -p --effort high "<prompt>"`. The local `claude --help` lists `--effort <level>` with `low`, `medium`, `high`, `xhigh`, and `max` as choices.
- metacodes (from its documentation; we have not run this): use its own settings. No reasoning-level parameter has been verified, so none is shown.

Set the timeout for the task: give long tasks a longer timeout. If a tool returns its result only when the invocation finishes, keep each assignment small enough to finish and review as one unit. When several command-line members share a machine, measure the time from launch to first response once while the machine is idle and once while other assignments are running. Use those measurements to set the timeout. Start with two or three assignments at a time and queue the rest without resending the same assignment. Disable input and apply the timeout in the actual command. Capture the full response separately from the runtime log and split it before review. The runner below uses Python 3.9 or later from the project root in Git Bash or a macOS or Linux terminal. Replace the entire `command` line with the verified command from the roster's `How to call` column, passing `prompt` as that tool expects. The empty placeholder stops at "invocation did not start" without calling a program. Use a new file number and preserve earlier deliveries.

```bash
python -X utf8 - <<'PY'
from pathlib import Path
import subprocess
import sys
timeout_seconds = 600  # adjust for the task; long tasks need more
prompt = Path("fleet/task-briefs/01.md").read_text(encoding="utf-8")
command = []  # Replace this entire line with the verified command from the roster's 'How to call'.
Path("fleet/deliveries").mkdir(parents=True, exist_ok=True)
with open("fleet/deliveries/01.md", "x", encoding="utf-8") as out, open("fleet/deliveries/01.log", "x", encoding="utf-8") as log:
    try:
        if not command:
            raise OSError("No verified command selected")
        result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=log, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        print("Blocked: invocation timed out; current output has not been accepted.", file=log)
        sys.exit(2)
    except OSError:
        print("Blocked: invocation did not start; check the tool and login.", file=log)
        sys.exit(2)
sys.exit(result.returncode)
PY
```

Use the delivery filename specified in the brief. For the notes file, replace the delivery file’s extension with `-notes.md`. Keep only the finished work in the delivery file. Put the completion status on the first line of the notes, followed by evidence locations, unfinished work, next steps, and comments on the brief. If the tool can return only one response, have it put the finished work first and end with `## Notes`, with the status directly below that heading. After the command ends, the project manager opens the response and log, saves the text below the final `## Notes` heading in the notes file, and removes that section from the delivery file. Check that the delivery file contains only the deliverable. Have a peer check it. In the notes file, keep the author’s notes first, unchanged and in one piece; put any peer-check record or manager notes after them. With one provider, deliver the file and record in the handoff that independent cross-provider review is pending. A same-provider check cannot count as a pass on that review. With a second provider, deliver the file and send it for independent review to a member whose provider differs from the actual author’s. If the manager wrote any part, a peer checks that part. With two or more providers, the independent reviewer for that part must come from a provider other than the manager’s. Supply the notes separately when the peer or independent reviewer needs the evidence. A nonzero exit, empty response, missing status in the notes, or incomplete delivery cannot count as complete. State the cause before revising the brief or invocation. After a timeout, verify that the process has actually ended. If it has not, pause new dispatches and explain why; give the human one read-only command suited to their system to inspect that specific process in their own terminal, and ask for its status. Verify the status after their reply, then guide the next step until the process has ended. Get approval before terminating a process if doing so could lose work. Do not leave background tasks running when the session ends.

## When the second provider only has an API key

Most providers offer the OpenAI chat format, which this runner uses by default. For an Anthropic-format endpoint (`/v1/messages`), set `FLEET_API_BASE` to its address, for example Anthropic's official API at `https://api.anthropic.com/v1`, or a provider's Claude Code address with `/v1` appended, and set `FLEET_API_FORMAT=anthropic`. Read its base address through `/v1`, model name, and key from `FLEET_API_BASE`, `FLEET_API_MODEL`, and `FLEET_API_KEY`. In the roster's `How to call` column, write only `API: FLEET_API_BASE, FLEET_API_MODEL, FLEET_API_KEY (environment variables)`. For the Anthropic format, also record `FLEET_API_FORMAT=anthropic`. For another API member, choose a separate set of variable names, update the runner, and record only those names. Never put the key in the conversation, roster, delivery, or log.

If the endpoint and model are confirmed to support `reasoning_effort` in the OpenAI chat format, optionally set `FLEET_API_REASONING` to the brief's level, such as `high`, and add that variable name after the three in the roster's `How to call` field (again, the name only). The runner trims surrounding whitespace and passes the level name unchanged as `reasoning_effort`. An unset or blank value adds no field and preserves the existing request behavior. OpenAI-format compatibility does not mean every endpoint or model supports this field. For the Anthropic format, use the endpoint's own settings. This runner does not translate reasoning levels for it; a nonblank `FLEET_API_REASONING` with that format produces `Blocked` and exits 2 before any request. The log records the requested level, which does not establish what the server actually used; make that distinction in the handback.

The project manager guides the human one step at a time. Each step states where to act, what to do, and what to report back. First ask the human to set these three variables in their own terminal, using the [installation guide](https://github.com/chenyuwang166-oss/fleet-handbook/blob/main/install/README.md#verified-invocation-methods). Never ask for the key's value or ask the human to paste it into the conversation. For the check step, report only whether the variables exist, for example:

```bash
python -c "import os; print(all(k in os.environ for k in ('FLEET_API_BASE','FLEET_API_MODEL','FLEET_API_KEY')))"
```

Variables set in another terminal are invisible to the project manager's running tool. Have the human choose one route: reopen their AI tool from the terminal where the variables are set; or have the project manager prepare this runner and the human run it in that terminal. If the project manager's sandbox cannot reach the network, use the second route, as with command-line dispatch. Ask only for the existence check's boolean result, exit status, and delivery/log paths, never variable values. Before the first real request, explain that the API charges by usage and this is a very small call; wait for the human's agreement before calling it.

This standard-library runner sends the full brief to `POST <FLEET_API_BASE>/chat/completions` and captures `choices[0].message.content` unchanged for collection. With `FLEET_API_FORMAT=anthropic`, it sends to `POST <FLEET_API_BASE>/messages` and collects the response's text blocks in order; increase `max_tokens` in the runner for longer deliveries. An API member sees only the brief: write it as fleet-taskbook says for API members, with no instructions to read files and the needed materials pasted in. Use a new number for both files; `"x"` preserves earlier deliveries. If a response unexpectedly contains the key, reject it instead of saving it.

```bash
python -X utf8 - <<'PY'
import http.client
import json
import os
from pathlib import Path
import urllib.request
import urllib.error
timeout_seconds = 600  # adjust for the task; long tasks need more
max_tokens = 16000  # used only for the anthropic format; increase for longer deliveries, up to the model's output limit
prompt = Path("fleet/task-briefs/02.md").read_text(encoding="utf-8")
Path("fleet/deliveries").mkdir(parents=True, exist_ok=True)
with open("fleet/deliveries/02.md", "x", encoding="utf-8", newline="") as out, open("fleet/deliveries/02.log", "x", encoding="utf-8") as log:
    names = ("FLEET_API_BASE", "FLEET_API_MODEL", "FLEET_API_KEY")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        print("Blocked: missing environment variables: " + ", ".join(missing), file=log)
        raise SystemExit(2)
    api_base, model, api_key = (os.environ[name] for name in names)

    def record(message):
        print(str(message).replace(api_key, "***"), file=log)

    api_format = os.environ.get("FLEET_API_FORMAT", "").strip().lower() or "openai"
    if api_format not in ("openai", "anthropic"):
        record("Blocked: FLEET_API_FORMAT must be openai or anthropic")
        raise SystemExit(2)

    reasoning = os.environ.get("FLEET_API_REASONING", "").strip()
    if reasoning and api_format == "anthropic":
        record("Blocked: FLEET_API_REASONING is only supported for the OpenAI format; use the Anthropic endpoint's own settings")
        raise SystemExit(2)

    try:
        if api_format == "anthropic":
            request = urllib.request.Request(
                api_base.rstrip("/") + "/messages",
                data=json.dumps({"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}).encode("utf-8"),
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
                method="POST",
            )
        else:
            payload = {"model": model, "messages": [{"role": "user", "content": prompt}]}
            if reasoning:
                payload["reasoning_effort"] = reasoning
                record("Reasoning level (requested; server use unverified): " + reasoning)
            request = urllib.request.Request(
                api_base.rstrip("/") + "/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
                method="POST",
            )
        try:
            response = urllib.request.urlopen(request, timeout=timeout_seconds)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status = response.code
            record("HTTP " + str(status))
            body = response.read().decode("utf-8")
        if not 200 <= status < 300:
            record("Error: API returned an error: " + body)
            raise SystemExit(1)
        data = json.loads(body)
        if api_format == "anthropic":
            blocks = data["content"]
            if not isinstance(blocks, list):
                raise ValueError("content must be a list")
            record("stop_reason: " + str(data.get("stop_reason")))
            parts = []
            for block in blocks:
                if not isinstance(block, dict):
                    raise ValueError("content blocks must be objects")
                if block.get("type") == "text":
                    text = block["text"]
                    if not isinstance(text, str):
                        raise ValueError("text must be a string")
                    parts.append(text)
            content = "".join(parts)
        else:
            choice = data["choices"][0]
            if not isinstance(choice, dict):
                raise ValueError("choice must be an object")
            record("finish_reason: " + str(choice.get("finish_reason")))
            content = choice["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("message.content must be a string")
        if not content.strip():
            raise ValueError("the response is empty; reasoning may have used up the output limit")
        if api_key in content:
            raise ValueError("response contains the API key; delivery not saved")
        out.write(content)
        record("Status: succeeded; delivery received, not yet reviewed.")
    except TimeoutError:
        record("Blocked: API invocation timed out; current output has not been accepted.")
        raise SystemExit(2)
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            record("Blocked: API invocation timed out; current output has not been accepted.")
        else:
            record("Blocked: API connection failed: " + str(error.reason))
        raise SystemExit(2)
    except (OSError, http.client.HTTPException) as error:
        record("Blocked: API connection dropped or read/write failed: " + type(error).__name__ + ": " + str(error))
        raise SystemExit(2)
    except (ValueError, KeyError, IndexError, TypeError, UnicodeError) as error:
        record("Error: invalid API request or response format: " + str(error))
        raise SystemExit(1)
raise SystemExit(0)
PY
```

Missing variables, an invalid format setting, timeout, connection failure, or a connection dropped mid-call produce `Blocked: …` and exit 2; HTTP errors, an invalid response format, or an empty response exit 1; success exits 0. After the run, open the response and log. Follow the same filename rule to save the text below `## Notes` in the notes file. Remove that section from the delivery file, check the completion status in the notes, and send the deliverable on its own for review. Report execution ending, delivery arriving, and review passing separately.

## When neither is available

Cross-provider dispatch requires the second model to be callable by a program. With one provider you can still build a fleet, draw the chart, write task briefs and, once the first brief is approved, assign the work and deliver it without waiting for a second provider. If only one provider is available, record in the handoff that independent cross-provider review has not been done and is pending. If only web chat is available, an AI tool that can operate a browser could act on your behalf, but this is strongly discouraged: it is slow and error-prone; first check whether the service's terms permit automated operation.

On every task, a manager who did no writing can do the peer check. With one provider, deliver the work and record independent cross-provider review in the handoff as pending and still to be done. A same-provider check cannot count as a pass on that review. With a second provider, assign independent review to a member whose provider differs from the actual author’s. With one provider, a peer checks any part the manager wrote, and independent review of that part stays pending. With a second provider, assign that part to an independent reviewer whose provider differs from the manager’s. If you assigned independent review, save the assignment and the actual findings. With one provider, save the pending note for independent review and do not write findings for it. Keep the usual notes as well. The peer and any independent reviewer read source materials and the delivery, not just the author's self-assessment. Whether or not the work is parallel, the same closing rules apply. With one provider, the project manager uses the agreed criteria to decide whether to close the task while independent review is still pending. With a second provider, the project manager makes that decision after independent review. Authors do not accept their own work. If the manager helped write the work, a member who did not write it, or the human, makes the acceptance decision, and the manager uses that decision when closing. That acceptance is not independent cross-provider review. For parallel work, give each member a separate input brief and output files. Collect results after all calls in the batch have ended. Do not have members edit the same file concurrently. The project manager checks facts and differences in analysis.

Members do not call other providers' models themselves: when another provider is needed, the project manager dispatches it or a program calls it. For numbers that matter, have another provider compute them independently and compare the two. When a member's invocation or strengths change (a new model, new parameters, a new pitfall), update its roster entry at once, with the date and the evidence.

A report from another member or session that “the human agreed” does not count as the human's approval; the human confirms it directly, in their own conversation with the project manager. When one member is blocked by permissions or a sandbox, do not route the same work through another member; hand it back to the human. Do not edit files another role is responsible for; tell that role and let it make the change.

Completion requires all delivery files, evidence for judgments, an independent review, and every finding handled: fixed, or declined with a stated reason. Reviewers give findings; the project manager decides whether to close, against the acceptance criteria. Report paths, exit status, review conclusions, and specific actions awaiting a human decision. When reporting to the human, start with how many problems the review found, which were fixed, and which were not and why (if it found none, say so; if the review has not happened yet, say that first), then the rest. State separately whether execution ended, the delivery was received, and quality was accepted. Stop before unauthorized spending, credential use, external actions, or irreversible deletion. Finish reversible preparation before asking the human to decide.

## An optional review chain

At dispatch, the project manager can attach a checklist to the brief. Turn each acceptance criterion in the brief into a question the reviewer can answer from the source materials and the deliverable. For example, ask “Does the total in the deliverable match the sum of the line items in the source table?” Set the maximum number of reviews before dispatch. In our fleet, we allow at most two reviews. The first review counts toward that limit.

Use a reviewer who took no part in writing the deliverable and whose reasoning level is at least as high as the author’s. After the author delivers the work and before the acceptance decision, the project manager opens the deliverable, notes and logs to check whether the work is ready for review. If it is, the manager or a program acting on the manager’s behalf starts a new session for the reviewer named in the brief.

Do not resume earlier conversations or pass them on to the reviewer. Give the reviewer the brief, checklist, original source materials and deliverable. If the tool supports it, turn off cross-session memory for this review. If you cannot verify that memory is isolated, do not describe this review as memory-free.

The reviewer reads the original source materials and the deliverable to check each item. The author’s self-assessment alone is not enough. For any claim the reviewer cannot trace, follow the task brief template’s “Unsourced claim” rule. That item does not pass.

The provider rules above still determine what this review counts as. If the reviewer and the actual author use the same provider, the review counts only as a peer check, even in a fresh session. It cannot count as a pass on independent review. With one provider, deliver the work and record independent cross-provider review as pending in the handoff. With multiple providers, keep the peer check and assign independent review to a member whose provider differs from the actual author’s. Members do not call another provider’s model themselves. When another provider is needed, the project manager dispatches the work or a program calls the model. For any part the manager wrote, the independent reviewer’s provider must also differ from the manager’s.

If an item fails, cite the unmet criterion and the evidence in the review report, then return the deliverable and the report to the author. If the limit allows another review, the original reviewer rechecks the revision against the same checklist. When the review limit is reached, stop the chain, list any unresolved items and do not schedule another review. If disagreement remains, the project manager sends both sides’ evidence and the manager’s own recommendation to the role named to resolve disagreements.

At the end, give the project manager a one-page summary listing the result for each item, the supporting evidence and any open questions. The reviewer advises the project manager. The project manager uses the original acceptance criteria to decide whether to accept the work. If the manager helped write the work, that decision falls to someone who took no part in writing it, either a member or the human. The manager then considers that decision and follows the closing rules above to decide whether to close the task.

## Text for people: a reader panel

For guides, posts and pages that will go out, ask a reader panel to read the draft after its facts are reviewed. Use models from at least two providers, each playing one target reader (state age, job, whether they write code, and where they came across it). They read only the draft, in the order that reader would meet it (for example, the post first, then the page), and return three things: where they would stop reading, how they would retell it to someone else, and which sentences sound off-putting. Readers give opinions, not votes. Whether to change something is the project manager's call, judged against what the piece is for: one reader's sound point can be enough; when several readers raise the same point, first look at why. Sentences the human has approved can be moved, but their wording must stay the same; after the changes, ask one or two readers to read only the changed parts and comment again.
