# INDEX.md · deep-verify

文件索引。一行一文件,改动结构时同步更新。

## 文档
- `docs/CHARTER.md` — 项目总纲:目标、范围、设计铁律、现状
- `docs/framework.md` — 方法论框架:三支柱定义、L0–L3 流水线、评分模型、迭代机制
- `docs/references.md` — 行业反向论证技术来源(CheckIfExist/GhostCite/BibAgent…)

## 源码
- `src/verify.py` — 主编排入口
- `src/preprocess/parse_references.py` — L0:抽取+切参考文献(中英混合/多类型/噪声标记)
- `src/pillars/p1_provenance/verify_citations.py` — P1:多源核验存在性+标识符(R-001/R-002),并发,token相似度
- `src/pillars/p1_provenance/verify_chinese.py` — P1:中文文献可插拔核验(DOI→OpenAlex→一键检索URL兜底)
- `src/pillars/p2_argument/analyze_argument.py` — P2:论证严谨性(占位)
- `src/pillars/p3_ai_signature/detect_signature.py` — P3:AI 特征(R-003 可跑+占位)
- `src/scoring/aggregate.py` — L2/L3:聚合+短板优先评级
- `src/report/render.py` — L3:Markdown 报告渲染

## 规则库
- `rules/_template.md` — 手法卡模板
- `rules/R-001-hallucinated-citation.md` — 幻觉引用/查无实据 (P1)
- `rules/R-002-identifier-hijacking.md` — 标识符劫持/假 DOI (P1)
- `rules/R-003-pseudo-precise-data.md` — 伪精确数据/无源统计 (P3)
- `rules/R-004-cited-not-read.md` — 引而未读/转述失真 (P1)
- `rules/R-005-logical-fallacies.md` — 论证逻辑谬误集:以偏概全/因果/断链/矛盾… (P2)
- `rules/R-006-hallucination-rate.md` — 幻觉引用率异常(从P1聚合,可拉红) (P3)
- `rules/R-007-hollow-language.md` — 概念空转/空洞套话密度 (P3)

## 数据
- `samples/ai_literacy.pdf` `samples/ai_literacy_raw.txt` — 首个样本(《人工智能素养》综述)
- `cases/` — 校准案例(待积累)
- `reports/` — 输出报告
