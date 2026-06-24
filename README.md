# deep-verify · 学术报告深度验证体系

一篇学术报告的深度反向论证工具。在 AI 大量代写论文的当下,从三个维度自动核验论文可信度:

- **P1 知识来源专业度** — 引用是否真实存在、是否被曲解(防幻觉引用、标识符劫持)
- **P2 论据严谨性** — 论点→论据→结论是否成链、有无逻辑谬误
- **P3 AI 生成特征** — 伪精确数据、模板化、空洞论证等批量生产痕迹

不是"AI 检测器"。不下"造假"定性,只产**带证据 + 带置信度**的疑点,终审交人。

## 快速开始
```bash
python3 -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
python3 src/verify.py samples/ai_literacy.pdf --id ai_literacy
# → reports/ai_literacy.md
```

## 设计与方法论
- 设计哲学与范围:[`docs/CHARTER.md`](docs/CHARTER.md)
- 三支柱 + L0–L3 流水线 + 评分模型:[`docs/framework.md`](docs/framework.md)
- 行业反向论证技术来源:[`docs/references.md`](docs/references.md)
- 上手手册:[`AGENTS.md`](AGENTS.md)

## 可积累迭代
反向论证手法沉淀为 [`rules/`](rules/) 卡片(加手法不改代码);每验一篇真论文存进 `cases/` 做校准。
体系演进记于 [`CHANGELOG.md`](CHANGELOG.md)。

> 状态 v0.1:P1 多源核验已跑通;P2/P3 占位框架,逐步实现。
