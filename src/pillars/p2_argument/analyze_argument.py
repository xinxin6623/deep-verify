"""P2 论据严谨性 —— LLM 抽论证图谱 + 规则检测断链/谬误/矛盾。

思路(对应 docs/framework.md §P2、graphify 规划):
  1. 把正文分块喂给 claude CLI(headless,复用本机登录,无需 API key),
     抽成论证单元图: claims(论点) / evidence(论据) / issues(LLM 初判的逻辑问题)。
  2. 在图上跑确定性规则:
     - 断链: 类型为 conclusion/subclaim 的论点,无任何 evidence.supports 指向它 → unsupported
     - LLM 标注的 issues 直接纳入(因果谬误/以偏概全/矛盾等)
  3. 每条 finding 带证据 + 置信度。LLM 判断本身可能出错,故 P2 的 issue 默认 confidence=medium,
     不作 P1 那样的硬伤红灯(见 aggregate),需人工复核。

降级: claude CLI 不可用 / 超时 → 返回 not_implemented 占位,不阻断流水线。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field, asdict
from typing import Optional

CLAUDE_BIN = shutil.which("claude")
# CALIBRATE: 单块字符上限;社科综述正文一般几千字,分 2-3 块。
CHUNK_CHARS = 4000
CLI_TIMEOUT = 120

_PROMPT = (
    "你是严格的学术论证结构分析器。把下面这段学术正文抽成论证单元图,"
    "**只输出 JSON,不要任何解释或 markdown 围栏**。格式:\n"
    '{"claims":[{"id":"c1","text":"...","type":"thesis|subclaim|conclusion"}],'
    '"evidence":[{"id":"e1","text":"...","supports":"c1"}],'
    '"issues":[{"type":"hasty_generalization|causal_fallacy|unsupported|'
    'contradiction|circular|appeal_to_authority","target":"c2",'
    '"target_text":"被指控论点的原文片段(≤30字,用于跨次对齐)","why":"..."}]}\n'
    "只标注**确有把握**的逻辑问题;没有问题就给空 issues 数组。正文:\n"
)

# CALIBRATE: 投票参数。跑 SAMPLES 次,issue 命中 ≥ VOTE_MIN 次才保留(稳定性=可信度)。
SAMPLES = 3
VOTE_MIN = 2

ISSUE_CN = {
    "hasty_generalization": "以偏概全", "causal_fallacy": "因果谬误/因果倒置",
    "unsupported": "论点无据支撑(断链)", "contradiction": "自相矛盾",
    "circular": "循环论证", "appeal_to_authority": "诉诸权威",
}


@dataclass
class ArgFinding:
    check: str
    verdict: str            # flag | clean | not_implemented
    confidence: str
    evidence: list = field(default_factory=list)
    rule: Optional[str] = None
    def to_dict(self): return asdict(self)


def _strip_fence(s: str) -> str:
    s = s.strip()
    m = re.search(r"\{.*\}", s, re.DOTALL)
    return m.group(0) if m else s


def _call_llm(text: str) -> Optional[dict]:
    if not CLAUDE_BIN:
        return None
    try:
        p = subprocess.run(
            [CLAUDE_BIN, "-p", _PROMPT + text],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=CLI_TIMEOUT,
        )
        if p.returncode != 0:
            return None
        return json.loads(_strip_fence(p.stdout))
    except (subprocess.TimeoutExpired, json.JSONDecodeError, Exception):
        return None


def _chunks(text: str, n: int = CHUNK_CHARS):
    paras, buf, size = text.split("\n"), [], 0
    for p in paras:
        if size + len(p) > n and buf:
            yield "\n".join(buf); buf, size = [], 0
        buf.append(p); size += len(p)
    if buf:
        yield "\n".join(buf)


_CITE_MARK = re.compile(r"[\[\［]\d{1,3}[\]\］]")


def _detect_broken_links(graph: dict, source_text: str = "") -> list[ArgFinding]:
    """断链检测:结论/子论点无 evidence 指向。

    **关键防误报(校准自 ai_literacy 综述)**:综述的论点大量靠 `[n]` 引用文献支撑,
    不靠正文 evidence 句。故只有论点在原文中**邻近也无引用标记**时,才算真断链;
    否则视为"靠引用支撑",不报。这把综述断链误报从十几条降到真正无据的少数。
    并且只报 conclusion(结论性论断),subclaim 容忍度更高。
    """
    supported = {e.get("supports") for e in graph.get("evidence", [])}
    out = []
    for c in graph.get("claims", []):
        if c.get("type") != "conclusion" or c.get("id") in supported:
            continue
        ctext = c.get("text", "")
        # 在原文里定位该论点附近是否有引用标记
        pos = source_text.find(ctext[:15]) if ctext else -1
        if pos >= 0:
            window = source_text[max(0, pos - 30): pos + len(ctext) + 60]
            if _CITE_MARK.search(window):
                continue  # 有引用锚点 → 不算断链
        already = any(i.get("target") == c.get("id") and i.get("type") == "unsupported"
                      for i in graph.get("issues", []))
        if not already:
            out.append(ArgFinding(
                check="argument_chain", verdict="flag", confidence="low",
                rule="P2-unsupported",
                evidence=[f"结论性论点「{ctext[:50]}」既无正文论据也无引用支撑(疑似断链)"],
            ))
    return out


def _issue_key(issue: dict) -> tuple:
    """跨次对齐用的指纹:类型 + target_text 的字符集合(容忍措辞微差)。
    论点 id 每次不同,故用 target_text;再退化用 why 的前若干字。"""
    t = issue.get("type", "")
    anchor = (issue.get("target_text") or issue.get("why", ""))[:30]
    sig = "".join(sorted(ch for ch in anchor if ch.isalnum()))[:20]
    return (t, sig)


def _vote_chunk(chunk: str, samples: int, vote_min: int):
    """对一个 chunk 跑 samples 次,返回 (达标 issues, 代表性 graph, 成功次数)。"""
    from collections import defaultdict
    tally = defaultdict(list)   # key -> [issue dict, ...]
    last_graph, ok = None, 0
    for _ in range(samples):
        g = _call_llm(chunk)
        if not g:
            continue
        ok += 1
        last_graph = g
        seen = set()
        for iss in g.get("issues", []):
            k = _issue_key(iss)
            if k in seen:        # 同次内去重
                continue
            seen.add(k)
            tally[k].append(iss)
    # 只保留命中 ≥ vote_min 次的(稳定=可信)
    survivors = [(k, v) for k, v in tally.items() if len(v) >= vote_min]
    return survivors, last_graph, ok


def analyze(body_text: str | None = None,
            samples: int = SAMPLES, vote_min: int = VOTE_MIN) -> list[ArgFinding]:
    if not body_text:
        return [ArgFinding("argument", "not_implemented", "low", ["未提供正文,P2 跳过"])]
    if not CLAUDE_BIN:
        return [ArgFinding("argument", "not_implemented", "low",
                           ["claude CLI 不可用,P2 论证分析跳过。见 docs/framework.md §P2"])]

    findings: list[ArgFinding] = []
    total_ok = 0
    n_claims = 0
    for chunk in _chunks(body_text):
        survivors, graph, ok = _vote_chunk(chunk, samples, vote_min)
        total_ok += ok
        if graph:
            n_claims += len(graph.get("claims", []))
        for key, votes in survivors:
            t = key[0]
            rep = votes[0]                       # 代表样本
            n = len(votes)
            # 置信度按复现率:全中→较稳;刚过线→留余地。但 P2 上限仍 medium(LLM 仍可能集体错)
            conf = "medium" if n >= samples else "low"
            findings.append(ArgFinding(
                check="logical_fallacy", verdict="flag", confidence=conf, rule=f"P2-{t}",
                evidence=[f"{ISSUE_CN.get(t, t)}(复现 {n}/{samples} 次): "
                          f"针对「{rep.get('target_text') or rep.get('target','')}」—— {rep.get('why','')}"],
            ))
        # 断链检测对代表 graph 跑一次(确定性,无需投票),传入 chunk 原文做引用锚点检查
        if graph:
            findings += _detect_broken_links(graph, chunk)

    if total_ok == 0:
        return [ArgFinding("argument", "not_implemented", "low",
                           ["LLM 调用均失败/超时,P2 本次未产出"])]
    if not findings:
        findings.append(ArgFinding(
            "argument", "clean", "low",
            [f"抽取约 {n_claims} 论点,{samples} 次采样投票后未发现稳定的论证缺陷"]))
    return findings


if __name__ == "__main__":
    import sys
    txt = open(sys.argv[1], encoding="utf-8").read()
    for f in analyze(txt):
        print(f.verdict, f.confidence, f.rule, "|", "; ".join(f.evidence)[:200])
