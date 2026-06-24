"""P2 论据严谨性 —— 占位框架(v1 未实现真逻辑)。

规划:用 graphify 把论文抽成"论点-论据-结论"知识图谱,检测:
  - 断链:结论无支撑前提
  - 逻辑谬误:以偏概全/因果倒置/循环论证(规则库 P2 卡)
  - 数据-结论不一致
  - 内部矛盾环
方法论: 反事实论证评估框架 (arXiv 2508.21422)。

v1 仅返回占位 finding,保证流水线贯通、报告有 P2 段落。
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class ArgFinding:
    check: str
    verdict: str
    confidence: str
    evidence: list = field(default_factory=list)
    rule: Optional[str] = None
    def to_dict(self): return asdict(self)


def analyze(claim_units: list[str] | None = None) -> list[ArgFinding]:
    return [ArgFinding(
        check="argument_chain",
        verdict="not_implemented",
        confidence="low",
        evidence=["P2 v1 占位:待接入 graphify 论证图谱与谬误规则。见 docs/framework.md §P2"],
    )]
