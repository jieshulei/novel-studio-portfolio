# Novel Studio

**长篇创作 Agent 工作流，从一次委托到可接续的候选稿。**

一台收音机修好了，店主答应下次开柜。换人续写时，新稿却忘了这条约定。工作台让你修改交接清单，观察系统何时补回原文、何时选入经验、何时因缺少证据暂停。

[下载单文件演示](https://github.com/jieshulei/novel-studio-portfolio/raw/refs/heads/main/workbench/index.html) · [下载源码 ZIP](https://github.com/jieshulei/novel-studio-portfolio/archive/refs/heads/main.zip) · [运行说明](workbench/README.md)

下载 HTML 后用浏览器打开。解压源码后运行 `python workbench/studio.py` 可现场重跑 Python 校验。演示使用合成材料与固定模型响应，无需密钥。历史试写中一次真实 CLI 委托交付过三章候选，推荐稿后来又做了事件重构。

![从收齐工具到约好再来，审读意见与修订前后对照](docs/workbench.png)

这是从实际网文创作中长出来的 AI Agent 工作流。换模型、换会话和改稿时，作者需要交给下一轮的是现行前文、这本书的目标、已经兑现的事和仍值得读者期待的事。Novel Studio 将这些资料按任务组包，用 Python 编排写作与审读，并保留能追查的过程记录。

## 我负责的判断和验收

长期续写里，我发现换会话容易漏掉先前的要求，审读也可能对着旧稿。我定每本书的读者目标和研究取舍，决定是否采用候选，并把跨章漏项、错稿拦截和经验回流列为验收重点。早期同一场戏的两版对照中，我选了用动作表现人物偏爱的写法。往后结合读稿反馈和同题模型盲评，我把改稿重点放到第一次回报兑现后，读者还有什么想看。

AI 参与编码、试写和测试执行。公开案例的独立复跑由 Codex 完成。 [项目判断与原有记录](docs/PROJECT_CASES.md)

## 同一份回稿的漏项对照

在公开的合成回放中，回稿漏写了前章待兑现事项“还没有开柜，录音带盒号仍待确认”。

| 同一份回稿交给 | 实测结果 |
| --- | --- |
| 旧流程 | 接回后，待兑现清单丢掉这条约定。 |
| 当前流程 | 补回约定原文并保留前章出处，第 4 份委托仍带着这条事项。 |

归档还会核对审读绑定的稿件和指纹。审读指向旧稿时，回稿会被拒绝。 [公开复跑记录](docs/VERIFICATION.md)

| 工作 | 原项目的验证 | 公开版入口 |
| --- | --- | --- |
| 大段原文如何进入一轮创作 | 120 章自有长篇导出实测章界定位和同源复用。另一次整书研究核对 13 份分段和 31 项新增材料，再由整合者筛选可进入本书的做法。 | [研究索引和按段组包](docs/PROJECT_CASES.md#整书研究如何进入当轮任务) |
| 如何少搬运、少用错稿 | 一次真实 Codex CLI 委托走完构思、初稿、审读、修订、终审，生成三章候选。另一轮从现行五章接写第六章，再用已有回稿验证归档及重新组包。 | [写作运行与版控](interview/WRITING.md) |
| 如何判断下一轮该改什么 | 两位外部模型在同题对照中评阅了 30 份自修章稿。两版写作方法对无额外方法组各为 3 胜 1 平，新旧版各胜一次、两次打平。真人追读仍待验证。 | [追读实验](docs/READING_EVIDENCE.md) |

九月至十二月的个人贡献与各阶段取舍，都有对应的稿次、运行记录或验收依据。 [从试写反馈到可复用工作流](docs/PROJECT_CASES.md)

## 现场跑一次

在仓库根目录使用 Python 3.10+。Windows 可将 `python3` 换成 `py -3`。下列命令使用合成素材和预写的阶段响应，运行器、组包、版本校验和归档均为实际代码。重跑时用新目录。

```bash
python3 -B -X utf8 interview/continuity_replay.py "interview/runs/studio-demo"
```

1. 在 `01-writing/01-input.md` 查看实际选入的前文、研究片段和来源。任务里明确要求修理的结果改变店主的下一步决定。
2. 在 `01-writing/run/` 看草稿、要求返修的初审、修订和终审。用 `01-writing/02-compare/read/` 对照两版，检查哪版在修好收音机后留下一件值得等的事。
3. 在根目录的 `report.json` 找到交接漏掉的开柜约定和五种被拒的提交。打开 `06-input-3.md`，可看到从该漏项生成并被选用的经验。

[写作案例](interview/WRITING.md) · [跨章校验](interview/CONTINUITY.md) · [实测结果](docs/VERIFICATION.md)

## 实现

共享 Skill 定义写作和审读策略，每本书维护现行版本和自身状态。组包脚本固定文件和选段的 SHA-256。运行器按审读结果决定保留、重写或停在未解决状态。归档同时核对稿件、审读和上一单元，作者保留采用权。外部索引器通过独立适配脚本接入。

```bash
python3 -B -X utf8 -m unittest discover -s SKILL/fanqie-fiction-studio/scripts
python3 -B -X utf8 -m unittest discover -s interview
python3 -B -X utf8 -m unittest discover -s workbench
```

[核心源码](SKILL/fanqie-fiction-studio/scripts/) · [阶段续跑与资料换版](interview/README.md)
