# INDEX.md · deep-verify

文件索引。一行一文件,改动结构时同步更新。通用协议见 [`docs/trio-protocol.md`](docs/trio-protocol.md)。

## 项目简介
对一篇学术报告做深度反向论证的全自动工具:从知识来源专业度、论据严谨性、AI 时代生成特征三维度核验,输出带证据与置信度的报告,不下造假定性,终审交人。逻辑自洽、规则可积累迭代。

## 架构图
```mermaid
flowchart TD
  IN[论文 PDF/MD] --> L0[L0 预处理·切引用/正文]
  L0 --> P1[P1 多源引用核验]
  L0 --> P2[P2 LLM论证图谱+谬误]
  L0 --> P3[P3 AI生成特征]
  P1 --> AGG[L2 证据聚合·短板优先评级]
  P2 --> AGG
  P3 --> AGG
  AGG --> REP[L3 报告·绿黄红+置信度]
  RULES[rules 规则卡] -.驱动.-> P1
  RULES -.驱动.-> P3
```

## 当前接力点 (Handoff)

> 只保留最新一条,下一轮 wrap-up 直接覆盖。历史接力沉淀到 obwiki。

### 概述
**实现 R-004 引而未读(全文比对所引文献转述忠实度,最有深度的一层)**
**拿第二篇真论文(实证/理工)跑,防过拟合、扩校准集**
**P2 chunk 按标题层级精切,根治谬误时隐时现**
**申请 Semantic Scholar API key,让真疑点上 high 置信度**

### 明细
2026-06-25:deep-verify v0.3.1,三支柱(P1引用核验/P2论证图谱/P3 AI特征)全部跑通,在样本 ai_literacy 上出黄灯报告。四项 backlog 详见 `cases/ai_literacy.md` §由此产生的迭代 第 8-11 条 + `CHANGELOG.md`。

- **R-004 引而未读**:规则卡 `rules/R-004-cited-not-read.md` 已写但未实现。要取所引文献原文/摘要,比对论文转述是否忠实(全文比对,P1 最深一层)。默认产 needs_review 不下硬伤。
- **第二篇样本**:只在 ai_literacy 一篇上迭代有过拟合风险。拿一篇不同类型(实证/理工)论文跑,暴露框架对非综述的适配问题,扩 `cases/`。
- **P2 chunk 精切**:当前按字符切(`src/pillars/p2_argument/analyze_argument.py` `_chunks`),谬误随分块时隐时现。改按标题层级切。
- **S2 API key**:Semantic Scholar 无 key 限流(429),导致只 2 源可达,真疑点最高 medium。配 key 后可达 3 源,R-001 能上 high 置信度拉红。

运行命令:`python3 src/verify.py <paper> --id <id>`(P2 调本机 claude CLI,全流水线约 2-3 分钟)。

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
