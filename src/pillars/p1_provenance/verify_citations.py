"""P1 知识来源核验 —— 多源核验引用真实性(CheckIfExist 思路)。

对每条 Reference,查 CrossRef + OpenAlex(均为公开 API,无需 key),
按 R-001(查无实据)/ R-002(标识符劫持)规则给出判定 + 证据 + 置信度。

依赖: requests(若缺,降级为 dry-run,只输出"待联网核验",不阻断流水线)。
中文文献(CNKI 收录)国际库覆盖差,默认走"中文检索策略占位",降级为待人工复核,
避免对中文文献误判 R-001(关键防误报点)。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

try:
    import requests
    _HAS_REQUESTS = True
except Exception:  # pragma: no cover
    _HAS_REQUESTS = False

CROSSREF_API = "https://api.crossref.org/works"
OPENALEX_API = "https://api.openalex.org/works"
SEMANTIC_API = "https://api.semanticscholar.org/graph/v1/paper/search"
DOI_RESOLVE = "https://doi.org/"
UA = "deep-verify/0.1 (academic integrity research; mailto:noreply@example.com)"
TIMEOUT = 8          # CALIBRATE: 单次请求超时(秒);并发后总时长由最慢源决定
MAX_WORKERS = 6      # P1 引用核验并发度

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


import re as _re

# CALIBRATE: 题名相似度阈值。0.55 用于杀掉 OpenAlex 的宽匹配误报(如 AI literacy→Pediatrics),
# 同时容忍大小写/标点/词序差异。校准依据见 cases/ai_literacy.md [P0]。
_SIM_THRESHOLD = 0.55


def _tokens(s: str) -> set[str]:
    """英文按词切,CJK 按 bigram 切(无词边界),合并成 token 集合。"""
    s = s.lower()
    cjk = _re.findall(r"[一-鿿]", s)
    bigrams = {cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)}
    words = set(_re.findall(r"[a-z0-9]+", s))
    # 丢极常见停用词,避免靠 the/and/of 凑相似度
    stop = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "with", "an"}
    words -= stop
    return bigrams | words


def _similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    # 用较小集合做分母:子串/截断题名(数据库常截断)也能高分,但要求覆盖充分
    return inter / min(len(ta), len(tb))


def _title_match(a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b:
        return False
    return _similarity(a, b) >= _SIM_THRESHOLD


def _best_match(source: str, title: str, candidates: list[str]) -> dict:
    """从候选题名里挑相似度最高且过阈值的一条;附带相似度供报告显示。"""
    best_t, best_s = None, 0.0
    for t in candidates:
        s = _similarity(title, t or "")
        if s > best_s:
            best_t, best_s = t, s
    if best_t and best_s >= _SIM_THRESHOLD:
        return {"source": source, "matched_title": best_t, "sim": round(best_s, 2)}
    return {"source": source, "matched_title": None,
            "near": best_t, "near_sim": round(best_s, 2)}


def _query_crossref(title: str) -> Optional[dict]:
    r = requests.get(CROSSREF_API, params={"query.bibliographic": title, "rows": 3},
                     headers={"User-Agent": UA}, timeout=TIMEOUT)
    if r.status_code != 200:
        return None
    cands = [(it.get("title") or [""])[0] for it in r.json().get("message", {}).get("items", [])]
    return _best_match("crossref", title, cands)


def _query_openalex(title: str) -> Optional[dict]:
    r = requests.get(OPENALEX_API, params={"search": title, "per-page": 3},
                     headers={"User-Agent": UA}, timeout=TIMEOUT)
    if r.status_code != 200:
        return None
    cands = [it.get("title") or "" for it in r.json().get("results", [])]
    return _best_match("openalex", title, cands)


def _query_semanticscholar(title: str) -> Optional[dict]:
    r = requests.get(SEMANTIC_API, params={"query": title, "limit": 3, "fields": "title"},
                     headers={"User-Agent": UA}, timeout=TIMEOUT)
    if r.status_code != 200:  # S2 无 key 时常 429,视为该源不可用(不计入"无匹配")
        return None
    cands = [it.get("title") or "" for it in r.json().get("data", [])]
    return _best_match("semanticscholar", title, cands)


_SOURCES = (_query_crossref, _query_openalex, _query_semanticscholar)


def _resolve_doi(doi: str) -> dict:
    """R-002: DOI 是否真实解析,且落地题名是否与引文一致。"""
    try:
        r = requests.get(CROSSREF_API + "/" + doi, headers={"User-Agent": UA}, timeout=TIMEOUT)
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

    # 中文文献:走可插拔中文核验策略(DOI→OpenAlex→一键检索兜底),不再一刀切待人工
    if ref.is_chinese and ref.ref_type in (None, "J", "C", "M", "D", "N"):
        import os as _os, sys as _sys
        _sys.path.insert(0, _os.path.dirname(__file__))
        from verify_chinese import verify_chinese
        res = verify_chinese(ref, _title_match)
        v.verdict, v.confidence = res["verdict"], res["confidence"]
        v.evidence += res["evidence"]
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

    # R-001: 多源存在性核验。区分"该源明确无匹配" vs "该源不可达(None)"——
    # 只有"可达且无匹配"的源才计入证伪;不可达的源不能拿来当查无实据(防误报)。
    hits, miss_sources, unreachable, near = [], [], [], []
    for fn in _SOURCES:
        name = fn.__name__.replace("_query_", "")
        try:
            res = fn(ref.title)
        except Exception as e:
            unreachable.append(name)
            v.evidence.append(f"{name} 查询异常: {str(e)[:60]}")
            continue
        if res is None:
            unreachable.append(name)
        elif res.get("matched_title"):
            hits.append(res)
        else:
            miss_sources.append(name)
            if res.get("near"):
                near.append(f"{name} 近似但未过阈值: '{res['near']}'(sim={res.get('near_sim')})")

    if hits:
        v.verdict, v.confidence = FOUND, "high"
        v.evidence += [f"{h['source']} 命中(sim={h.get('sim')}): {h['matched_title']}" for h in hits]
        return v

    # 无命中:按可达且无匹配的源数定置信度(R-001 置信度规则)
    n_miss = len(miss_sources)
    v.verdict, v.rule = SUSPECT, "R-001"
    if n_miss >= 3:
        v.confidence = "high"
        v.evidence.append(f"已查 {n_miss} 源({','.join(miss_sources)})均无题名匹配 → 高置信度查无实据")
    elif n_miss >= 1:
        v.confidence = "medium" if n_miss == 2 else "low"
        v.evidence.append(f"{n_miss} 个可达源({','.join(miss_sources)})无匹配;"
                          f"{len(unreachable)} 源不可达({','.join(unreachable) or '无'}) → 疑似,建议人工复核")
    else:
        v.verdict, v.confidence = REVIEW, "low"
        v.evidence.append(f"所有源均不可达({','.join(unreachable)}),无法核验 → 待重试/人工")
    v.evidence += near
    return v


def verify_all(refs, max_workers: int = MAX_WORKERS) -> list[CiteVerdict]:
    """并发核验。保持输入顺序返回。"""
    if not _HAS_REQUESTS:
        return [verify_one(r) for r in refs]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        return list(ex.map(verify_one, refs))


if __name__ == "__main__":
    import sys, json
    sys.path.insert(0, __file__.rsplit("/src/", 1)[0] + "/src")
    from preprocess.parse_references import parse_references_block
    txt = open(sys.argv[1], encoding="utf-8").read()
    refs = parse_references_block(txt)
    verdicts = verify_all(refs)
    print(json.dumps([v.to_dict() for v in verdicts], ensure_ascii=False, indent=2))
