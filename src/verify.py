#!/usr/bin/env python3
"""deep-verify 主编排 —— 全自动学术验证工具入口。

用法:
    python3 src/verify.py <paper.pdf|.txt|.md> [--id PAPER_ID] [--out reports/]

流水线: L0 抽取 → 切参考文献 → P1 多源核验 / P2 / P3 → L2 聚合 → L3 报告
"""
from __future__ import annotations
import argparse, os, sys, re

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from preprocess.parse_references import parse_references_block, Reference
from pillars.p1_provenance.verify_citations import verify_all
from pillars.p2_argument.analyze_argument import analyze as p2_analyze
from pillars.p3_ai_signature.detect_signature import detect as p3_detect
from scoring.aggregate import aggregate
from report.render import render


def extract_text(path: str) -> str:
    if path.lower().endswith((".txt", ".md")):
        return open(path, encoding="utf-8").read()
    if path.lower().endswith(".pdf"):
        try:
            from pypdf import PdfReader
        except ImportError:
            sys.exit("需要 pypdf 抽取 PDF: python3 -m pip install pypdf "
                     "-i https://pypi.tuna.tsinghua.edu.cn/simple")
        r = PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in r.pages)
    sys.exit(f"暂不支持的格式: {path}(支持 .pdf/.txt/.md;.docx 可先用 docmd 转 md)")


def split_refs_block(full_text: str) -> str:
    """启发式定位参考文献段:从最后一处密集 [n] 序号区往后取。
    v1 简化:取全文后 40% 作为候选 refs 区(社科论文 refs 通常在尾部)。
    CALIBRATE: 后续接 docmd 结构化输出后改为精确定位'参考文献'标题。
    """
    n = len(full_text)
    tail = full_text[int(n * 0.55):]
    # 若能找到"参考文献"显式标题,从那里切
    m = re.search(r"参考文献|References", full_text)
    if m:
        tail = full_text[m.start():]
    return tail


def strip_frontmatter(body: str) -> str:
    """剥掉摘要/关键词前置块,P2 从正文实质论证开始分析。

    摘要是全文结论的无据浓缩,直接喂 P2 会制造大量假"断链"。
    启发式:从第一个章节标题(如 '1 '、'一、'、'引言')或关键词之后开始。
    CALIBRATE: 接 docmd 结构化后改为按标题层级精确切。
    """
    # 优先从关键词块之后切
    m = re.search(r"\[?\s*关键词\s*\]?[^\n]*\n", body)
    if m:
        return body[m.end():]
    # 否则从首个一级章节标题切
    m = re.search(r"\n\s*(1\s+[^\n]{2,30}|一[、.][^\n]{2,30}|引\s*言)\n", body)
    if m:
        return body[m.start():]
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paper")
    ap.add_argument("--id", default=None)
    ap.add_argument("--out", default=os.path.join(HERE, "..", "reports"))
    args = ap.parse_args()

    paper_id = args.id or os.path.splitext(os.path.basename(args.paper))[0]
    text = extract_text(args.paper)
    refs_block = split_refs_block(text)
    refs = parse_references_block(refs_block)

    # P2 只看正文:去掉参考文献区 + 摘要/关键词(摘要是无据的结论浓缩,会制造假断链)
    refs_start = text.find(refs_block) if refs_block else -1
    body = text[:refs_start] if refs_start > 0 else text
    body = strip_frontmatter(body)

    print(f"[L0] 抽取 {len(text)} 字符,切出 {len(refs)} 条参考文献", file=sys.stderr)
    print(f"[L1] P1 多源核验中(CrossRef/OpenAlex/S2)…", file=sys.stderr)
    p1 = verify_all(refs)
    print(f"[L1] P2 论证结构分析中(LLM)…", file=sys.stderr)
    p2 = p2_analyze(body)
    p3 = p3_detect(text, p1_verdicts=p1)
    score = aggregate(p1, p2, p3)

    report = render(paper_id, score, p1, p2, p3,
                    meta={"refs_parsed": len(refs), "rating": score.rating})
    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, f"{paper_id}.md")
    open(out_path, "w", encoding="utf-8").write(report)
    print(f"[L3] 报告已写出: {out_path}", file=sys.stderr)
    print(f"\n总评级: {score.rating.upper()} | P1={score.p1} P2={score.p2} P3={score.p3}")


if __name__ == "__main__":
    main()
