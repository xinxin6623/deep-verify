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

    # P2 论证严谨性:LLM 抽图 + 规则。LLM 可能误判 → 只到黄灯,不拉红(短板优先里 P2 不封顶)。
    p2_impl = any(getattr(f, "verdict", "") in ("flag", "clean") for f in p2_findings)
    p2_flags = [f for f in p2_findings if getattr(f, "verdict", "") == "flag"]
    if not p2_impl:
        p2 = 50
        p2_notes = ["P2 未产出(LLM 不可用/超时),未评估论证严谨性"]
    else:
        # CALIBRATE: 每条逻辑缺陷扣 8 分
        p2 = max(0, 100 - len(p2_flags) * 8)
        p2_notes = [f"P2 抽取论证图谱并检测:{len(p2_flags)} 条逻辑缺陷疑点(均 medium,LLM 初判需人工复核)"]

    p3_flags = [f for f in p3_findings if getattr(f, "verdict", "") == "flag"]
    p3 = max(40, 80 - len(p3_flags) * 5)
    # 幻觉引用率(R-006)是从 P1 硬证据聚合的,高置信时可拉红(区别于软信号)
    halluc_high = any(getattr(f, "rule", "") == "R-006"
                      and getattr(f, "verdict", "") == "flag"
                      and getattr(f, "confidence", "") == "high" for f in p3_findings)
    p3_notes = [f"P3 触发 {len(p3_flags)} 条信号(R-003伪精确/R-006幻觉率/R-007空转);模板化占位"]

    # 短板优先评级。硬伤(P1高置信查无 / 幻觉率高)→ 红;其余软疑点 → 黄。
    rating = "green"
    if p1 <= 20 or halluc_high:
        rating = "red"
    elif p1 < 70 or p2_flags or p3_flags:
        rating = "yellow"

    headline = {
        "red": "存在高置信度知识来源硬伤,需重点核查",
        "yellow": "存在待复核疑点,不能径直采信",
        "green": "本轮自动核验未发现高置信度问题(P3 部分信号尚未实现,非完整结论)",
    }[rating]

    return Score(p1=p1, p2=p2, p3=p3, rating=rating, headline=headline,
                 notes=p1_notes + p2_notes + p3_notes)
