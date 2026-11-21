# 向量记忆首轮真实基线

## 样本与方法

固定编写语料 52 条、查询 28 条，覆盖中文语义改写、数学概念、英语学习、跨主题干扰、短查询与长查询。使用 SiliconFlow `BAAI/bge-m3` 与 `BAAI/bge-reranker-v2-m3`，在独立临时 SQLite 库运行 `scripts/mem_eval.py`，退出码 0。未访问用户记忆库。

报告：`/tmp/opencode/mem_eval_real_report.json`；日志：`/tmp/opencode/mem_eval_real.log`。该数据集规模较小，不能代表生产流量分布。

| 指标 | Dense-only | Dense+Rerank |
|---|---:|---:|
| Recall@20 | 1.0000 | 1.0000 |
| MRR@10 | 1.0000 | 1.0000 |
| nDCG@5 | 0.9894 | 0.9864 |
| 无结果率 | 0 | 0 |
| p50 | 207.22 ms | 513.17 ms |
| p95 | 237.16 ms | 613.54 ms |

Dense-only 通过刻意禁用 rerank 的降级路径实现，因此其 28 次 degraded 为评测设置，不是上游事故。Dense+Rerank 降级次数为 0。

## 结果解释与验收边界

跨主题干扰场景 nDCG@5 从 0.9260 提升到 0.9919；长查询从 1.0000 降至 0.9127，其余四类均为 1.0000。精排改善了特定场景，但整体略有退步且增加时延，不能宣称总体质量改善。计划中的“Dense+Rerank 相对 Dense-only 在目标场景有实测改善”已在跨主题场景观察到；整体无回退的质量门仍未建立通过结论。

Recall@20 来自 Dense 条目级排序；本评测每条目单 chunk。每个查询、每种模式调用两次查询嵌入：一次用于指标侧 Dense 排序，一次在实际检索服务内执行。延迟覆盖实际服务调用中的数据库访问、嵌入与精排，不包括语料嵌入及指标侧额外查询嵌入。

首轮数值先作为观测基线，不据此调整生产模型、启用混合召回或降低验收要求。后续应检查长查询相关性标注与排名变化，并使用独立新增样本复验，避免只围绕本评测集调参。告警检查器接入时需显式给出阈值；未配置阈值不得宣称质量门通过。

## 离线检查与保护参数

`scripts/mem_eval_check.py` 检查真实报告的 `dense_rerank` 段。可配置 `--min-recall20`、`--min-mrr10`、`--min-ndcg5`、`--max-p95-ms`、`--max-no-result-rate`；配合 `--baseline` 可用 `--max-mrr-drop`、`--max-ndcg-drop` 限制相对基线的绝对分值下降。没有内置质量阈值，需由后续评测决定并冻结。

调用模板（尖括号内容需替换为已明确选定的阈值）：

```text
backend/.venv/bin/python scripts/mem_eval_check.py --report <本轮真实报告> --baseline <真实基线报告> --min-recall20 <下限> --min-mrr10 <下限> --min-ndcg5 <下限> --max-p95-ms <毫秒上限> --max-no-result-rate <上限> --max-mrr-drop <最大下降> --max-ndcg-drop <最大下降>
```

退出码 0 表示满足所传阈值；1 表示输出 `ALERT` 的阈值告警；2 表示报告无效或未配置任何阈值。fake 报告不可用作质量门。`--max-p95-ms` 的 `nan`、`inf`、负值均已验证返回 invalid/2。该工具尚未接生产定时任务、runtime 指标导出或外部通知。

检索限流默认 `MEMORY_SEARCH_RATE_PER_MINUTE=12`，embed/rerank 共享 `MEMORY_UPSTREAM_CONCURRENCY=4`。两者为保守应用保护值，供应商免费档 RPM 未公布。早期短句冒烟链路约 0.49 秒，首轮评测 p95 为 613.54ms；这些样本不足以完成生产容量校准，不能据此宣称供应商配额或生产吞吐保证。
