"""L3 报告渲染 —— 输出 Markdown 验证报告。"""
from __future__ import annotations
from datetime import date

EMOJI = {"green": "🟢", "yellow": "🟡", "red": "🔴"}
VERDICT_CN = {
    "found": "✅ 已核实", "suspect": "⚠️ 疑似查无实据", "id_hijack": "⚠️ 标识符劫持",
    "needs_review": "🔍 待人工复核", "error": "❌ 核验出错",
}


def render(paper_id, score, p1_verdicts, p2_findings, p3_findings, meta=None) -> str:
    meta = meta or {}
    L = []
    L.append(f"# 深度验证报告 · {paper_id}")
    L.append(f"\n> 生成: {date.today()} · 体系: deep-verify v0.1 · 见 docs/framework.md\n")
    if meta:
        L.append("**论文信息**: " + " / ".join(f"{k}={v}" for k, v in meta.items()) + "\n")

    L.append(f"## 总评级 {EMOJI[score.rating]} {score.rating.upper()}")
    L.append(f"\n{score.headline}\n")
    L.append("| 支柱 | 得分 | 说明 |")
    L.append("|---|---|---|")
    L.append(f"| P1 知识来源 | {score.p1} | 多源引用核验(CrossRef/OpenAlex/S2)+中文一键核验 |")
    L.append(f"| P2 论据严谨 | {score.p2} | LLM 论证图谱 + 断链/逻辑谬误 |")
    L.append(f"| P3 AI 特征 | {score.p3} | 幻觉率/伪精确/概念空转(模板化待实现) |")
    L.append("\n**聚合说明**")
    for n in score.notes:
        L.append(f"- {n}")

    L.append("\n## P1 · 逐条引用核验")
    L.append("| # | 判定 | 置信 | 命中规则 | 题名 / 摘要证据 |")
    L.append("|---|---|---|---|---|")
    manual = []  # 收集含一键检索链接的待人工项,单列清单
    for v in p1_verdicts:
        # 表格里证据去掉长 URL 行,保持可读;URL 收进 manual 清单
        ev_lines = [e for e in v.evidence if "http" not in e]
        ev = " ; ".join(ev_lines)[:140].replace("\n", " ")
        title = (v.title or "")[:36]
        L.append(f"| {v.index or '?'} | {VERDICT_CN.get(v.verdict, v.verdict)} | "
                 f"{v.confidence} | {v.rule or '-'} | {title} — {ev} |")
        url_lines = [e.strip() for e in v.evidence if "http" in e]
        if url_lines:
            manual.append((v.index, v.title or "", url_lines))

    if manual:
        L.append(f"\n### 待人工一键核验清单({len(manual)} 条,多为中文文献)")
        L.append("> 国际库未覆盖、CNKI/万方无开放 API。点击任一链接即可核验该文献是否真实存在。\n")
        for idx, title, urls in manual:
            L.append(f"**[{idx}] {title[:50]}**")
            for u in urls:
                # 把 "CNKI: http..." 渲染成 markdown 链接
                if ": http" in u:
                    name, link = u.split(": ", 1)
                    L.append(f"- [{name.strip()}]({link.strip()})")
            L.append("")

    L.append("\n## P2 · 论据严谨性(论证图谱 + 逻辑缺陷)")
    p2_flags = [f for f in p2_findings if getattr(f, "verdict", "") == "flag"]
    # 真逻辑谬误(因果/以偏概全/矛盾/诉诸权威…)优先;断链(综述常见)单列为次要
    fallacies = [f for f in p2_flags if (f.rule or "") != "P2-unsupported"]
    unsupported = [f for f in p2_flags if (f.rule or "") == "P2-unsupported"]
    if fallacies:
        L.append(f"**逻辑谬误 {len(fallacies)} 条**(LLM 投票复现,须人工复核):\n")
        for f in fallacies:
            L.append(f"- `{f.rule or f.check}`: {'; '.join(f.evidence)}")
    if unsupported:
        L.append(f"\n**疑似断链 {len(unsupported)} 条**(结论性论断缺就地论据/引用;综述类常见,优先级低):\n")
        for f in unsupported:
            L.append(f"- {'; '.join(f.evidence)}")
    if not p2_flags:
        for f in p2_findings:
            L.append(f"- **{f.check}** [{f.verdict}/{f.confidence}]: {'; '.join(f.evidence)}")

    L.append("\n## P3 · AI 生成特征")
    mark = {"flag": "⚠️", "clean": "✅", "not_implemented": "🚧"}
    for f in p3_findings:
        vd = getattr(f, "verdict", "")
        m = mark.get(vd, "·")
        # 展示所有实质信号(含阴性结论);占位项也保留一行以示"该信号尚未实现"
        L.append(f"- {m} **{f.signal}** [{f.confidence}] {f.rule or ''}: {'; '.join(f.evidence)}")

    L.append("\n---")
    L.append("\n> ⚠️ 本报告为自动核验初判,**非终审结论**。所有 `⚠️/🔍` 项须人工复核;")
    L.append("> 中文文献国际库覆盖有限,`待人工复核`不等于有问题。P3 模板化信号尚未实现。")
    return "\n".join(L)
