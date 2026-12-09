# Novel Studio

**把长篇小说的一次委托推进到有来源、可续跑、可审读的候选稿。**

这是从实际网文创作中长出来的 AI Agent 工作流。换模型、换会话和改稿时，作者需要交给下一轮的是现行前文、这本书的目标、已经兑现的事和仍值得读者期待的事。Novel Studio 将这些资料按任务组包，用 Python 编排写作与审读，并保留能追查的过程记录。

| 工作 | 原项目的验证 | 公开版入口 |
| --- | --- | --- |
| 大段原文如何进入一轮创作 | 120 章自有长篇导出实测章界定位和同源复用。另一次整书研究核对 13 份分段和 31 项新增材料，再由整合者筛选可进入本书的做法。 | [研究索引和按段组包](docs/PROJECT_CASES.md#整书研究如何进入当轮任务) |
| 如何少搬运、少用错稿 | 一次真实 Codex CLI 委托走完构思、初稿、审读、修订、终审，生成三章候选。另一轮从现行五章接写第六章，再用已有回稿验证归档及重新组包。 | [写作运行与版控](interview/WRITING.md) |
| 如何判断下一轮该改什么 | 同题对照评阅 30 份自修章稿。两版写作方法对无额外方法组各为 3 胜 1 平，新旧版各胜一次、两次打平。改稿重点因此转到首次回报后的读者期待。 | [追读实验](docs/READING_EVIDENCE.md) |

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
```

[核心源码](SKILL/fanqie-fiction-studio/scripts/) · [阶段续跑与资料换版](interview/README.md)
