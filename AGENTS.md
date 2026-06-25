---
trio: standard-v4
trio-initialized: 2026-06-24
trio-migrated-v4: 2026-06-25
status: active
desc: 学术报告深度验证工具·三支柱反向论证
---

# AGENTS.md · deep-verify

> 通用三件套协议见 [`docs/trio-protocol.md`](docs/trio-protocol.md);项目总纲见 [`docs/CHARTER.md`](docs/CHARTER.md)。
> 给在本项目工作的 agent / 人的操作手册。读完即可上手,不必通读全部源码。

## 这是什么
学术报告深度验证工具。输入一篇论文,输出三维(知识来源/论据/AI特征)反向论证报告。
设计哲学见 `docs/CHARTER.md`;方法论见 `docs/framework.md`。

## 跑起来
```bash
# 依赖(国内镜像)
python3 -m pip install pypdf requests -i https://pypi.tuna.tsinghua.edu.cn/simple

# 验证一篇论文(支持 .pdf / .txt / .md;.docx 先用 /docmd 转 md)
python3 src/verify.py <paper> --id <paper_id>
# 报告写到 reports/<paper_id>.md
# 注:P2 论证分析调用本机 `claude` CLI(headless,复用登录,无需 API key);
#     CLI 不可用时 P2 自动降级跳过,P1 不受影响。全流水线约 2-3 分钟。
```

## 目录地图
```
src/
  verify.py                 主编排:L0→L1→L2→L3
  preprocess/               L0 抽取+切参考文献(parse_references.py)
  pillars/
    p1_provenance/          P1 引用多源核验 ✅ 已实现
    p2_argument/            P2 论据严谨性 🚧 占位
    p3_ai_signature/        P3 AI 生成特征 🟡 R-003 可跑,余占位
  scoring/aggregate.py      L2 聚合 + 短板优先评级
  report/render.py          L3 Markdown 报告
rules/                      反向论证手法卡(规则即数据)
cases/                      校准案例(每验一篇真论文存一个)
reports/                    输出报告
docs/                       CHARTER/framework/references
samples/                    样本论文
```

## 三支柱现状与下一步
| 支柱 | 状态 | 下一步 |
|---|---|---|
| P1 | ✅ CrossRef/OpenAlex 多源核验 | 接 Semantic Scholar 凑满 3 源(R-001 高置信);接 CNKI 核中文 |
| P2 | ✅ LLM 论证图谱+断链/谬误(R-005) | 调优分块边界防假断链;加更多谬误子类 |
| P3 | ✅ R-003/006/007 可跑 | 实现模板化结构(需LLM);套话词表随 case 校准 |

## 改这个项目时
- **加一种反向论证手法** → 在 `rules/` 复制 `_template.md` 写新卡,必要时在对应 pillar 加 signal。不改评分硬编码逻辑除非确需。
- **调阈值/权重** → 搜 `CALIBRATE:` 注释;改完跑 `cases/` 回归;记 CHANGELOG。
- **防误报是第一优先**:拿不准一律降级 `needs_review`。我们检测别人臆造,自己更不能臆造。
- 验证完一篇真论文,沉淀进 `cases/`(输入特征 + 体系判定 + 人工裁定)。

## 复用的已有技能(不重造轮子)
- `/docmd` — docx/pptx/pdf → md + 剥图,做 L0 输入预处理
- `/graphify` — 论证链 → 知识图谱,P2 的实现底座
- `/obwiki` `/github-ai-knowledge-miner` — 方法论/规则沉淀与检索
- `/project-init` — 三件套协议维护
