"""L0 预处理 —— 从论文纯文本中切出参考文献条目。

输入: 论文纯文本(L0 上游 docmd / pypdf 抽取的结果)
输出: List[Reference],每条带原始串、推测类型(J/C/EB/OL/R/N)、抽取出的题名/作者/年份/DOI/URL

设计说明:
- 中文社科论文参考文献格式多样(GB/T 7714),且 PDF 抽取常把序号 [n] 与条目分离。
  本解析器走"鲁棒优先":先尽力切条,抽不准的字段留空,绝不臆造 —— 宁缺勿编。
- 抽取质量本身是 R-001 误报的主要来源,故每条 Reference 带 extraction_quality 标记,
  供下游核验决定是否降级置信度。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional


# 文献类型标识(GB/T 7714):[J]期刊 [C]会议 [M]专著 [D]学位 [R]报告 [N]报纸 [EB/OL]电子
TYPE_PATTERN = re.compile(r"\[(J|C|M|D|R|N|EB/OL|EB|OL|S|P)\]", re.IGNORECASE)
DOI_PATTERN = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
URL_PATTERN = re.compile(r"https?://[^\s,，。]+")
YEAR_PATTERN = re.compile(r"(19|20)\d{2}")
# 条目首部的序号: 行首 [12] 或 12. 或 ［12］
LEADING_INDEX = re.compile(r"^\s*[\[\［]?(\d{1,3})[\]\］]?[\.、]?\s*")


@dataclass
class Reference:
    raw: str                          # 原始条目串
    index: Optional[int] = None       # 文内序号
    ref_type: Optional[str] = None    # J / C / EB/OL / R / N ...
    title: Optional[str] = None
    authors: Optional[str] = None
    year: Optional[int] = None
    doi: Optional[str] = None
    url: Optional[str] = None
    is_chinese: bool = False
    extraction_quality: str = "ok"    # ok | noisy | poor —— 影响下游置信度
    notes: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def _looks_chinese(s: str) -> bool:
    cn = len(re.findall(r"[一-鿿]", s))
    return cn >= 4


def _guess_title(raw: str, ref_type: Optional[str], is_cn: bool) -> Optional[str]:
    """题名启发式:取类型标记前、去掉作者前缀后的题名。抽不准就留空。

    GB/T 7714:中文 `作者，作者，等．题名` 用全角句点 `．` 分隔作者块与题名;
    英文 `Author A, Author B, et al. Title` 用 `. ` 分隔。
    """
    if not ref_type:
        return None
    m = TYPE_PATTERN.search(raw)
    if not m:
        return None
    head = raw[: m.start()].strip()
    if is_cn:
        # 中文:作者块以 `．` 结尾,题名是末一段(作者中可能含 `，` 和 `等`)
        if "．" in head:
            cand = head.rsplit("．", 1)[-1]
        else:
            cand = re.split(r"[.。]\s*", head)[-1]
    else:
        # 英文:按 ". " 切,题名是末段;含 et al. 时取 et al 之后
        if re.search(r"et al\.\s*", head):
            cand = re.split(r"et al\.\s*", head)[-1]
        else:
            parts = re.split(r"[.．]\s+", head)
            cand = parts[-1] if parts else head
    return cand.strip(" .．，,、") or None


# 纯序号块行(PDF 双栏布局把序号 [16][17]… 单独抽成一团),应丢弃
INDEX_ONLY_LINE = re.compile(r"^\s*(?:[\[\［]\d{1,3}[\]\］]\s*)+$")
# 编辑/版式噪声行
NOISE_LINE = re.compile(r"^\s*[（(]\s*(编辑|下转|上接|责任编辑)|^\s*\d{2,4}\s*$")


def parse_references_block(block: str) -> list[Reference]:
    """把一整段参考文献文本切成条目并解析。

    本项目首个样本(中文社科 PDF 双栏)揭示的真实结构:
      - 每条引用基本一行,行内自带类型标记 [J]/[C]/[EB/OL]/[N]/[R]…
      - 序号 [16][17]… 被 PDF 抽取单独挤成块,与条目分离 → 当噪声丢弃
    切分主策略: **以"含类型标记的行"为一条引用**;
    无类型标记的长行可能是续行(题名换行)或弱类型条目,做就近归并/独立成条。
    """
    lines = [ln.rstrip() for ln in block.splitlines() if ln.strip()]
    refs: list[Reference] = []
    buf: list[str] = []

    def flush():
        if not buf:
            return
        raw = " ".join(buf).strip()
        buf.clear()
        if len(raw) < 12:
            return
        _build(raw, None, refs)

    for ln in lines:
        if INDEX_ONLY_LINE.match(ln) or NOISE_LINE.match(ln):
            continue  # 丢弃序号块/版式噪声
        if TYPE_PATTERN.search(ln):
            # 一条完整引用(可能尾随上一条的续行已在 buf)
            buf.append(ln)
            flush()
        else:
            # 续行或弱条目:先攒着,等下一条类型标记行一起 flush
            buf.append(ln)
    flush()

    # 序号:PDF 双栏把原始序号打散且不可靠(96/202 等噪声),统一按出现顺序重编 1..N。
    # 原始抽出的序号(若有)保留在 raw 里供溯源,但 index 以位置为准。
    for i, r in enumerate(refs, 1):
        r.index = i
    return refs


def _build(raw: str, idx_hint: Optional[int], out: list[Reference]) -> None:
    # 去掉混入的"参考文献/References"段标题
    raw = re.sub(r"^\s*(参考文献|References)\s*", "", raw)
    # 剥掉可能的行首序号(仅信任 1..199 范围,排除把年份/页码误当序号)
    lead = LEADING_INDEX.match(raw)
    if lead and int(lead.group(1)) < 200 and (TYPE_PATTERN.search(raw) or len(raw) > 25):
        idx_hint = idx_hint or int(lead.group(1))
        raw = LEADING_INDEX.sub("", raw, count=1)
    ref = Reference(raw=raw, index=idx_hint)
    tm = TYPE_PATTERN.search(raw)
    if tm:
        t = tm.group(1).upper()
        ref.ref_type = "EB/OL" if t in ("EB", "OL", "EB/OL") else t
    dm = DOI_PATTERN.search(raw)
    if dm:
        ref.doi = dm.group(0)
    um = URL_PATTERN.search(raw)
    if um:
        ref.url = um.group(0).rstrip(".")
    ym = YEAR_PATTERN.findall(raw)
    if ym:
        years = [int(a + b) for a, b in [(y, "") for y in []]] if False else None
        all_years = [int(x) for x in re.findall(r"(?:19|20)\d{2}", raw)]
        # 取最早的合理出版年(排除访问日期等,启发式取首个)
        ref.year = all_years[0] if all_years else None
    ref.is_chinese = _looks_chinese(raw)
    ref.title = _guess_title(raw, ref.ref_type, ref.is_chinese)

    # 抽取质量评估
    q = "ok"
    if not ref.ref_type and not ref.doi and not ref.url:
        q = "noisy"
    if not ref.title or len(raw) < 20:
        q = "poor" if q == "noisy" else "noisy"
    ref.extraction_quality = q
    if q != "ok":
        ref.notes.append(f"extraction={q}: 下游核验需对此条降级置信度")
    out.append(ref)


if __name__ == "__main__":
    import sys, json
    txt = open(sys.argv[1], encoding="utf-8").read() if len(sys.argv) > 1 else ""
    refs = parse_references_block(txt)
    print(json.dumps([r.to_dict() for r in refs], ensure_ascii=False, indent=2))
