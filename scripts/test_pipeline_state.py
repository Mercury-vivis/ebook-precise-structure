#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""test_pipeline_state.py —— 阶段状态机（Q12）的回归测试。

固化能力（2026-11-29）：
  1) 状态只认盘面证据：空目录 → S0「未开始」，下一步就是 S0，绝不凭「上次说做了」判完成；
  2) struct 若拿 raw 顶替（锚无 book=）→ S2 判「进行中」并给出病根提示（静默 0 页是本技能的经典坑）；
  3) gate_report 判据只认「- 结论：」行——初版按「含『阻断』字样」判，被满篇「报告项，不阻断」误伤；
  4) 可选工序（00b/00c/00d/00e/00f）缺件只标「◻ 可选未做」，不占「下一步」；
  5) 04 指纹一致 → S7「已完成」；03 交付后被改 → S7「⚠️ 已脱离定稿」+ 风险表点名；
  6) 分册 03（`03_带页码全文_01_xxx.md`）能定位到索引页，指纹口径与 04 登记一致；
  7) EPUB 路径：S2 标「不适用」，另出 S2e（NCX 细化）；
  8) `work/00_after.md` 存在时，风险节明说「成书过程不会丢」。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import sha256_file
from pipeline_state import DRIFT, NA, OK, OPT, TODO, WIP, probe, render


def _w(d, rel, text=""):
    p = os.path.join(d, rel)
    os.makedirs(os.path.dirname(p) or d, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return p


def _base(work):
    _w(work, "book_meta.json",
       '{"book":"甲书","type":"④ 制度/沿革型","chapters":[{"no":1,"name":"一"}],'
       '"total_phys":10,"pagemap_desc":"正文印页 = phys − 2"}')


def _staged(work, n_anchor=3, with_book=True):
    _w(work, "fulltext_raw.txt", "<<<PAGE phys=1>>>\n原文\n<<<PAGE phys=2>>>\n原文二\n")
    # with_book=False 模拟「拿 raw 顶替 struct」：raw 的锚只有 phys、没有 book=
    body = "".join((f"<<<PAGE phys={i} book={i - 2}>>>" if with_book else f"<<<PAGE phys={i}>>>")
                   + "\n正文\n" for i in range(1, n_anchor + 1))
    _w(work, "fulltext_struct.txt", body)
    _w(work, "corrections/01.json", "[]\n")
    _w(work, "notes/01.md", "# 一章\n- 要点（原书页 1）\n")
    _w(work, "reading_progress.md", "已读 3/3 行\n")
    _w(work, "audit_report.md", "- 精读覆盖率（逐行）：✅ 100%：3/3 行逐行覆盖（100.0%）\n")
    _w(work, "gate_report.md", "# 设闸结论（check_book）\n\n- 结论：通过\n\n## 闸B\n- 正向残留 0 处（不阻断）\n")


def _delivery(out, prefix="甲书", with_fp=True):
    """先出 00–03，再按它们的 sha256 写 04（模拟 assemble 定稿前算指纹）。"""
    for k, suf in (("00", "梳理总览与目录对照"), ("01", "章节详解"),
                   ("02", "脉络与速查卡"), ("03", "带页码全文")):
        _w(out, f"{prefix}{k}_{suf}.md", f"内容{k}\n")
    fp = {k: sha256_file(os.path.join(out, f"{prefix}{k}_{s}.md"))
          for k, s in (("00", "梳理总览与目录对照"), ("01", "章节详解"),
                       ("02", "脉络与速查卡"), ("03", "带页码全文"))}
    fp_line = "；".join(f"{k}=sha256:{fp[k]}" for k in ("00", "01", "02", "03")) if with_fp else ""
    _w(out, f"{prefix}04_改错留痕.md",
       "# 改错留痕\n\n## 四、撤销与人工修订\n\n无\n\n"
       + (f"## 五、交付指纹\n\n> {fp_line}\n>\n" if fp_line else ""))
    return fp


def test_empty_is_todo():
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        os.makedirs(work)
        os.makedirs(out)
        st = probe(work, out, reading_check=False)
        s0 = st["stages"][0]
        assert s0["status"] == TODO, f"FAIL: 空 work 的 S0 应判未开始，实际 {s0['status']}"
        assert st["next"]["id"] == "S0", f"FAIL: 下一步应指 S0，实际 {st['next']['id']}"
        assert not st["risk"], "FAIL: 无 04 时不应凭空造风险项"
        md = render(st)
        assert "尚未定稿" in md, "FAIL: 无指纹时应明说尚未定稿、重跑安全"
    print("✅ test_empty_is_todo: 空目录一切从零，状态不靠声明")


def test_full_pdf_ok():
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work)
        _delivery(out)
        st = probe(work, out, reading_check=False)
        by = {s["id"]: s for s in st["stages"]}
        assert by["S0"]["status"] == OK and by["S1"]["status"] == OK, "FAIL: S0/S1 应完成"
        assert by["S2"]["status"] == OK, f"FAIL: S2 应完成，实际 {by['S2']}"
        assert by["S3"]["status"] == OK, f"FAIL: S3 覆盖率 100% 应判完成，实际 {by['S3']}"
        assert by["S4"]["status"] == OK and by["S6"]["status"] == OK, "FAIL: S4/S6 应完成"
        assert by["S5"]["status"] == OK, f"FAIL: 结论「通过」应判完成，实际 {by['S5']}"
        assert by["S7"]["status"] == OK, f"FAIL: 指纹全一致应判完成，实际 {by['S7']}"
        assert st["next"] is None, f"FAIL: 全绿时下一步应为空，实际 {st['next']}"
    print("✅ test_full_pdf_ok: 全阶段判定与「无下一步」")


