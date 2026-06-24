"""P3 AI 生成特征 —— 确定性信号:伪精确数据(R-003)、幻觉引用率聚合(R-006)、概念空转(R-007)。

模板化结构(需 LLM 判断段落骨架雷同)暂留占位。
幻觉引用率从 P1 verdicts 聚合(不重复联网),是 P3 最硬的统计信号。
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field, asdict
from typing import Optional

PRECISE_NUM = re.compile(r"(?<![\d.])\d{1,3}\.\d+\s*%|\d{2,3}\s*%")
CITE_MARK = re.compile(r"[\[\［]\d{1,3}[\]\］]")

# 概念空转:空洞过渡/万能套话(AI 批量生产常见)。CALIBRATE: 词表随 case 积累。
HOLLOW_PHRASES = [
    "随着……的不断发展", "在当今社会", "具有重要的意义", "起到了重要作用",
    "综上所述", "总而言之", "不可否认", "众所周知", "在一定程度上",
    "为……提供了有价值的参考", "值得进一步深入研究", "具有深远的影响",
    "日益受到广泛关注", "发挥着不可替代的作用",
]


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


def detect_hollow_language(text: str) -> list[SigFinding]:
    """R-007: 概念空转 —— 空洞套话密度。AI 批量生产常堆砌万能过渡句。"""
    # 把词表里的"……"当通配
    hits = []
    for ph in HOLLOW_PHRASES:
        pat = re.escape(ph).replace(r"……", ".{0,12}")
        for m in re.finditer(pat, text):
            hits.append(m.group(0))
    # CALIBRATE: 密度阈值。每千字 > 2 处套话 → flag
    density = len(hits) / max(len(text) / 1000, 1)
    if density > 2:
        return [SigFinding(
            signal="hollow_language", verdict="flag", confidence="low", rule="R-007",
            evidence=[f"空洞套话密度 {density:.1f}/千字(命中 {len(hits)} 处): "
                      + "、".join(dict.fromkeys(hits[:8]))],
        )]
    return [SigFinding("hollow_language", "clean", "low",
                       [f"空洞套话密度 {density:.1f}/千字,正常"], "R-007")]


def aggregate_hallucination_rate(p1_verdicts) -> SigFinding:
    """R-006: 幻觉引用率 —— 从 P1 结果聚合(GhostCite 信号)。不重复联网。"""
    total = len(p1_verdicts) or 1
    suspect = sum(1 for v in p1_verdicts
                  if getattr(v, "verdict", "") in ("suspect", "id_hijack"))
    high = sum(1 for v in p1_verdicts
               if getattr(v, "verdict", "") in ("suspect", "id_hijack")
               and getattr(v, "confidence", "") == "high")
    rate = suspect / total
    # CALIBRATE: GhostCite 显示 2025 失效率激增;>10% 疑似引用即异常
    if high > 0 or rate > 0.10:
        conf = "high" if high > 0 else "medium"
        return SigFinding(
            signal="hallucination_rate", verdict="flag", confidence=conf, rule="R-006",
            evidence=[f"疑似查无实据引用 {suspect}/{total}({rate:.0%}),其中高置信 {high} 条 → "
                      f"幻觉引用率异常(参照 GhostCite 2025 基线)"])
    return SigFinding("hallucination_rate", "clean", "low", rule="R-006",
                      evidence=[f"疑似引用 {suspect}/{total}({rate:.0%}),在正常范围"])


def detect(text: str, p1_verdicts=None) -> list[SigFinding]:
    findings = detect_pseudo_precise(text)
    findings += detect_hollow_language(text)
    if p1_verdicts is not None:
        findings.append(aggregate_hallucination_rate(p1_verdicts))
    findings.append(SigFinding(
        signal="templated_structure", verdict="not_implemented", confidence="low",
        evidence=["模板化结构(段落骨架雷同)需 LLM 判断,暂留占位。见 docs/framework.md §P3"],
    ))
    return findings
