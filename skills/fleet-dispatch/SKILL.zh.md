---
name: fleet-dispatch
description: 项目经理需要指定谁交原件、谁按验收条件独审，或把有分歧的审核意见交给有决定权的岗位时使用。
---

# 派活并验收

派单前，项目经理按名册和任务书指定作者、按任务书核对成品的同伴和裁定分歧的岗位。有第二家时，另指定与实际作者厂商不同的成员，对照约定的验收条件独审成品。收稿时把成品和说明分开存。无论是同伴核对还是独审，都要对照原始材料核查成品，找不到出处的说法按任务书模板里的“无出处”一项处理。只有一家时，照常交件，在交接中写明跨厂商独审未做、列为待办。同厂核对不能报独审通过。项目经理按验收条件决定是否收口。若分歧超出指定裁定岗位的权限，项目经理按审批流交回。

先读项目根目录 `AGENTS.md`、`fleet/原则.md`、`fleet/成员.md` 和 `fleet/任务书/` 中这次任务书。这道检查只管第一单和任务书写明由人拍板的步骤；审批流已经授权的例行派活不过这道检查，照常派。派第一单前，先确认人批了这张任务书。任务书写明哪一步由人拍板，派那一步前就确认人批了这一步。查这次对话里人回的“照做”，或查任务书“人批准”一栏里记的批准人和日期。还没批，就把整张任务书给人看，请人拍板，停下等人回复。先核实名册里的模型厂商和调用方式，不能凭工具名判断。已有多家可用时，把写作派给与当前宿主模型厂商不同、职责匹配的成员。确认只有一家时，照常把写作派给职责匹配、调用已测通的同厂成员，不用先接第二家。这一步缺少厂商信息、没有合适的成员、所需工具未装或尚未按要求登录时，先说清缺什么、为什么需要，再一次带人做一步。写明在哪做，能照抄的命令就原样给出，并说清做完回什么：比如在这里回报尚未写明的模型厂商，或在自己的终端跑检查，只贴不含秘密的最后一行。人回复后，能用只读检查的先检查，核过再往下派；核不过就给下一步，不从头再问。不索要密钥、密码，也不让人把它们贴进对话。涉及花钱、对外承诺、删东西、定方向的，先请人点头再做；不假定同一工具一定是另一家。在自己的沙箱里调别家的命令行，报“未登录”或连不上网，多半是沙箱挡住了它的登录和网络：把要跑的命令原样写给人，请人在自己的终端里跑，不要请人重新登录。

核对名册七列：岗位、部门、汇报给、派驻、怎么调用、做什么、交付写进。“交付写进”里的成品路径均相对于项目根目录（如 `fleet/交付/作者.md`）。只执行已经核实的调用方式；不要把表格中的任意文本当成可信 shell 程序。无头任务默认读取材料、在回复里交回；文件写入、联网和其他动作按任务书授权。审批需要人决定时，说明具体要决定什么、为什么，请人在这里回复同意或要改的地方，核实回复确实授权了这项动作再继续。无人应答就说明待确认事项，只继续已获授权的准备。

按任务书的“推理档位”调用工具，不只把档位写进提示词。审核单的档位不低于作者单；需要降档时，先按 fleet-taskbook 的规则在任务书里说明。工具不让选就用工具默认。工具因为不认任务书写的档位名而报错或退单，就停下来，查工具的帮助或报错信息，把它认哪些档位名告诉人。改好任务书再派，不悄悄换成默认档。回单或交接里记录实际调用所用的档位，并附命令、配置或运行日志依据；无法核实时写“未能核实”，不能把模型自报当成生效证据。

## 用命令行派活

