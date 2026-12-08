# Novel Studio

**让长篇小说每兑现一次期待，还能给读者一个继续看的理由。**

Novel Studio 是一个从三个月实际网文创作中迭代出来的 AI 工作流。作者把读者在等的事写进当轮任务，对同题候选做盲读，把读后发现和跨章未兑现事项带到下一轮。

## 做过哪些验证

在一次连续试写对照中，使用写作方法的旧版和新版相对于无额外方法组，各在四次模型盲评比较中取得 **3 胜 1 平**。新旧版之间各胜一次、两次打平。这个结果让下一轮回到第一个回报兑现后的读者期待。真实读者的追读和市场表现仍待验证。 [实验记录](docs/READING_EVIDENCE.md)

| 创作现场 | 工作流如何处理 |
| --- | --- |
| 研究结论写了很多，进入正文的只有很少 | 把当轮适用的方法、原段和现行前文组进一份输入。同题候选匿名对照，读后意见可指回具体段落。 |
| 章节交接漏掉了读者仍在等的事 | 给待兑现事项保留稳定标识和出处。回稿漏写时补回原文，记录漏项，继续送入下轮委托。 |
| 已审的是旧稿或旧交接 | 核对输入、稿件、审读与归档的文件指纹。关键版本不一致时停止归档，保留原因。 |
| 同一个问题反复出现 | 从已核对的漏项生成候选经验，由负责人选择后进入下一轮输入。 |

## 跑一次跨章交接

在仓库根目录使用 Python 3.10+。Windows 可把 `python3` 换成 `py -3`。主案例使用合成材料，无需安装依赖或调用模型。重跑时换一个输出目录。

```bash
python3 -B -X utf8 interview/continuity_replay.py "interview/runs/reading-demo"
```

1. 打开 `01-writing/02-compare/read/`，先读两份匿名候选，分别记下自己下一章想知道什么。
2. 在 `report.json` 看同一回稿进入旧流程与接续校验后的待兑现清单，并核对错稿触发的拒绝原因。
3. 打开 `06-input-3.md` 和 `09-input-4.md`，看选中的漏项经验怎样进入下一轮，以及哪些约定继续保留。

可单独复跑组包和盲读，也可看素材交接中的阶段续跑与资料换版。 [写作案例](interview/WRITING.md) · [跨章校验](interview/CONTINUITY.md) · [素材交接](interview/README.md)

## 实现与复验

核心由 Python 标准库实现。输入包固定素材版本和选段，阶段运行器落盘中间结果，连续归档前复核最新交接。兼容既有四字段归档，作者决定是否采用候选。

```bash
python3 -B -X utf8 -m unittest discover -s SKILL/fanqie-fiction-studio/scripts
python3 -B -X utf8 -m unittest discover -s interview
```

[源码](SKILL/fanqie-fiction-studio/scripts/) · [验证记录](docs/VERIFICATION.md)

这是一个个人项目。作者负责定义创作问题、试写对照和候选采用条件，工程实现与复验采用 AI 协作。
