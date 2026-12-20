[English](README.md) | 简体中文

# AI 舰队手册

元任务实验室（MeTask AI Lab）出品。[我们是谁，怎么联系](#我们是谁)

**一个 AI 舰队组织，训出了 JevBench 首期开源权重榜第 2 的决策模型。开源的不止是模型，还有这个组织本身。** 它边做事，边改写自己的分工和规矩，像代码一样迭代。这本手册就是它的源码。

据公开的第三方决策模型评测榜 JevBench，截至 2026 年 12 月 20 日，在其首个评测周期的排名中，这支舰队训出的结构化决策模型在 251 个参与排名的开源权重系统中能力分排第 2¹。[模型卡](https://huggingface.co/MeTask-Rain/MetaDecision-31B-Rain) · [查 JevBench 模型评测页](https://benchmarkheaven.com/jev-models/metadecision-31b-rain)

JevBench 是公开的决策模型评测榜，测的是有明确类型的决定：系统拿到应用当前的状态和一组限定好的判断标准，交回结构化的答案，在支持的情况下还给出概率。开源权重和 API 模型分开排，成本和延迟都在上限内的系统才进能力分排名。

这支舰队各部门的项目经理是 AI；AI 成员背后是六家厂商的模型、五种 harness。

**长出来的组织，胜过画出来的工作流。**

| 已经在用的 | 它擅长什么 | 什么时候值得加一支舰队 |
|---|---|---|
| vibe coding | 描述想要的效果，跑一版原型，再看着结果让 AI 改。规则文件能让约束跟着仓库走。 | 原型做成了长期项目，规矩开始要改：谁能改、改了谁来验，需要固定的岗位。 |
| 工作流（workflow） | 让已知步骤重复运行，按条件分支，需要时等审批，失败后重试或重跑。 | 同一种例外一再出现，要改的是流程本身：谁有权改、改了怎么验，需要定下来。 |
| 子代理（subagent） | 把范围明确的子任务分出去，独立的部分可以并行，结果交回主会话汇总。 | 子任务都交了，衔接的地方没人负责：需要一个常设的岗位来验收。 |
| 多智能体协作（multi-agent collaboration） | 按专长交接任务，让另一名成员评阅产出。例如 LangGraph、CrewAI 都支持持久记忆和人工审批。 | 这一项任务分好的工，下一项还想接着用：岗位、拍板权和改规矩的权，需要留下记录。 |

注：表里的"多智能体协作"，也包括现在常说的蜂群（swarm）。蜂群擅长在一项任务里现场分工；AI 舰队组织把分工往上提了一级：岗位和拍板权留到下一项任务，换了模型，岗位的职责还在。蜂群也是舰队派活的一种方式。

一次性的活，一个人就能验收，也没有下一位接手，用手头的做法就好。这本手册把实验室用过的分工和改规矩的办法公开出来，供你查看、修改，拿自己的项目试。

[给我的项目搭一支舰队](#给我的项目搭一支舰队) ｜ [看舰队怎样改过一次分工](handbook/zh/01-what-is-an-ai-fleet.md#change-duty-role)

## 一群 AI 做完上一轮，谁有权根据结果改变下一轮的分工？

成员可以拿交付和审核意见提议改分工。哪类改动由哪个岗位定，写在项目的[审批流](skills/fleet-setup/templates/zh/审批流.md)里。人定方向，可以随时参与判断，也管对外承诺、花钱和删东西。接手的人可以翻看那一轮的交付、审核意见和[决定记录](skills/fleet-setup/templates/zh/决定.md)（里面写着谁定的、为什么这么定），查清为什么改分工、从哪项任务起按新分工做。

**这是递归自我改进（RSI）吗？** 这里改的是组织怎么分工、怎么定规矩。模型不会自己修改权重。每一处改动都过多级审核：同伴互审，再换一家模型复核。每一处都记下改了什么、依据是什么，留给下一位核对。

先看[给我的项目搭一支舰队](#给我的项目搭一支舰队)，定好岗位和汇报关系，再拿一件眼下要拍板的事派第一单。想先看看自己的团队还缺哪项做法，可以做[九道题自测](https://chenyuwang166-oss.github.io/fleet-handbook/levels/)。

<a name="从项目里的一个决定开始"></a>
## 给我的项目搭一支舰队

手册和技能按 MIT 许可，免费用；AI 工具本身不免费：你自己的工具要付订阅，接上第二家模型以后，它按自家的价格计费，走接口的按用量收费。加不加这笔钱，由你定。

一个 AI 工具就能开始。备好 Python 3.9 或更高版本和 Git，在自己的项目目录里用 Git Bash、PowerShell、macOS 或 Linux 终端运行下面的命令。系统里只有 `python3` 的，把 `python` 换成 `python3`。

```bash
git clone https://github.com/chenyuwang166-oss/fleet-handbook.git "$HOME/fleet-handbook"
python "$HOME/fleet-handbook/install.py" --lang zh --host all --project .
```

手册会下载到主目录。`--host all` 把九个技能装进当前项目的 `.claude/skills/` 和 `.agents/skills/` 两个文件夹，不动项目里别的文件，也不覆盖已有文件。以后给别的项目装，在那个项目里运行 `python "$HOME/fleet-handbook/install.py" --lang zh --host all --project .`。

各种 AI 工具上具体怎么装，见[安装说明](install/README.zh-CN.md)。我们实际测过哪些工具、各测了哪些环节、结果怎样，见[实测记录](TESTING.zh-CN.md)。也可以让 AI 来装。把仓库地址发给它，请它先读仓库根目录的 [`AGENTS.md`](AGENTS.md)。

装好后，在你的项目里新开一个会话，把下面这段话发给你的 AI（这是你对它说的话），方括号里换成自己的内容。它会交回一张岗位表（`fleet/成员.md`）和一张组织图（`fleet/组织图.md`）。你能看到有哪些岗位、谁向谁汇报、谁来验谁的活、哪些事留给你定。它还会把项目说明写进根目录的 `AGENTS.md`，在 `fleet/` 里备好决定记录、交接记录等工作文件，供以后换会话、换模型或换人时接手。

画完图，它会请你挑一件要拍板的事派第一单。派活前，它会问清你用哪些 AI 工具、怎么调用，一次只问一个还没说清的问题，每种调用方式第一次试用前都先征得你同意。

```text
用 fleet-setup 给我的项目搭一支舰队。
我的项目：［一句话说清长期目标］
现在谁在做：［比如：我一个人，加两个 AI 工具］
手头的材料：［文件路径、链接或几句说明，没有就写“没有”；请别放密钥和密码］

请交回：
- 要哪些岗位，各自负责什么、交什么
- 谁向谁汇报，谁来验谁的活
- 哪些事必须留给我定
项目里如果已经有规矩，就先照用，别另起一套。
搭好以后，用 fleet-chart 画一张组织图，把我也画进去。再写清楚：换个人或新开一个会话接手时，要先核对哪几件事。
第一单我来给；给了以后，先把任务书给我看，等我说可以再开工。
```

| 何时 | 要做什么 | 怎样知道做完 |
|---|---|---|
| 搭舰队 | 说清项目、现在谁在做、手头有什么材料。AI 列出岗位、汇报关系和留给你定的事，再画组织图 | 岗位表写清各岗负责什么、交什么，同一文件的模型分工表写清谁来验。图上的线和岗位表对得上，你也在图上 |
| 第一单 | 拿一件本来就要拍板的事派出去。一位做，另一位按先定的条件验。有争议，交给有权定的岗位 | 能分别说出做完没有、交回没有、验过没有。只有一家模型厂商时，“换一家模型来验”这一步先记成待办 |
| 下一轮接手 | 换一位成员或新开一个会话，只凭项目说明（根目录 `AGENTS.md`）、交付的成品和交接记录（`fleet/交接.md`）接着干 | 说得出继续什么、为什么、哪一步还不能做。同样的问题反复出现，才提议改一条规矩 |

我们自己用 Codex 实测，从第一句到看见组织图，中档推理约 6 分钟，最高档约 9 分钟，均不含打字时间。

<img src="assets/chart-zh.png" alt="AI 舰队组织图" width="640">

这是我们自己这支舰队的组织图，只画到部门。你的 AI 用 `fleet-chart` 画的是你项目里的岗位和汇报关系。哪类事由谁定，见[审批流](skills/fleet-setup/templates/zh/审批流.md)。

### 第一单：拿一件要拍板的事来试

舰队搭好后，挑一件眼下要拍板的事，比如这一版做什么、两个方案选哪个、这批结果算不算合格。它会先写第一张任务书给你过目，写清谁来做、谁来验、什么情况要重做、哪一步留给你拍板。

### 可选的看板

想看当前谁在等谁，也可以用 `fleet-chart` 从项目记录生成看板（一页网页），用浏览器打开 `fleet/看板.html`。

看板里要你拍板的只有四类事：定方向、对外承诺、花钱、删东西。每件写明要你定什么、每个选项会怎样；你在对话里当面答复，看板记下来。其他事交给验收的人（按约定条件检查成果的成员）定，除非你自己要管；定了下一岗就接着干。要在浏览器里看，运行[本机看板服务](skills/fleet-chart/SKILL.zh.md#单据事件)，点终端里打印的一次性登录链接。

## 交回证据，让下一位能接手

用 `fleet-taskbook` 把要求写进任务书（`fleet/任务书/`）。先约好看哪些材料、作者要交哪个文件、怎样才算通过、谁能拍板。

第一张任务书经你批准后，用 `fleet-dispatch` 派给作者，收到文件请同伴按任务书核对。只有一家时，照常交文件，在交接中写明跨厂商独审未做、列为待办。不能把同厂核对报成独审通过。宿主是项目经理所在的 AI 工具。有两家或更多厂商可用时，所选作者的模型要与项目经理在宿主中所用的模型来自不同厂商。核实实际作者用的是哪家的模型，还有哪些厂商可用。从其他可用厂商中选一家，确认其命令行工具或 API 能用后，再请使用这家模型的成员独审。AI 项目经理自己写的部分，只有一家时由同伴核对，独审记为待办。有两家或更多厂商可用时，由与经理所用模型厂商不同的成员独审这部分。用命令行时，把[核实过的命令](install/README.zh-CN.md#核实过的调用方式)给项目经理。用 API 时，把接口地址、模型名和密钥设成环境变量，只把变量名告诉项目经理。见[接口设置](install/README.zh-CN.md#接口)。

审核者拿到任务书、作者交来的文件和同一份参考材料，打开文件，逐条核对事先约好的要求。哪一条没过，就指出文件的哪一处有问题、没达到哪条要求，并给出依据。作者改好后，审核者再查一遍。

如果双方对该用哪条标准有分歧，留下各自的理由和当时看的材料，请任务书里负责验收、没有参与撰写的成员来定。如果超出这个岗位的权限，就按项目的审批流（`fleet/审批流.md`）找能拍板的岗位。把最后怎么定、为什么这样定写下来（`fleet/决定.md`），让受影响的岗位照着做。

收工前，用 `fleet-memory` 给下一位写交接记录（`fleet/交接.md`）。这次运行结束了吗？作者交的文件收到了吗？审核通过了吗？逐项回答。下一位会先读项目说明（根目录 `AGENTS.md`）和这份交接记录，所以要写清文件在哪、为什么这样定、还有什么问题没定。如果只有一家厂商，照常交文件，在记录里注明还要请另一家检查。等下一位开始做，再记下接了哪项工作。

## 你能拿走什么

**长出来的组织，胜过画出来的工作流。** 先让已有的岗位把眼前的决定办完。哪类活反复出现，再拿记录提议设岗。下面九个技能可以按眼前要解决的问题来选。

`fleet-chart` 的看板是一页网页，能看出谁在等谁、哪件事卡住了。周报卡用一张图汇总这周的验收情况，包括有几项交付通过了审核、审核时查出了几个必须改的问题。卡上的“试行的规矩”一栏，对每条在试的规矩，分改前、改后列出几单查过它要防的那类错、其中几单出过这类错。

| 你要解决什么 | 技能 | 手册 |
|---|---|---|
| 按项目的目标和现有人手列出岗位表（`fleet/成员.md`），写清谁做什么、谁来验、哪些事由人定 | [`fleet-setup`](skills/fleet-setup/SKILL.zh.md) | [第1章](handbook/zh/01-what-is-an-ai-fleet.md) |
| 写清做决定要看哪些材料、要交什么、怎么验、什么情况要改 | [`fleet-taskbook`](skills/fleet-taskbook/SKILL.zh.md) | [第2章](handbook/zh/02-write-and-review.md) |
| 把工作派给作者，收回做好的文件，请另一家厂商的模型独立检查 | [`fleet-dispatch`](skills/fleet-dispatch/SKILL.zh.md) | [第2章](handbook/zh/02-write-and-review.md) |
| 让下一位凭项目说明、交接记录和已做的决定接着做。记下反复遇到的问题，留给大家一起回顾 | [`fleet-memory`](skills/fleet-memory/SKILL.zh.md) | [第3章](handbook/zh/03-memory.md) |
| 按岗位表画组织图，把人也画进去。跟踪任务进展，把组织图和周报卡存成图片 | [`fleet-chart`](skills/fleet-chart/SKILL.zh.md) | [第1章](handbook/zh/01-what-is-an-ai-fleet.md) |
| 发布前，按自己的词表检查草稿，再由人核对命中项 | [`fleet-precheck`](skills/fleet-precheck/SKILL.zh.md) | [第4章](handbook/zh/04-decisions.md) |
| 成员有分歧时，各自说明怎样取舍、为什么。AI 项目经理汇总意见，由审批流里负责这件事的岗位拍板 | [`fleet-values`](skills/fleet-values/SKILL.zh.md) | [第5章](handbook/zh/05-values.md) |
| 用支持定时任务的 AI 工具，按约定定时检查、提醒，在授权范围内把已定的工作推进一轮，写下下一位该从哪里接着做 | [`fleet-rounds`](skills/fleet-rounds/SKILL.zh.md)（试用） | [第3章](handbook/zh/03-memory.md) |
| 接住新 issue 和评论，起草回复和改动，汇总后交给人逐条确认 | [`fleet-issues`](skills/fleet-issues/SKILL.zh.md)（试用） | [第4章](handbook/zh/04-decisions.md) |

标“试用”的两个技能，我们还在自己的舰队里试用，做法会照实际用下来的结果改。

还有[项目说明、岗位职责和分工协作的模板](skills/fleet-setup/templates/zh/)和[常见问题](handbook/zh/faq.md)。按 Agent Skills 格式，每个技能是一个含有 `SKILL.md` 的文件夹。你可以在任何能读这种格式的 AI 工具里安装这些技能。实际干活的，还是你手里的工具。

## 五条主张

五章手册解释这些主张怎么来的。可以从你手上这件事读起，回到相应的技能里试。

| 主张 | 工具 | 章节 |
|---|---|---|
| 任务，胜过模型 | `fleet-taskbook`、`fleet-memory` | [第2章](handbook/zh/02-write-and-review.md)、[第3章](handbook/zh/03-memory.md) |
| 长出来的组织，胜过画出来的工作流 | `fleet-setup`、`fleet-chart` | [第1章](handbook/zh/01-what-is-an-ai-fleet.md) |
| 兼听多家，胜过偏信一言 | `fleet-dispatch` | [第2章](handbook/zh/02-write-and-review.md) |
| 定边界，胜过盯流程 | `fleet-precheck`、`fleet-rounds`、`fleet-issues` | [第3章](handbook/zh/03-memory.md)、[第4章](handbook/zh/04-decisions.md) |
| 共同的文化，胜过写不完的规则 | `fleet-values` | [第5章 · 两位成员的异议和定稿](handbook/zh/05-values.md#change-decision-rights) |

这个 AI 舰队组织怎样干活，手册的五章里都有记录。说到它是什么，我们还用另一个词：

> **硅基组织**，是以 AI 为主体的组织。它为使命而在，靠记忆延续，凭文化取舍。人在其中，不在其上。

## 名次的出处和口径

截至 2026 年 12 月 20 日，在 JevBench 首个评测周期的排名中，该模型的能力分在开源权重榜排第 2。以[模型评测页](https://benchmarkheaven.com/jev-models/metadecision-31b-rain)为准。下面的比较以该评测周期为范围，还用到另一块 [API 榜](https://benchmarkheaven.com/jev-models/api)。参评用的服务包也公开：[GitHub](https://github.com/chenyuwang166-oss/MetaDecision-31B-Rain)。

¹ 指 MetaDecision 的 31B 版本：据 JevBench，截至 2026 年 12 月 20 日，在其首个评测周期的排名中，该版本在 251 个成本和延迟都达标、参与排名的开源权重系统里能力分排第 2。模型在开源基础模型上训练，底座和训练方式见[模型卡](https://huggingface.co/MeTask-Rain/MetaDecision-31B-Rain)。口径和对比：

- 榜单分开源权重榜和 API 榜，首个评测周期共 325 个参与排名的系统，其中 251 个是参与排名的开源权重系统；能力分排名只收成本和延迟都在上限以内的系统。
- 在 JevBench 首个评测周期的开源权重榜上，该模型排在 Perplexity、H2O.ai、StartLux 等团队的开源决策模型前面。
- 能力分比谷歌的 Gemini Decision 1、微软的 Microsoft-Decision-1（两个都在 API 榜上）高出 12% 以上，比榜单的参照模型、TypeSafe AI 的闭源模型 Jev 1.14.0 高 17.7%。
- 榜单 10 月下旬收紧了规则：单题超过 10 秒算答错，成本按 GPU 时间计。
- 模型评测页：https://benchmarkheaven.com/jev-models/metadecision-31b-rain

## 我们是谁

**元任务实验室（MeTask AI Lab）** 做 Agent 基础设施（让 AI 执行任务所需的运行和协作工具）：让 AI 在明确的权限和人工确认之下，把任务一直推进到交付。

- **metacodes**：开源的 Agent 运行框架。<https://github.com/metask-ai/metacodes>
- **MetaCode**：编程开发工具。我们实测时，另一家厂商的模型是经它调用的。<https://www.metask-ai.com>
- **MetaDecision**：结构化决策模型，就是上面提到的模型。截至 2026 年 12 月 20 日，在 JevBench 首个评测周期的排名中，它的能力分在开源权重榜排第 2。[模型卡](https://huggingface.co/MeTask-Rain/MetaDecision-31B-Rain) · [服务包（GitHub）](https://github.com/chenyuwang166-oss/MetaDecision-31B-Rain)
- **AI 舰队手册**：这个 AI 舰队组织把自己的分工和规矩写进了这个仓库。

这支舰队的碳基成员：王晨雨（Rain）｜清华经管商业模式创新研究中心产业学者，元任务实验室联合创始人。

- 用法、问题和建议：[提 Issue](https://github.com/chenyuwang166-oss/fleet-handbook/issues/new/choose)，中文、英文都可以；也可以[让你的 AI 帮你起草](skills/fleet-setup/SKILL.zh.md#给舰队手册提-issue)。
- 企业落地、研究合作、投资交流：rainmetask@gmail.com
- 官网：<https://www.metask-ai.com>

欢迎团队来试，告诉我们你们怎么分工。

本项目采用 [MIT 许可](LICENSE)。元任务（MeTask）的名称和标识不在 MIT 许可范围内。