def test_struct_raw_substitution():
    """raw 顶替 struct：锚不含 book= —— 这是静默得到 0 页的经典坑。"""
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work, with_book=False)
        os.makedirs(out)
        st = probe(work, out, reading_check=False)
        s2 = {s["id"]: s for s in st["stages"]}["S2"]
        assert s2["status"] == WIP, f"FAIL: 无 book= 锚应判进行中，实际 {s2['status']}"
        assert "raw" in s2["evidence"] and "0 页" in s2["action"], \
            f"FAIL: 应指出病根与后果，实际 {s2['evidence']} / {s2['action']}"
    print("✅ test_struct_raw_substitution: raw 顶替 struct 被抓出")


def test_gate_verdict_not_keyword():
    """gate_report 满篇「不阻断」，结论必须只看「- 结论：」行。"""
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work)
        _delivery(out)
        _w(work, "gate_report.md",
           "# 设闸结论\n\n- 结论：不通过（闸B 正向残留 3 处）\n\n- 报告项，不阻断：若干\n")
        st = probe(work, out, reading_check=False)
        s5 = {s["id"]: s for s in st["stages"]}["S5"]
        assert s5["status"] == WIP, f"FAIL: 结论不通过应判未通过，实际 {s5['status']}"
        assert "不通过" in s5["evidence"], "FAIL: 依据里要写出真实结论"
    print("✅ test_gate_verdict_not_keyword: 结论按「- 结论：」行判，不被「不阻断」误伤")


def test_optional_never_next():
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work)
        _delivery(out)
        st = probe(work, out, reading_check=False)
        p = {s["id"]: s for s in st["stages"]}["P"]
        assert p["status"] == OPT, f"FAIL: 可选工序缺件应为 optional，实际 {p['status']}"
        assert st["next"] is None, "FAIL: 可选工序不能占「下一步」"
        md = render(st)
        assert "◻ 可选未做" in md, "FAIL: 可选状态要能看见"
    print("✅ test_optional_never_next: 00b–00f 缺件只标可选，不占下一步")


def test_fingerprint_drift():
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work)
        fp = _delivery(out)
        # 交付后手改 03
        with open(os.path.join(out, "甲书03_带页码全文.md"), "a", encoding="utf-8") as f:
            f.write("\n手改一行\n")
        st = probe(work, out, reading_check=False)
        s7 = {s["id"]: s for s in st["stages"]}["S7"]
        assert s7["status"] == DRIFT, f"FAIL: 03 被改应判脱离定稿，实际 {s7['status']}"
        diff = [r["key"] for r in st["risk"] if r["cur"] and not r["same"]]
        assert diff == ["03"], f"FAIL: 风险表应只点 03，实际 {diff}"
        md = render(st)
        assert "不要直接重跑 assemble" in md, "FAIL: 必须给出「别重跑」的明确警告"
        assert "修订路径" in md, "FAIL: 要给替代出路（修订路径）"
    print("✅ test_fingerprint_drift: 交付后手改被抓出并给三条出路")


def test_split03_located():
    """分册 03：标准名是索引页，另有多册 —— 指纹口径须与 04 登记一致（sha256_file 索引页）。"""
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work)
        fp = _delivery(out)
        _w(out, "甲书03_带页码全文_01_卷一.md", "<<<PAGE phys=1 book=1>>>\n正文\n")
        _w(out, "甲书03_带页码全文_02_卷二.md", "<<<PAGE phys=2 book=2>>>\n正文\n")
        st = probe(work, out, reading_check=False)
        s7 = {s["id"]: s for s in st["stages"]}["S7"]
        assert s7["status"] == OK, f"FAIL: 分册时指纹仍应按索引页比，实际 {s7['status']}"
    print("✅ test_split03_located: 分册 03 定位与指纹口径")


def test_epub_kind():
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work)
        _w(work, "toc_tree.json", "[]")
        _w(out, "甲书03_带页码全文.md", "x")
        st = probe(work, out, reading_check=False)
        assert st["kind"] == "EPUB", f"FAIL: 有 toc_tree.json 应判 EPUB，实际 {st['kind']}"
        by = {s["id"]: s for s in st["stages"]}
        assert by["S2"]["status"] == NA, "FAIL: EPUB 的 S2 应标不适用"
        assert "S2e" in by, "FAIL: EPUB 应另出 S2e（NCX 细化）"
    print("✅ test_epub_kind: EPUB 路径识别与 S2/S2e 分工")


def test_after_hook_noted():
    with tempfile.TemporaryDirectory() as d:
        work, out = os.path.join(d, "w"), os.path.join(d, "o")
        _base(work)
        _staged(work)
        fp = _delivery(out)
        with open(os.path.join(out, "甲书03_带页码全文.md"), "a", encoding="utf-8") as f:
            f.write("\n手改\n")
        _w(work, "00_after.md", "成书过程…\n")
        st = probe(work, out, reading_check=False)
        md = render(st)
        assert "不会丢" in md and "00_after.md" in md, "FAIL: 有后置钩子时应说明成书过程不会丢"
    print("✅ test_after_hook_noted: 后置钩子使成书过程免于被覆盖")


if __name__ == "__main__":
    for fn in (test_empty_is_todo, test_full_pdf_ok, test_struct_raw_substitution,
               test_gate_verdict_not_keyword, test_optional_never_next, test_fingerprint_drift,
               test_split03_located, test_epub_kind, test_after_hook_noted):
        fn()
    print("\n全部通过")
