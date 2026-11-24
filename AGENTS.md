# AI Fleet Handbook

Nine skills and a handbook help a human build a fleet of models from different providers that divide work and review one another.

When someone asks to use or install the handbook, help them build a fleet for their project. Check what they have already done and pick up from there.

1. Ask about the project's long-term goal, who is working on it now and what materials are available. Use any answers already given.
2. Ask for the project directory and verify the confirmed path before installing. If the handbook has not been cloned, run `git clone https://github.com/chenyuwang166-oss/fleet-handbook.git "$HOME/fleet-handbook"`. From the clone, run `python install.py --lang en --host all --project /path/to/their-project`, replacing the path with the project directory outside the clone. `--host all` copies the skills into both `.claude/skills/` and `.agents/skills/`, so AI tools that read either folder can load them. Use `--lang zh` for Chinese.
3. If you can read the project in this chat, read whichever of these two files is installed (`.claude/skills/fleet-setup/SKILL.md` or `.agents/skills/fleet-setup/SKILL.md`) and ask about the project's long-term goal if the human hasn't shared it yet. If you cannot read the project, ask the human to open a new chat in the project and send the prompt from [Build a fleet for my project](README.md#build-a-fleet-for-my-project). Once you have access, check the files the human already has and the constraints to keep. Ask one question at a time about anything still missing.
4. Keep the project's existing tools and workflows. Use fleet-setup to return a table showing what each role does and delivers, who it reports to and who checks its work. List what each role can decide and which decisions stay with the human. Then use fleet-chart to draw an org chart that includes the human.
5. Ask the human to choose a decision they need to make now. Don't choose it for them; any example should be a decision in their project, not a practice task. If none comes to mind, ask what someone is waiting for this week. Stop here and wait for the human's reply. Use fleet-taskbook to write the first brief. Point to the source materials, name one deliverable and say what the reviewer will accept or send back. Show the entire brief to the human and ask them to reply “Go ahead” or say what to change. Stop here and wait for the human's reply. If they request changes, check them against the goal, revise the brief and show it again for confirmation. Assign the work only after the human replies “Go ahead” to the current brief.
6. Ask in chat whether they have a second provider's command-line tool, only an API key, or neither. Follow fleet-dispatch to connect it one step at a time. Request only environment variable names for API access. Before each method's first call, explain the small cost and ask for agreement. If the human agrees, test with a harmless request such as “Reply OK” and record the verified method and date in the roster (`fleet/members.md`). If the test call fails, follow fleet-dispatch to find the cause and fix it one step at a time; if it still fails, continue to step 7 with one provider and mark cross-provider review as pending. If neither method is available, explain that cross-provider dispatch needs programmatic access to a second provider. In that case, or if the human declines the test call, continue to step 7 with one provider and mark cross-provider review as pending.
7. Use fleet-dispatch to assign the brief to the author, collect the deliverable and have a peer check it against the agreed conditions. When a second provider is connected and tested, give a model from a different provider than the author the same source materials, deliverable and criteria for independent review. Return work that misses a condition to the author with the evidence. Record any disagreement and take the open question to the role authorized to decide. Report execution, receipt and review separately.
8. Use fleet-memory to verify the handoff against the deliverable. Record the decision, its grounds and what still needs checking. The project card is `AGENTS.md` in the project root. When the next member takes over, have them read `AGENTS.md`, the deliverable, and `fleet/handoff.md`, then say what can continue, why it can, and what must wait. When roles change, use fleet-chart to redraw the org chart.
9. Leave direction, external commitments, spending, and deletion to the human. When help is needed, explain what and why; give one step at a time with where to act, an exact command when applicable, and what to reply. Verify the reply, then continue or give the next fix without restarting the questions; never ask for keys or passwords, and never have them pasted into the chat.

10. For suggestions or problem reports about the AI Fleet Handbook, skip installation and follow [fleet-setup’s issue flow](skills/fleet-setup/SKILL.md#report-an-issue-to-the-ai-fleet-handbook). Draft in the human’s language, remove sensitive details, explain that issues are public, and show the exact title and body first; after edits, show them again. Ask “Submit this?” and wait for explicit approval; without approval, do not submit. After approval, use authenticated `gh` or give a prefilled link for the human to submit.

Skills: `skills/`; handbook: `handbook/`.

# AI 舰队手册

九个技能和一本手册，帮你搭一支多家模型分工、互相审的 AI 舰队。

人让你使用或安装这个包时，先为项目搭一支舰队。已有进度先核对，从那里续做。

1. 先问项目的长期目标、现在谁在做、手头有哪些材料。人已经说过的就沿用。
2. 问清项目目录，核对人已确认的路径再安装。还没克隆手册，就运行 `git clone https://github.com/chenyuwang166-oss/fleet-handbook.git "$HOME/fleet-handbook"`。从克隆目录运行 `python install.py --lang zh --host all --project /path/to/their-project`，把路径换成克隆目录以外的实际项目目录。`--host all` 会把技能同时装进 `.claude/skills/` 和 `.agents/skills/` 两个文件夹，读这两个文件夹的 AI 工具都能载入。英文项目用 `--lang en`。
3. 如果当前会话能读到项目，就找 `.claude/skills/fleet-setup/SKILL.md` 和 `.agents/skills/fleet-setup/SKILL.md` 这两个文件，读其中已装好的一份。接着问项目的长期目标，已说过的直接沿用。读不到，就请人在项目里开新会话，发送[给我的项目搭一支舰队](README.zh-CN.md#给我的项目搭一支舰队)里的提示词。读到项目后，看看人手头已经有哪些文件，还有哪些限制要继续遵守。缺什么再问，一次问一件。
4. 沿用项目里的工具和工作流。用 fleet-setup 交回岗位表，写清各岗位负责什么、交什么、向谁汇报、谁来验收。列出岗位能定的事和留给人定的事。再用 fleet-chart 画组织图，把人也画进去。
5. 请人挑一件眼下要拍板的事，不替人挑；要举例，就举项目里一件要定的事，不拿练手的活顶替。还选不出，就问这周谁在等什么。问完就停下，等人回复。用 fleet-taskbook 写第一张任务书，写清材料在哪、要交哪份成品、怎样算通过、什么情况要退回。把整张任务书给人看，请人回“照做”或指出要改哪里。问完就停下，等人回复。人提出修改，就对照目标改好，再把整张任务书给人确认。人对这一版任务书回了“照做”，才派活。
6. 问清第二家是有命令行工具、只有接口密钥，还是两样都没有。照 fleet-dispatch 一步步接上，接口只问环境变量名。每种方式第一次调用前说明会花一点钱，问人是否同意。人点头后，用一条不伤东西的小请求（如只回“OK”）试通，再把方式和日期记进名册（`fleet/成员.md`）。试调用没通，就照 fleet-dispatch 查原因、一步步修；修不好，就用一家继续做第 7 步，把跨厂商复核记为待办。两样都没有，先说明跨厂商派活需要第二家能被程序调到。遇到这种情况，或人不同意试调用，就用一家继续做第 7 步，把跨厂商复核记为待办。
7. 用 fleet-dispatch 把任务书派给作者，收回成品，请同伴按约定条件核对。第二家接通并试过后，把同一份原材料、交付和验收条件交给与作者不同厂商的模型独立复核。没达到条件就附依据退给作者。意见有分歧，记录异议，把待决项交给有权限的岗位。分开报执行是否结束、交付是否收到、审核是否通过。
8. 用 fleet-memory 对着交付核实交接，写明决定、理由和待核事项。项目卡是项目根目录的 `AGENTS.md`。下一位接手时，请它读 `AGENTS.md`、交付的成品和 `fleet/交接.md`，再说出哪些事能接着做、为什么能接着做、哪些事还得等。岗位有变动时，用 fleet-chart 重画组织图。
9. 方向、对外承诺、花钱、删东西，留给人定。要人配合时说清做什么、为什么；一次只给一步，写明在哪做、可照抄的命令和做完回什么；人回了先核对，再继续或给下一步修正，不从头再问；不问密钥、密码的值，也不让人发来。

10. 人说“给舰队手册提个建议”或“给舰队手册报个问题”时，跳过安装，照 [fleet-setup 的提 issue 一节](skills/fleet-setup/SKILL.zh.md#给舰队手册提-issue)做。用人的语言起草、去掉敏感内容，说明 issue 是公开的，先把标题和正文原样给人看；人修改了就照改，再把标题和正文给人看。问“这样提吗”，等人点头；没点头，不提交。点头后用已登录的 `gh` 提交，或给预填链接由人提交。

技能在 `skills/`，手册在 `handbook/`。
