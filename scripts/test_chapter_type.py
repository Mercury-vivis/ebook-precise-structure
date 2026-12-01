#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""test_chapter_type.py —— 章级类型覆写（book_meta.chapters[].type）的回归测试。

固化能力（Q10，2026-11-29）：
  1) norm_book_type 认三种写法，类号是判据、名称可自定义；
  2) chapter_type 三层生效：章级 → 书级 → 空；
  3) chapter_type_overrides 按**类号**比，不比名称（`⑤ 军事地理型` 不算覆写 `⑤ 地理/空间型`）；
  4) chapter_type_problems 只抓「不可识别」，不抓「与书级不同」；
  5) brief_sections 对覆写章打 ◀ 标记，并在表头说明本书有几章覆写；
  6) 无覆写时 brief 不多出任何提示（不给正常书平添噪音）。

为什么值得单独测：章级类型写错的后果是**静默的**——Agent 照书级模板写字段，
格式全部合规、四道闸全绿，但该章内容与卡片字段对不上（实测《三国军事地理》
第 2 章是官制沿革，被书级 ⑤ 地理型强制填「地形·关隘·要地」，把成都、公安、汉中当关隘列）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import (norm_book_type, chapter_type, chapter_type_overrides,
                     chapter_type_problems, brief_sections)


def test_norm_book_type():
    cases = {
        "④": "④ 制度/沿革型",
        "④ 制度/沿革型": "④ 制度/沿革型",
        "④制度/沿革型": "④ 制度/沿革型",
        "④ 官制/军府型": "④ 官制/军府型",      # 允许自定义副名
        " ⑤ 地理/空间型 ": "⑤ 地理/空间型",
        "制度型": "",                          # 无类号不可识别
        "4 制度型": "",                        # 阿拉伯数字不算
        "": "",
        None: "",
    }
    for raw, exp in cases.items():
        got = norm_book_type(raw)
        assert got == exp, f"FAIL norm_book_type({raw!r}) = {got!r}，应为 {exp!r}"
    print("✅ test_norm_book_type: 三类写法归一、无类号判不可识别")


def test_chapter_type_layers():
    chs = [{"no": 1, "name": "甲", "type": "④ 制度/沿革型"},
           {"no": 2, "name": "乙"},
           {"no": 3, "name": "丙", "type": "④官制"}]
    assert chapter_type(chs[0], "⑤ 地理/空间型").startswith("④"), "FAIL: 章级未优先"
    assert chapter_type(chs[1], "⑤ 地理/空间型").startswith("⑤"), "FAIL: 缺章级未回退书级"
    assert chapter_type(chs[1], "") == "", "FAIL: 两级皆空应返回空串（不瞎猜类型）"
    assert chapter_type({}, "⑥ 通史/断代型").startswith("⑥"), "FAIL: 空章应回退书级"
    print("✅ test_chapter_type_layers: 章级 → 书级 → 空，三层生效")


def test_overrides_compare_code_only():
    chs = [{"no": 1, "name": "甲", "type": "⑤ 军事地理型"},   # 同码不同名 → 不算覆写
           {"no": 2, "name": "乙", "type": "④ 制度/沿革型"},   # 真覆写
           {"no": 3, "name": "丙"}]                             # 未标
    ov = chapter_type_overrides(chs, "⑤ 地理/空间型")
    assert [x[0] for x in ov] == [2], f"FAIL: 覆写清单应为 [2]，实际 {ov}"
    assert ov[0][2].startswith("④")
    print("✅ test_overrides_compare_code_only: 按类号比，自定义副名不误判为覆写")


def test_problems_only_unrecognized():
    chs = [{"no": 1, "name": "甲", "type": "④ 制度/沿革型"},   # 合法
           {"no": 2, "name": "乙", "type": "制度型"},           # 不可识别
           {"no": 3, "name": "丙", "type": ""}]                 # 空 = 未标，不报
    bad = chapter_type_problems(chs)
    assert [x[0] for x in bad] == [2], f"FAIL: 应只报 ch02，实际 {bad}"
    print("✅ test_problems_only_unrecognized: 只抓不可识别写法，未标不报")


def test_brief_marks_override():
    meta = {"book": "测试书", "type": "⑤ 地理/空间型",
            "chapters": [{"no": 1, "name": "地理总论", "phys_start": 1, "phys_end": 20},
                         {"no": 2, "name": "军府与职官", "phys_start": 21, "phys_end": 40,
                          "type": "④ 制度/沿革型"}]}
    secs = brief_sections(meta, chapters=meta["chapters"])
    chap = dict((k, "\n".join(v)) for k, _h, v in secs)["chapters"]
    assert "本章类型：④ 制度/沿革型" in chap, f"FAIL: 覆写章未标类型\n{chap}"
    assert "覆写书级 ⑤" in chap, f"FAIL: 未说明覆写了书级\n{chap}"
    assert "1 章类型与书级不同" in chap, f"FAIL: 未在表头汇总覆写数\n{chap}"
    print("✅ test_brief_marks_override: 覆写章打标 + 表头汇总")


def test_brief_quiet_without_override():
    meta = {"book": "测试书", "type": "⑤ 地理/空间型",
            "chapters": [{"no": 1, "name": "地理总论", "phys_start": 1, "phys_end": 20},
                         {"no": 2, "name": "关隘", "phys_start": 21, "phys_end": 40}]}
    secs = brief_sections(meta, chapters=meta["chapters"])
    chap = dict((k, "\n".join(v)) for k, _h, v in secs)["chapters"]
    assert "本章类型" not in chap, f"FAIL: 无覆写却出现类型标记\n{chap}"
    assert "覆写" not in chap, f"FAIL: 无覆写却出现覆写提示\n{chap}"
    print("✅ test_brief_quiet_without_override: 无覆写不加噪音")


if __name__ == "__main__":
    test_norm_book_type()
    test_chapter_type_layers()
    test_overrides_compare_code_only()
    test_problems_only_unrecognized()
    test_brief_marks_override()
    test_brief_quiet_without_override()
    print("\n✅ test_chapter_type 全部通过。")
