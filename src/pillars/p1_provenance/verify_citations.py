"""P1 知识来源核验 —— 多源核验引用真实性(CheckIfExist 思路)。

对每条 Reference,查 CrossRef + OpenAlex(均为公开 API,无需 key),
按 R-001(查无实据)/ R-002(标识符劫持)规则给出判定 + 证据 + 置信度。

依赖: requests(若缺,降级为 dry-run,只输出"待联网核验",不阻断流水线)。
中文文献(CNKI 收录)国际库覆盖差,默认走"中文检索策略占位",降级为待人工复核,
避免对中文文献误判 R-001(关键防误报点)。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict
from typing import Optional

try:
    import requests
    _HAS_REQUESTS = True
except Exception:  # pragma: no cover
    _HAS_REQUESTS = False

CROSSREF_API = "https://api.crossref.org/works"
OPENALEX_API = "https://api.openalex.org/works"
DOI_RESOLVE = "https://doi.org/"
UA = "deep-verify/0.1 (academic integrity research; mailto:noreply@example.com)"

# 判定枚举
FOUND = "found"            # 多源命中,存在
SUSPECT = "suspect"        # 疑似查无实据(R-001)
HIJACK = "id_hijack"       # 标识符劫持(R-002)
REVIEW = "needs_review"    # 信息不足/中文/抽取差,待人工
ERROR = "error"            # 网络/依赖问题


@dataclass
class CiteVerdict:
    index: Optional[int]
    title: Optional[str]
    verdict: str
    confidence: str                       # high | medium | low
    rule: Optional[str] = None            # 命中规则号
    evidence: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def _title_match(a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b:
        return False
    norm = lambda s: "".join(ch.lower() for ch in s if ch.isalnum())
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    # 简易包含/重合判定(v1;CALIBRATE: 后续换更稳的相似度)
    return na in nb or nb in na or len(set(na) & set(nb)) / max(len(set(na)), 1) > 0.6


def _query_crossref(title: str) -> Optional[dict]:
    r = requests.get(CROSSREF_API, params={"query.bibliographic": title, "rows": 3},
                     headers={"User-Agent": UA}, timeout=15)
    if r.status_code != 200:
        return None
    items = r.json().get("message", {}).get("items", [])
    for it in items:
        t = (it.get("title") or [""])[0]
        if _title_match(title, t):
            return {"source": "crossref", "matched_title": t, "doi": it.get("DOI")}
    return {"source": "crossref", "matched_title": None}


def _query_openalex(title: str) -> Optional[dict]:
    r = requests.get(OPENALEX_API, params={"search": title, "per-page": 3},
                     headers={"User-Agent": UA}, timeout=15)
    if r.status_code != 200:
        return None
    for it in r.json().get("results", []):
        t = it.get("title") or ""
        if _title_match(title, t):
            return {"source": "openalex", "matched_title": t, "id": it.get("id")}
    return {"source": "openalex", "matched_title": None}


def _resolve_doi(doi: str) -> dict:
    """R-002: DOI 是否真实解析,且落地题名是否与引文一致。"""
    try:
        r = requests.get(CROSSREF_API + "/" + doi, headers={"User-Agent": UA}, timeout=15)
        if r.status_code == 404:
            return {"resolved": False}
        if r.status_code == 200:
            t = (r.json().get("message", {}).get("title") or [""])[0]
            return {"resolved": True, "title": t}
    except Exception as e:
        return {"resolved": None, "error": str(e)}
    return {"resolved": None}


def verify_one(ref) -> CiteVerdict:
    """ref: preprocess.parse_references.Reference"""
    v = CiteVerdict(index=ref.index, title=ref.title, verdict=REVIEW, confidence="low")

    if not _HAS_REQUESTS:
        v.verdict = REVIEW
        v.evidence.append("requests 未安装,dry-run:未实际联网核验")
        return v

    # 抽取质量差 → 不冒险判 R-001,直接待复核(防误报)
    if ref.extraction_quality == "poor" or not ref.title:
        v.evidence.append(f"抽取质量={ref.extraction_quality},题名不可靠,不做存在性判定")
        return v

    # 中文文献:国际库覆盖差,默认待人工(CNKI 检索 v1 占位)
    if ref.is_chinese and ref.ref_type in (None, "J", "C", "M", "D", "N"):
        v.evidence.append("中文文献,CrossRef/OpenAlex 覆盖有限;CNKI 核验待接入 → 待人工复核")
        return v

    # R-002: 先核 DOI
    if ref.doi:
        d = _resolve_doi(ref.doi)
        if d.get("resolved") is False:
            v.verdict, v.confidence, v.rule = HIJACK, "medium", "R-002"
            v.evidence.append(f"DOI {ref.doi} 解析失败(404)")
            return v
        if d.get("resolved") and d.get("title") and not _title_match(ref.title, d["title"]):
            v.verdict, v.confidence, v.rule = HIJACK, "high", "R-002"
            v.evidence.append(f"DOI 指向不同文献: 落地题名='{d['title']}' ≠ 引文题名='{ref.title}'")
            return v

    # R-001: 多源存在性核验
    hits, sources_checked = [], []
    for fn in (_query_crossref, _query_openalex):
        try:
            res = fn(ref.title)
            sources_checked.append(fn.__name__)
            if res and res.get("matched_title"):
                hits.append(res)
        except Exception as e:
            v.evidence.append(f"{fn.__name__} 查询异常: {e}")
        time.sleep(0.3)  # 礼貌限速

    if hits:
        v.verdict, v.confidence = FOUND, "high"
        v.evidence += [f"{h['source']} 命中: {h['matched_title']}" for h in hits]
    else:
        # 仅 2 源,按 R-001 置信度规则:2 源无匹配 → medium(非 high,留余地)
        v.verdict, v.confidence, v.rule = SUSPECT, "medium", "R-001"
        v.evidence.append(f"已查 {len(sources_checked)} 源({','.join(sources_checked)})均无题名匹配 → 疑似查无实据")
        v.evidence.append("注意: 仅 2 源,未达 R-001 高置信度(需≥3源),且可能为弱索引类型,建议人工复核")
    return v


def verify_all(refs) -> list[CiteVerdict]:
    return [verify_one(r) for r in refs]


if __name__ == "__main__":
    import sys, json
    sys.path.insert(0, __file__.rsplit("/src/", 1)[0] + "/src")
    from preprocess.parse_references import parse_references_block
    txt = open(sys.argv[1], encoding="utf-8").read()
    refs = parse_references_block(txt)
    verdicts = verify_all(refs)
    print(json.dumps([v.to_dict() for v in verdicts], ensure_ascii=False, indent=2))
