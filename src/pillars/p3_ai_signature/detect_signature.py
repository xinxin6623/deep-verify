"""P3 AI 生成特征 —— 部分占位 + 一个可跑的轻量检测(R-003 伪精确数据)。

v1 实现 R-003(无源精确数值)作为示范,其余信号(模板化/概念空转/复合失败率)占位。
P3 的幻觉引用率信号由 P1 结果聚合得出(见 scoring),不在此重复计算。
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field, asdict
from typing import Optional

PRECISE_NUM = re.compile(r"(?<![\d.])\d{1,3}\.\d+\s*%|\d{2,3}\s*%")
CITE_MARK = re.compile(r"[\[\［]\d{1,3}[\]\］]")


@dataclass
class SigFinding:
    signal: str
    verdict: str
    confidence: str
    evidence: list = field(default_factory=list)
    rule: Optional[str] = None
    def to_dict(self): return asdict(self)


def detect_pseudo_precise(text: str) -> list[SigFinding]:
    """R-003: 精确百分比但邻近无引用锚点。"""
    out = []
    for m in PRECISE_NUM.finditer(text):
        s, e = max(0, m.start() - 40), min(len(text), m.end() + 40)
        window = text[s:e]
        if not CITE_MARK.search(window):
            out.append(SigFinding(
                signal="pseudo_precise_data", verdict="flag", confidence="low", rule="R-003",
                evidence=[f"精确数值 '{m.group(0).strip()}' 邻近无引用标记: …{window.strip()}…"],
            ))
    if not out:
        out.append(SigFinding("pseudo_precise_data", "clean", "low",
                              ["未发现明显无源精确数值"], "R-003"))
    return out


def detect(text: str) -> list[SigFinding]:
    findings = detect_pseudo_precise(text)
    findings.append(SigFinding(
        signal="templated_structure", verdict="not_implemented", confidence="low",
        evidence=["P3 模板化/概念空转 v1 占位。见 docs/framework.md §P3"],
    ))
    return findings
