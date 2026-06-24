"""P1 中文文献核验 —— 可插拔策略。

现状:CNKI/万方/维普均无开放 API,直接抓取脆弱且涉 ToS。本模块遵循"宁缺勿编":
不伪造一个做不到的"已核实",而是:
  1. 尽力用可得手段做存在性核验(DOI 解析、OpenAlex 中文题名检索 —— 部分中文期刊已被收录);
  2. 核不到时,产出**结构化的待人工项 + 一键检索 URL**(CNKI/百度学术/读秀),让人工核验成本降到一次点击。

策略可插拔:未来接入 NSTL / 百度学术 / 万方 等数据源时,加一个 strategy 函数注册即可,不改主流程。
"""
from __future__ import annotations
import urllib.parse
from typing import Optional

try:
    import requests
    _HAS_REQUESTS = True
except Exception:
    _HAS_REQUESTS = False

OPENALEX_API = "https://api.openalex.org/works"
CROSSREF_API = "https://api.crossref.org/works"
UA = "deep-verify/0.1 (academic integrity research)"
TIMEOUT = 8


def search_urls(title: str) -> dict:
    """生成人工一键核验链接。"""
    q = urllib.parse.quote(title)
    return {
        "CNKI": f"https://kns.cnki.net/kns8s/defaultresult/index?kw={q}",
        "百度学术": f"https://xueshu.baidu.com/s?wd={q}",
        "读秀": f"https://www.duxiu.com/search.jsp?sw={q}",
    }


def _openalex_cn(title: str, sim_fn) -> Optional[dict]:
    """OpenAlex 收录了部分中文期刊,值得一试(命中即可确认存在)。"""
    if not _HAS_REQUESTS:
        return None
    try:
        r = requests.get(OPENALEX_API, params={"search": title, "per-page": 3},
                         headers={"User-Agent": UA}, timeout=TIMEOUT)
        if r.status_code != 200:
            return None
        for it in r.json().get("results", []):
            t = it.get("title") or ""
            if sim_fn(title, t):
                return {"source": "openalex", "matched_title": t}
    except Exception:
        return None
    return None


def verify_chinese(ref, sim_fn) -> dict:
    """返回 dict(供主核验器组装 CiteVerdict):
       {verdict, confidence, evidence:[...]}。
    verdict ∈ found | needs_review(中文核验不轻易下 suspect,避免对弱覆盖文献误判)。
    """
    ev = []
    # 1) 有 DOI 先解析(部分中文期刊有 DOI)
    if ref.doi and _HAS_REQUESTS:
        try:
            r = requests.get(CROSSREF_API + "/" + ref.doi,
                             headers={"User-Agent": UA}, timeout=TIMEOUT)
            if r.status_code == 200:
                t = (r.json().get("message", {}).get("title") or [""])[0]
                ev.append(f"DOI 解析成功: {t}")
                return {"verdict": "found", "confidence": "high", "evidence": ev}
        except Exception:
            pass

    # 2) OpenAlex 中文题名检索
    if ref.title:
        hit = _openalex_cn(ref.title, sim_fn)
        if hit:
            ev.append(f"openalex 命中: {hit['matched_title']}")
            return {"verdict": "found", "confidence": "medium", "evidence": ev}

    # 3) 兜底:结构化待人工 + 一键检索链接(不伪造结论)
    urls = search_urls(ref.title or ref.raw[:40])
    ev.append("国际库未覆盖,CNKI/万方无开放 API → 待人工一键核验:")
    ev += [f"  {k}: {u}" for k, u in urls.items()]
    return {"verdict": "needs_review", "confidence": "low", "evidence": ev}
