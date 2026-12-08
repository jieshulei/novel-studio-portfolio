# 跨章接续校验

本例接着[写作主案例](WRITING.md)中尚未开柜的故事走两个单元。每份接续委托列出承诺原文、稳定标识、来源单元和交接指纹。普通旧归档可以作为起点。回放用合成稿件、审读和作者决定，模型调用为 0。

## 复跑一次

在仓库根目录用 Python 3.10 或更高版本运行。Windows 可用 `python` 或 `py -3`。每次回放用新目录。

```bash
python3 -B -X utf8 interview/continuity_replay.py "interview/runs/跨章 复跑"
```

| 输出目录内路径 | 核对内容 |
| --- | --- |
| `report.json` | 旧流程与新校验对同一回稿的结果、两次接回和恢复的状态，以及负例原因。 |
| `03-input-2.md`、`fixtures/handoff-2.json`、`04-receive-2/check.json` | 第二单元委托含开柜约定。原回稿漏写该项。校验按原文补回并留下来源。 |
| `05-candidate-lessons.md`、`06-input-3.md` | 从本次回放漏项写出的候选经验 `LL-003` 被明确选用。无关条目仍在账里。 |
| `07-rejections/*/check.json` | 旧稿审读、段落变化、未附作者决定、原句无证据移入已发生、以及上一归档已经换版。 |
| `08-receive-3/check.json`、`09-input-4.md` | 缺页有当轮正文与审读，备用钥匙有作者的撤销记录。开柜和新增值班簿两项在下一份委托的待兑现清单各出现一次。 |
| `01-writing/03-archive/unit-000{1,2,3}/` | 实际归档。旧交接四字段照常读取。第 2、3 单元有随归档提交且带指纹的 `continuity.json`。 |

可用原入口或接续入口查看恢复结果。接续入口同时显示待兑现标识与出处。

```bash
python3 -B -X utf8 SKILL/fanqie-fiction-studio/scripts/unit_continuity.py resume "interview/runs/跨章 复跑/01-writing/03-archive"
```

## 用自己的合成材料操作

1. 用 `unit_continuity.py prepare ARCHIVE --task TASK.md --output INPUT.md` 从最新归档组包。`facts` 位置仍对应原交接，正文直接列出带出处的待兑现清单。`prior` 仍指向上一候选。标识由去掉首尾空白的条目原文生成，次序变化不会改变对应关系。改写措辞会视作新条目，旧项继续待兑现。
2. 执笔者提交候选和四字段 `handoff.json`。仍待兑现的旧项可以照常列在清单里。漏写时程序补回原文，并在 `check.json` 写入 `omissions`。同一原文在补正清单中只保留一项。
3. 若某项可退出待兑现，由审读者提交处置证据。把原稿、实际输入包和处置文件绑定到本次审读。撤销另附作者决定并同样绑定。
4. 用 `unit_continuity.py check ARCHIVE --input INPUT.md --prose DRAFT.md --review REVIEW.md --handoff HANDOFF.json --output CHECK_DIR` 检查。按情况加 `--dispositions DISPOSITIONS.json` 和 `--author AUTHOR.md`。输出目录用新路径。成功的 `handoff.checked.json` 是待归档副本。有冲突时 `check.json` 会报告条目和原因。
5. 采用相同输入调用 `unit_continuity.py receive`，明确 `--writer` 和 `--reviewer`，可用 `--label` 写实际章段。此步骤重新校验，生成补正副本，通过原归档入口在锁内核对上一归档的指纹后接回。以 `resume` 核对结果。作者采用状态仍为待定。
6. 从实际漏项生成候选经验可用 `unit_continuity.py lesson CHECK_DIR --lesson-id LL-003 --base-ledger EXISTING.md --output CANDIDATE_LEDGER.md`。有多个漏项时用 `--payoff` 指定一项。经负责人选择后，在下次 `prepare` 加 `--ledger CANDIDATE_LEDGER.md --lesson LL-003`。

### 处置记录和审读绑定

`DISPOSITIONS.json` 使用 `dispositions` 列表。每项填上次委托里的 `id`、`status` 和 `review_lines`。兑现用 `fulfilled`，填写 `passage`，其中 `lines` 指向实际当前稿的闭区间，`quote` 是这些行的原文。撤销用 `withdrawn`，填写 `author_lines` 并指定作者决定文件。行号从 1 开始。留待后续的条目无需处置记录。

在所引审读行内写一行 `标识 fulfilled 理由` 或 `标识 withdrawn 理由`。作者决定行内写 `标识 withdrawn 决定及理由`。用下列方式绑定，按本次实际材料保留 `facts`、`authority` 参数。 [三项证据的合成示例](fixtures/continuity/dispositions.json)

```bash
python3 -B -X utf8 SKILL/fanqie-fiction-studio/scripts/task_inputs.py bind-review --review REVIEW.md --input prose=DRAFT.md --input task=INPUT.md --input facts=DISPOSITIONS.json --input authority=AUTHOR.md
```

审读者判断叙事是否兑现。程序核对原文、行段、稿次、明确的审读意见和作者决定。原档案与提交文件保留，补正副本随通过检查的候选接回。归档换版后请从最新归档重新准备委托。

[验证记录](../docs/VERIFICATION.md)