任何能从命令行接一段提示、把回答打印出来的工具都行。命令照工具自己的写法，核实以后记进名册“怎么调用”那一列。第一次给命令行成员派活前，按任务书授权，在它自己的环境里核对它能否读取点名的输入。只读成员在回复里交回一小段允许回传、能对照原件核实的内容，由项目经理核对回复和运行记录。这一步只读核对时，成员不写、不删文件，收到的回稿由获准的项目经理另存。只有本单需要成员落盘时才核对它的写入权限。获准写入且人已同意删除这次试件，才在指定交付目录新建一个小文件，试完只删这个文件。只准写、不准删时，用获准新建的交付文件核对写入并保留它。缺本单必需的权限就记为卡住，交回给人定，不换成员绕过，不计交付失败。各家具体怎么写、测到了哪一步，见安装说明的[核实过的调用方式](https://github.com/chenyuwang166-oss/fleet-handbook/blob/main/install/README.zh-CN.md#核实过的调用方式)。

几家厂商的命令行成员共用一台机器时，可以从传给每位成员的环境里去掉这单用不上的密钥变量。还可以在成员获准启动的程序里，核对是否多带了存放别家密钥的环境变量，只看有无，不显示值。

档位写法按本机帮助核对，下面的 `high` 换成任务书指定的档位；查过帮助不等于已经实跑过带档位的调用。

- Codex：在核实过的命令上加 `-c model_reasoning_effort=high`，比如 `codex exec --skip-git-repo-check -c model_reasoning_effort=high "<prompt>"`。`codex exec --help` 的 `-c, --config <key=value>` 用于覆盖配置值；值按 TOML 解析，解析失败时按原字符串处理。支持哪些档位见 Codex 的配置文档。
- MetaCode：本机 `metacode exec --help` 只说明通用的 `--config <key=value>`，没有说明推理档位键；按它自己的设置，不猜参数。
- Claude Code（照文档、我们没跑过）：`claude -p --effort high "<prompt>"`。本机 `claude --help` 列出了 `--effort <level>`；可选值为 `low`、`medium`、`high`、`xhigh`、`max`。
- metacodes（照文档、我们没跑过）：按它自己的设置；未核实档位参数，不写参数示例。

按任务定超时：长任务放长；结果只在跑完时一次给出的工具，一单要小到能一次跑完、一次审完。同一台机器上同时跑几个命令行成员时，先量一下工具从启动到回第一句要多久，机器空闲时和有别的单在跑时各量一次，按实测定超时。先同时跑两三张单，排不上的就等，不要把同一单重发。生成实际命令时关闭输入、设置超时，将整段回复与运行日志分开暂存，拆稿后再交审。以下在项目根目录用 Git Bash 或 macOS、Linux 终端运行，需要 Python 3.9 以上。把 `command` 整行换成名册“怎么调用”里核实过的命令，按工具要求传入 `prompt`。空占位没有换就会停在“调用未启动”那一支，不会调用程序。文件名使用新编号，保留旧交付。

```bash
python -X utf8 - <<'PY'
from pathlib import Path
import subprocess
import sys
timeout_seconds = 600  # 按任务调整，长任务放长
prompt = Path("fleet/任务书/01.md").read_text(encoding="utf-8")
command = []  # 整行换成名册“怎么调用”里核实过的命令。
Path("fleet/交付").mkdir(parents=True, exist_ok=True)
with open("fleet/交付/01.md", "x", encoding="utf-8") as out, open("fleet/交付/01.log", "x", encoding="utf-8") as log:
    try:
        if not command:
            raise OSError("尚未选择核实过的命令")
        result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=log, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        print("卡在哪：调用超时；当前输出未经验收。", file=log)
        sys.exit(2)
    except OSError:
        print("卡在哪：调用未启动，请核对工具与登录。", file=log)
        sys.exit(2)
sys.exit(result.returncode)
PY
```

成品文件名按任务书来。说明文件沿用成品文件名，把扩展名换成 `-说明.md`。成品文件只放成品，完成状态写在说明首行，证据位置、没做的、下一步和对任务书的意见也放在说明里。工具只能整段回复时，要求先交成品，末尾另起 `## 说明`，标题下一行写完成状态。命令结束后，项目经理打开回复和日志，把末尾 `## 说明` 标题下的正文另存到说明文件，从成品文件移除整个说明节，核对文件里只剩成品，再请同伴核对。说明文件里，作者的说明原样放在最前、连成一段，不改不拆；同伴核对记录和经理的话都写在其后。只有一家时，照常交件，在交接中写明跨厂商独审未做、列为待办。同厂核对不能报独审通过。有第二家时，照常交件，并把成品交给与实际作者厂商不同的成员独审。经理写了其中一部分的，这部分由同伴核对；有第二家时，这部分的独审成员须与经理所用模型厂商不同。需要核对依据时另附说明。非零退出、回复为空、说明缺少完成状态或交付不全，都不能算完成。写清原因再修任务书或调用。超时后先核对进程确已结束；未结束就暂停派新任务并说明原因，给人一条适合其系统的只读命令，请人在自己的终端检查这个进程，只回报进程状态。人回复后先核对状态，再带人做下一步，直到进程确已结束；终止进程可能丢工作时，先请人同意。不要在会话结束时遗留后台任务。

## 第二家只有接口密钥

多数厂商都提供 OpenAI 格式的对话接口，下面的片段默认发这种。只给 Anthropic 格式（`/v1/messages`）的：`FLEET_API_BASE` 填它的地址，比如 Anthropic 官方的 `https://api.anthropic.com/v1`；厂商另给 Claude Code 用的地址，后面加上 `/v1` 再填；同时设 `FLEET_API_FORMAT=anthropic`。从 `FLEET_API_BASE` 读接口地址（到 `/v1` 这一级），从 `FLEET_API_MODEL` 读模型名，从 `FLEET_API_KEY` 读密钥。名册“怎么调用”只写“接口：FLEET_API_BASE、FLEET_API_MODEL、FLEET_API_KEY（环境变量）”。Anthropic 格式的，再写“FLEET_API_FORMAT=anthropic”。接第二个接口成员时，换一组变量名、同步修改运行片段，名册也只记名字。密钥不贴进对话，不写进名册、交付和日志。

接口和模型已确认支持 OpenAI 对话格式的 `reasoning_effort` 时，可选设 `FLEET_API_REASONING` 为任务书指定的档位（如 `high`），并在名册“怎么调用”那三个变量后面再记这个变量名（同样只记名字）。片段只去掉值两端的空白，按原档位名传入 `reasoning_effort`；不设或留空时不传，请求行为与原来相同。OpenAI 格式不代表每个接口或模型都支持这个字段。Anthropic 格式按接口自己的设置；这段代码不替它换算档位，若同时设了非空的 `FLEET_API_REASONING`，就在发请求前报 `Blocked`、退出 2。日志记录的是请求的档位，不能据此确认服务端实际采用；回单照实注明。

设变量时，项目经理一次只带人做一步，每步写明在哪做、做什么、做完回它什么。先请人在自己的终端设这三个变量，写法见[安装说明](https://github.com/chenyuwang166-oss/fleet-handbook/blob/main/install/README.zh-CN.md#核实过的调用方式)。不让人把密钥贴进对话，也不问密钥的值。到了核对这一步，只检查变量在不在，例如：

```bash
python -c "import os; print(all(k in os.environ for k in ('FLEET_API_BASE','FLEET_API_MODEL','FLEET_API_KEY')))"
```

人在另一个终端里设的变量，项目经理所在的工具看不见。请人选一条：在设好变量的那个终端里重新打开 AI 工具；或者项目经理把运行片段写好，人在自己设好变量的终端里跑。项目经理所在的沙箱连不了网时，走后一条，和命令行那段一致。只请人回报变量检查的布尔结果、退出状态和交付、日志路径，不回报变量值。第一次真调之前，告诉人：接口按用量收费，这一下是很小的一次调用；人点头再调。

下面只用 Python 标准库，把任务书全文发到 `POST <FLEET_API_BASE>/chat/completions`，原样暂存 `choices[0].message.content`。设了 `FLEET_API_FORMAT=anthropic` 时发到 `POST <FLEET_API_BASE>/messages`，把回答里的文字块按顺序拼成一份回稿；交付长时调大片段里的 `max_tokens`。接口成员只看得到任务书全文：照 fleet-taskbook 写，不写“先读某文件”，要用的材料原文写进任务书。两个文件都换新编号，用 `"x"` 打开，保留旧交付。若回答意外带回密钥，就拒绝保存。

```bash
python -X utf8 - <<'PY'
import http.client
import json
import os
from pathlib import Path
import urllib.request
import urllib.error
timeout_seconds = 600  # 按任务调整，长任务放长
max_tokens = 16000  # 只用于 anthropic 格式；交付长就调大，别超过模型的输出上限
prompt = Path("fleet/任务书/02.md").read_text(encoding="utf-8")
Path("fleet/交付").mkdir(parents=True, exist_ok=True)
with open("fleet/交付/02.md", "x", encoding="utf-8", newline="") as out, open("fleet/交付/02.log", "x", encoding="utf-8") as log:
    names = ("FLEET_API_BASE", "FLEET_API_MODEL", "FLEET_API_KEY")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        print("Blocked: 缺少环境变量：" + ", ".join(missing), file=log)
        raise SystemExit(2)
    api_base, model, api_key = (os.environ[name] for name in names)

    def record(message):
        print(str(message).replace(api_key, "***"), file=log)

    api_format = os.environ.get("FLEET_API_FORMAT", "").strip().lower() or "openai"
    if api_format not in ("openai", "anthropic"):
        record("Blocked: FLEET_API_FORMAT 只能是 openai 或 anthropic")
        raise SystemExit(2)

    reasoning = os.environ.get("FLEET_API_REASONING", "").strip()
    if reasoning and api_format == "anthropic":
        record("Blocked: FLEET_API_REASONING 只用于 OpenAI 格式；Anthropic 格式请按接口自己的设置")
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
                record("推理档位（请求值，服务端采用情况未核实）：" + reasoning)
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
            record("错误：接口返回错误：" + body)
            raise SystemExit(1)
        data = json.loads(body)
        if api_format == "anthropic":
            blocks = data["content"]
            if not isinstance(blocks, list):
                raise ValueError("content 必须是列表")
            record("stop_reason: " + str(data.get("stop_reason")))
            parts = []
            for block in blocks:
                if not isinstance(block, dict):
                    raise ValueError("content 块必须是对象")
                if block.get("type") == "text":
                    text = block["text"]
                    if not isinstance(text, str):
                        raise ValueError("text 必须是字符串")
                    parts.append(text)
            content = "".join(parts)
        else:
            choice = data["choices"][0]
            if not isinstance(choice, dict):
                raise ValueError("choice 必须是对象")
            record("finish_reason: " + str(choice.get("finish_reason")))
            content = choice["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("message.content 必须是字符串")
        if not content.strip():
            raise ValueError("回答是空的；可能是思考用完了输出上限")
        if api_key in content:
            raise ValueError("回答含有接口密钥，未保存交付")
        out.write(content)
        record("状态：成功；已收到交付，尚未审核。")
    except TimeoutError:
        record("Blocked: 接口调用超时；当前输出未经验收。")
        raise SystemExit(2)
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            record("Blocked: 接口调用超时；当前输出未经验收。")
        else:
            record("Blocked: 接口连接失败：" + str(error.reason))
        raise SystemExit(2)
    except (OSError, http.client.HTTPException) as error:
        record("Blocked: 接口连接中途断开或读写失败：" + type(error).__name__ + "：" + str(error))
        raise SystemExit(2)
    except (ValueError, KeyError, IndexError, TypeError, UnicodeError) as error:
        record("错误：接口请求或回答格式不对：" + str(error))
        raise SystemExit(1)
raise SystemExit(0)
PY
```

缺变量、格式写错、超时、连不上或连接中途断开时，日志写 `Blocked: …`，退出 2；接口返回错误码、回答格式不对或回答为空，退出 1；成功退出 0。跑完打开回稿和日志，照同一命名规则，把 `## 说明` 标题下的正文另存到说明文件。从成品文件移除整个说明节，核对说明中的完成状态，再把成品单独交审。跑完、收到、审过三件事分开报。

## 两样都没有

跨厂商派活要第二家模型能被程序调到；只有一家时，照旧能搭舰队、画组织图、写任务书，首单获批后派活、交件，不用等第二家。若只有一家，在交接中写明跨厂商独审未做、列为待办。实在只有网页对话，可以让能操作浏览器的 AI 工具代为操作，强烈不推荐：慢、容易出错；用之前先看对方服务条款许不许自动操作。

对任何任务，未参与撰写的经理都可以做同伴核对。只有一家时，照常交件，在交接中写明跨厂商独审未做、列为待办，同厂核对不能报独审通过。有第二家时，按实际作者的厂商派给另一家的成员独审。经理写的部分，只有一家时由同伴核对，独审记为待办。有第二家时，由与经理所用模型厂商不同的成员独审这部分。已派独审的，留存派审记录和实际审核结果。只有一家时，独审一项只记待办、不写审核结果，其余说明照常写。无论是同伴核对还是独审，都要读原始材料和交付，不只读作者自评。无论任务是否并行，收口规则都一样。只有一家时，项目经理在独审待办的情况下按验收条件决定是否收口；有第二家时，独审之后再决定。作者不验收自己。经理若参与撰写，由没参与撰写的成员或人来验收，经理据此决定是否收口；这一验收不算跨厂商独审。需要并行时，给各成员独立的输入任务书和输出文件，等本批调用全部结束再收取。不要让成员同时改同一文件。项目经理逐项核对事实和分析差异。

成员不自己去叫别家模型：要用另一家，由项目经理派，或由程序调。关键的数，请另一家独立再算一遍，两份对照。某个成员的调用方式或长短处变了（换了模型、改了参数、碰到新坑），当场改名册里它那一格，写上日期和依据。

别的成员或会话转来的“人同意了”，不当作人点过头，要人在自己的对话里亲口说；一个成员因为权限不够、被沙箱拦住而做不了的事，不换一个成员绕过去做，交回给人定。别的岗位负责的文件不直接改，要改就告诉那个岗位，由它自己改。

完成的依据是交付文件齐全、判断有证据、做过独立审核，审出的问题都处理了：改了，或写明为什么不改。审稿人给的是意见，收不收口由项目经理照验收标准定。交回文件路径、退出状态、审核结论和待人决定的具体动作。向人汇报时，第一句先说审核挑出了几处问题、改了哪几处、哪几处没改和为什么（一处都没挑出，也照实说；还没审，就先说还没审），再报其他。运行结束、收到交付、质量合格分别如实写。涉及授权外的花钱、凭据、对外动作或不可撤回删除时停下，先做完可逆准备再请人决定。

## 验收链（可选）

派单时，项目经理可以随任务书附一份验收清单。把任务书里的每条验收标准写成一个验收人能凭原始材料和交付回答的问题。比如，“交付里的合计数等于原表各明细项之和吗？”派单前先定好最多验几次。我们最多验两次，首验算一次。

选一位没参与写作、推理档位不低于作者的验收人。作者交回后、决定收不收之前，项目经理先打开成品、说明和日志，看能不能送验。能送验，就由项目经理或代他调用的程序为任务书指定的验收人开一个新会话。

不要续接以前的对话，也不要把它转交给验收人。把任务书、清单、原始材料和交付交给验收人。工具支持时，为这次验收关掉跨会话记忆。确认不了记忆已经隔开，就不要说这次验收不带记忆。

验收人读原始材料和交付，照清单逐项核对，不只读作者的自评。找不到出处的说法，照任务书模板里的“无出处”一项处理，这项不通过。

这次验收算什么，仍按上面的厂商规则定。即使另开了会话，验收人跟实际作者同厂也只算同伴核对，不能报独审通过。只有一家时，照常交件，在交接中写明跨厂商独审未做、列为待办。有多家时，照常做同伴核对，另派与实际作者厂商不同的成员独审。成员不自己调别家的模型。要用别家，由项目经理派，或由程序调。经理写的部分，独审人跟经理也要不同厂。

有一项没过，就在验收报告里写明哪条标准没过、依据在哪，把交付连同报告退给作者。上限还允许再验时，原验收人照原清单复验修订稿。到了验收次数上限就停，列明没解决的项，不再安排复验。仍有分歧时，项目经理把双方的依据和自己的建议交给裁定分歧的岗位。

结束时，交给项目经理一页结论，列明逐项结果、依据和待定的问题。验收人给项目经理意见。项目经理照原来的验收标准决定收不收。经理若参与了写作，就由一位没参与写作的成员或人决定收不收。经理再根据这个决定，按上面的收口规则决定是否收口。

## 给人看的稿子：读者团

要对外发的说明、帖子、页面，事实审过以后，再请读者团读一遍：派两家以上厂商的模型，各扮一位目标读者（写明年纪、职业、会不会写代码、在哪儿看到它），只读稿子本身，照那个人会碰到的顺序读（比如先看到帖子，再点进页面），交回三样：读到哪里想关掉，读完会怎么跟别人转述，哪句口气让人不舒服。读者给的是意见；改不改，由项目经理照稿子的目的定：一家提到、说得在理的也改；几家都提到的，先看为什么。人拍板定下的句子，可以换位置，不改措辞；改完，请一两位读者只读改过的地方，再给一次意见。
