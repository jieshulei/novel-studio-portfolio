# 阶段续跑与资料换版

这个合成案例将一份需求、修订后的规格和审阅意见整理为素材交接单。它用相同的输入指纹和阶段落盘机制，集中演示停在草稿后如何从新进程续跑，适合在面试里验证工程细节。

```bash
python3 -B -X utf8 interview/handoff.py prepare "interview/runs/handoff-demo"
python3 -B -X utf8 interview/handoff.py run "interview/runs/handoff-demo" --stop-after draft
python3 -B -X utf8 interview/handoff.py run "interview/runs/handoff-demo"
```

| 核对项 | 操作结果 |
| --- | --- |
| 草稿阶段停住 | 报告为 `paused`，规划和草稿已落盘。 |
| 新进程续跑 | 下一步进入审读，已完成的规划和草稿复用。 |
| 完成后复跑 | 候选及已完成阶段指纹一致，阶段调用列表为空。 |
| 来源校验 | 选中资料换版、现有审读错绑稿件时退出并留下原因。 |
| 运行来源 | `run_mode` 记录已绑定的来源。离线续跑要求保持原案例。无来源记录的旧执行标明 `unverified_legacy`。 |

默认读取预先写好的示例响应，阶段调用列表记录流程消费响应的次数。实际 Codex CLI 运行需要本机能使用该工具，在准备后的独立目录用 `run ... --mode codex` 开始。用 `one-shot ...` 可以在同一已准备目录另外保存一次性调用的结果。

[写作组包与盲读](WRITING.md) · [连续归档与经验回流](CONTINUITY.md)
