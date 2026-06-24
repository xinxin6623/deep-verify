"""L2 证据聚合 + L3 评分 —— 短板优先评级。

输入: P1/P2/P3 各自的 findings
输出: 三维分 + 总评级(🟢/🟡/🔴) + 总置信度说明

CALIBRATE: 所有阈值/权重为 v1 草案,随 cases/ 积累迭代。
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict


@dataclass
class Score:
    p1: int
    p2: int
    p3: int
    rating: str          # green | yellow | red
    headline: str
    notes: list = field(default_factory=list)
    def to_dict(self): return asdict(self)


def score_p1(verdicts) -> tuple[int, list[str]]:
    """引用核验 → 分数 + 说明。短板优先:高置信度 suspect/hijack 直接拉红。"""
    notes, total = [], len(verdicts) or 1
    found = sum(1 for v in verdicts if v.verdict == "found")
    suspect_high = [v for v in verdicts if v.verdict in ("suspect", "id_hijack") and v.confidence == "high"]
    suspect_mid = [v for v in verdicts if v.verdict in ("suspect", "id_hijack") and v.confidence == "medium"]
    review = sum(1 for v in verdicts if v.verdict == "needs_review")

    notes.append(f"共 {total} 条引用: 已核实 {found}, 待人工 {review}, "
                 f"高置信疑点 {len(suspect_high)}, 中置信疑点 {len(suspect_mid)}")
    if suspect_high:
        return 20, notes + [f"🔴 {len(suspect_high)} 条高置信度查无实据/标识符劫持(R-001/R-002)"]
    # CALIBRATE: 评分公式
    score = int(100 * found / total) if total else 0
    score = max(score, 100 - len(suspect_mid) * 15 - review * 2)
    score = max(0, min(100, score))
    return score, notes


def aggregate(p1_verdicts, p2_findings, p3_findings) -> Score:
    p1, p1_notes = score_p1(p1_verdicts)

    # P2/P3 v1 多为占位 → 不参与拉红,给中性分并标注未实现
    p2 = 50
    p2_notes = ["P2 v1 占位,未实际评估论证严谨性"]
    p3_flags = [f for f in p3_findings if getattr(f, "verdict", "") == "flag"]
    p3 = max(40, 80 - len(p3_flags) * 5)
    p3_notes = [f"P3 触发 {len(p3_flags)} 条伪精确数据低置信疑点(R-003);其余信号占位"]

    # 短板优先评级
    rating = "green"
    if p1 <= 20:
        rating = "red"
    elif p1 < 70 or p3_flags:
        rating = "yellow"

    headline = {
        "red": "存在高置信度知识来源硬伤,需重点核查",
        "yellow": "存在待复核疑点,不能径直采信",
        "green": "本轮自动核验未发现高置信度问题(P2/P3 尚未全实现,非完整结论)",
    }[rating]

    return Score(p1=p1, p2=p2, p3=p3, rating=rating, headline=headline,
                 notes=p1_notes + p2_notes + p3_notes)
