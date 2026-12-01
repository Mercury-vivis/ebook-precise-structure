#!/usr/bin/env python3
# check_claims.py —— 闸C：主张忠实度体检（Q1）
#
# 干什么：把笔记（notes/*.md，或已编译的 01）里的每条「主张」拆出来，回 03 干净正文里
#   找它在本页/邻页的支撑原句；找不到的，就是「这条主张在书里没有落点」。
#
# 为什么需要（实测）：闸A 测「读得通不通」、闸B 测「改的字有没有记账」，两者都不回答
#   「笔记说的这句话，书里到底有没有」。于是「正确的废话」与「过度概括」全都不违规——
#   一条主张写成「曹操重视战略防御」也完全合规，可它既引不出原文、也撑不住讲稿。
#
# 判定三档（都是**字面**判定，不是语义判定，措辞须如实）：
#   ✅ 有据    声明页（或邻页）找到与本条共享 ≥2 个实体的句子
#   ⚠️ 弱据    找到，但只共享 1 个实体——可能是概括过度，也可能是换了说法
#   ❌ 无据    声明页与邻页都找不到共享实体的句子
#
#   注意：无据 ≠ 主张错。三种正当成因：① 一句话概括跨了多页；② 它是精读者的推断
#   （按 SKILL §6.7 本该带 `〔C 推断〕`）；③ 概括过度。三条都该人看一眼再定性。
#
# 用法：
#   python check_claims.py --out <交付目录> [--work <work>] [--report <路径>] [--root <父目录>]
#   python check_claims.py --out <交付> --threshold 5       # 无据率超阈值则退出码 1
#
# 退出码：0 = 正常（或未设阈值）；1 = 设了 --threshold 且无据率超标；2 = 输入不可用。

import os, sys, re, glob, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_text_cn, read_delivery03, page_blocks_by_book  # noqa: E402
from _argue import extract_claims, find_evidence, _near_pages  # noqa: E402


def _deliv_prefix(out):
    """从交付目录推前置：目录名本身即前缀（五件命名规则），无须猜。"""
    return os.path.basename(os.path.normpath(out))


def _load_claims(out, work):
    """优先读 notes（未编译的原始笔记，最真实）；无 notes 时退回已编译的 01。"""
    claims = []
    src = "notes"
    if work:
        notes = sorted(glob.glob(os.path.join(work, "notes", "*.md")))
        if notes:
            for i, nf in enumerate(notes, 1):
                m = re.match(r"^(\d+)", os.path.basename(nf))
                dno = int(m.group(1)) if m else i
                claims += extract_claims(read_text_cn(nf), dno,
                                         os.path.splitext(os.path.basename(nf))[0])
            return claims, src
    p01 = os.path.join(out, _deliv_prefix(out) + "01_章节详解.md")
    if not os.path.isfile(p01):
        cand = glob.glob(os.path.join(out, "*01_章节详解.md"))
        p01 = cand[0] if cand else ""
    if p01 and os.path.isfile(p01):
        claims = extract_claims(read_text_cn(p01), 1, "")
        return claims, "01"
    return [], ""


def _verdict(claim, blocks, near):
    """返回 (档位, 证据句, 证据页, 共现词数)。"""
    page = claim.get("page") or ""
    p0 = re.split(r"[–—~-]", page)[0] if page else ""
    if not p0:
        return "无页", "", "", 0
    if p0 in blocks:
        s, h = find_evidence(blocks[p0], claim["claim"])
        if s and h >= 2:
            return "✅ 有据", s, p0, h
        if s and h == 1:
            best = ("弱据", s, p0, h)
        else:
            best = None
    else:
        best = None
    for q in near.get(p0, []):
        s, h = find_evidence(blocks.get(q, ""), claim["claim"])
        if s and h >= 2:
            return "⚠️ 弱据" if best else "⚠️ 邻页有据", s, q, h
        if s and h == 1 and not best:
            best = ("⚠️ 弱据", s, q, h)
    return best if best else ("❌ 无据", "", "", 0)


