# EvidenceMatrix 论文标注数据

收录成员 C 确定的 50 篇 Agent Memory 精选论文，其中包括已有的 5 篇和新增的 45 篇。每篇标注一条结论和一组实验条件，共 51 条证据。证据来自论文摘要或正文结果，可通过论文的 `url`、证据的 `section` 及可用的 `page` 回查。表格证据按原始标签和数值摘录。年份采用所引用出版版本的年份，arXiv 条目使用首次公开年份。

| 文件 | 内容 |
|---|---|
| `paper_nodes.json` | 50 条论文元数据和原文链接 |
| `claims.json` | 50 条结论，含问题、比较方法及证据编号 |
| `conditions.json` | 50 条实验条件 |
| `evidence.json` | 51 条原文证据及定位 |
| `paper_catalog.csv` | 按固定编号排列的 50 篇精选论文清单 |

## 接入团队数据

1. 本批论文的固定编号为 `P8001`–`P8050`，精选状态为 `is_selected: true`。后续在 TEI 目录清单、模型抽取及人工复核中使用同一编号。
2. 建立 TEI 导入清单 `catalog.json` 时，用 `paper_catalog.csv` 核对论文和编号，为每条记录配上实际的 `tei` 文件名。联调分支使用 TEI 数据包提供论文元数据，通过 `--analysis-dir` 读取三份分析 JSON。合并至已有库时，核对论文对应关系及 Claim、Condition、Evidence 编号的占用情况。
3. 通过结论的 `evidence_ids` 和证据的 `paper_id` 回查原文。结论的知识状态目前为 `Unresolved`，供团队按项目知识状态规则复核。

本包使用项目的 v0.1 数据与跨表引用校验。

[团队数据 Schema](https://github.com/Gfish-ljy/nju-evidence-matrix/blob/main/docs/schema_v0.json) · [联调分支接入说明](https://github.com/Gfish-ljy/nju-evidence-matrix/blob/4a99a5b/backend/tei_handoff.md)
