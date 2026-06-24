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
    'contradiction|circular|appeal_to_authority","target":"c2","why":"..."}]}\n'
    "只标注**确有把握**的逻辑问题;没有问题就给空 issues 数组。正文:\n"
)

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


def _detect_broken_links(graph: dict) -> list[ArgFinding]:
    """确定性规则:结论/子论点无任何 evidence 指向 → 断链。"""
    supported = {e.get("supports") for e in graph.get("evidence", [])}
    out = []
    for c in graph.get("claims", []):
        if c.get("type") in ("conclusion", "subclaim") and c.get("id") not in supported:
            # 若 LLM 已在 issues 标了 unsupported,避免重复
            already = any(i.get("target") == c.get("id") and i.get("type") == "unsupported"
                          for i in graph.get("issues", []))
            if not already:
                out.append(ArgFinding(
                    check="argument_chain", verdict="flag", confidence="medium",
                    rule="P2-unsupported",
                    evidence=[f"论点「{c.get('text','')[:50]}」无任何论据支撑(图中无 evidence 指向)"],
                ))
    return out


def analyze(body_text: str | None = None) -> list[ArgFinding]:
    if not body_text:
        return [ArgFinding("argument", "not_implemented", "low",
                           ["未提供正文,P2 跳过"])]
    if not CLAUDE_BIN:
        return [ArgFinding("argument", "not_implemented", "low",
                           ["claude CLI 不可用,P2 论证分析跳过。见 docs/framework.md §P2"])]

    findings: list[ArgFinding] = []
    merged = {"claims": [], "evidence": [], "issues": []}
    got_any = False
    for chunk in _chunks(body_text):
        g = _call_llm(chunk)
        if not g:
            continue
        got_any = True
        for k in merged:
            merged[k] += g.get(k, [])

    if not got_any:
        return [ArgFinding("argument", "not_implemented", "low",
                           ["LLM 调用均失败/超时,P2 本次未产出"])]

    # LLM 标注的逻辑问题
    for i in merged["issues"]:
        t = i.get("type", "")
        findings.append(ArgFinding(
            check="logical_fallacy", verdict="flag", confidence="medium",
            rule=f"P2-{t}",
            evidence=[f"{ISSUE_CN.get(t, t)}: 针对「{i.get('target','')}」—— {i.get('why','')}"],
        ))
    # 确定性断链检测
    findings += _detect_broken_links(merged)

    if not findings:
        findings.append(ArgFinding(
            "argument", "clean", "low",
            [f"抽取 {len(merged['claims'])} 论点/{len(merged['evidence'])} 论据,未发现明显论证缺陷"]))
    return findings


if __name__ == "__main__":
    import sys
    txt = open(sys.argv[1], encoding="utf-8").read()
    for f in analyze(txt):
        print(f.verdict, f.confidence, f.rule, "|", "; ".join(f.evidence)[:200])