def main():
    ap = argparse.ArgumentParser(description="闸C 主张忠实度体检（报告项，默认不阻断）")
    ap.add_argument("--out", required=True, help="交付目录（含 03；取 02/01 与正文）")
    ap.add_argument("--work", default="", help="work 目录（有 notes/ 时优先用原始笔记）")
    ap.add_argument("--report", default="", help="报告落点（默认 <work 或 out>/claim_check_report.md）")
    ap.add_argument("--threshold", type=float, default=0.0,
                    help="无据率阈值（%%）：超过则退出码 1。默认 0＝只报告不判定")
    ap.add_argument("--root", default="", help="批量模式：父目录，逐个书目录跑")
    args = ap.parse_args()

    targets = []
    if args.root:
        for d in sorted(os.listdir(args.root)):
            p = os.path.join(args.root, d)
            if os.path.isdir(p) and glob.glob(os.path.join(p, "*03_带页码全文.md")
                                              ) + glob.glob(os.path.join(p, "*03_带页码全文_*.md")):
                targets.append(p)
    else:
        targets.append(args.out)
    if not targets:
        print("❌ 没有可检查的目录（--out 是否指向交付目录？）")
        return 2

    results = []
    lines_all = ["# 闸C 主张忠实度体检（check_claims）", "",
                 "> 判定是**字面**的：看该条主张与声明页（及前后 2 页）的句子是否共享实体，",
                 "> 不判语义是否等价。故「无据」不等于主张错——见文末成因说明。", ""]
    for out in targets:
        book = os.path.basename(os.path.normpath(out))
        try:
            t03 = read_delivery03(out, _deliv_prefix(out))
        except Exception as e:
            print(f"⚠️ 跳过 {book}：03 读取失败（{e}）")
            continue
        blocks = page_blocks_by_book(t03)
        near = _near_pages(blocks)
        claims, src = _load_claims(out, args.work if not args.root else "")
        if not claims:
            print(f"⚠️ {book}：抽不到主张（笔记小节名不在 §4 主张型清单内？）")
            continue

        rows = []
        for c in claims:
            v, s, p, h = _verdict(c, blocks, near)
            rows.append((v, c, s, p, h))
        n = len(rows)
        cnt = {"✅ 有据": 0, "⚠️ 弱据": 0, "⚠️ 邻页有据": 0, "❌ 无据": 0, "无页": 0}
        for v, *_ in rows:
            cnt[v] = cnt.get(v, 0) + 1
        bad = cnt["❌ 无据"] + cnt["无页"]
        rate = bad / n * 100
        results.append({"book": book, "rate": rate, "claims": n})

        print(f"\n【{book}】主张 {n} 条（来源：{src}）")
        print(f"  ✅ 有据 {cnt['✅ 有据']}｜⚠️ 弱据 {cnt['⚠️ 弱据'] + cnt['⚠️ 邻页有据']}"
              f"｜❌ 无据 {cnt['❌ 无据']}｜无页锚 {cnt['无页']}　→ 无据率 {rate:.1f}%")
        if rate > args.threshold if args.threshold else False:
            print(f"  🔴 超过阈值 {args.threshold}%：须逐条处置（补页锚 / 补 C 推断标签 / 改写表述）")

        lines_all += [f"## {book}", "",
                      f"- 主张 {n} 条（来源：{src}）",
                      f"- ✅ 有据 {cnt['✅ 有据']}｜⚠️ 弱据 {cnt['⚠️ 弱据'] + cnt['⚠️ 邻页有据']}"
                      f"｜❌ 无据 {cnt['❌ 无据']}｜无页锚 {cnt['无页']}",
                      f"- 无据率 **{rate:.1f}%**", ""]
        if bad:
            lines_all += ["| 档位 | 章 | 页 | 主张 |", "|---|---|---|---|"]
            for v, c, s, p, h in rows:
                if v in ("❌ 无据", "无页"):
                    lines_all.append(f"| {v} | {c['no']} | {c.get('page') or '—'} "
                                     f"| {c['claim'][:70].replace('|', chr(92) + '|')} |")
            lines_all.append("")
        weak = [r for r in rows if r[0] in ("⚠️ 弱据", "⚠️ 邻页有据")]
        if weak:
            lines_all += ["<details><summary>⚠️ 弱据清单（建议人核是否概括过度）</summary>", "",
                          "| 章 | 页 | 主张 | 该页原句 |", "|---|---|---|---|"]
            for v, c, s, p, h in weak[:200]:
                lines_all.append(f"| {c['no']} | {p} | {c['claim'][:50].replace('|', chr(92) + '|')} "
                                 f"| {s[:50].replace('|', chr(92) + '|')} |")
            lines_all += ["", "</details>", ""]

        if not args.root:
            rp = args.report or os.path.join(args.work or out, "claim_check_report.md")
            lines_all += ["", "---", "",
                          "## 判定口径与成因", "",
                          "- **字面判定**：比对的是实体共现，不是语义等价。作者换个说法讲同一件事时，",
                          "  本条会落进「弱据」——那不是缺陷，是这套方法的边界。",
                          "- **无据的三种正当成因**：① 一句话概括跨了多页（该页每句都不完全对应）；",
                          "  ② 该条本是精读者推断，按 §6.7 应标 `〔C 推断〕`；③ 概括过度，把作者没说的说成作者观点。",
                          "- **处置**：①补第二页锚；②补 C 标签；③改写成原文能支撑的表述。",
                          "- 与 02 的关系：02 的「论证索引」已把同口径的无据条目汇总，清单在 "
                          "`work/claim_no_evidence.md`；本脚本用于**不重生成交付件**也能对存量书做体检。", ""]
            try:
                with open(rp, "w", encoding="utf-8", newline="\n") as f:
                    f.write("\n".join(lines_all))
                print(f"\n报告已写入 {rp}")
            except Exception as e:
                print(f"⚠️ 报告落盘失败：{e}")

    if args.threshold:
        worst = max((r["rate"] for r in results), default=0.0)
        if worst > args.threshold:
            print(f"\n🔴 有无据率超过阈值 {args.threshold}% 的书："
                  + "、".join(r["book"] for r in results if r["rate"] > args.threshold))
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
