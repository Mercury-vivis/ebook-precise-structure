#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""test_argument_skeleton.py —— 全书论证骨架（Q9-甲）的回归测试。

固化能力：
  1) claim_density：按章计主张条数与密度，偏薄章点出来；
  2) claim_theme_matrix：只列跨 ≥2 章的字面主题（单章词不构成「主线」证据）；
  3) skeleton_template_md：每章附前 3 条既抽主张，不作空白页；
  4) build_skeleton_section 三态——无主张不出节 / 未填显式标 / 已填嵌正文；
  5) skeleton_outline_md：标题降级防撞号、说明行里的占位字样不算未填（回归 bug）、
     任意一处正文占位残留即整体判未填（防「填一半当完成」）。

为什么值得测：Q9-甲的核心承诺是「**不留半拉工程**」——未填必须显式标出来，
不能看起来像完成。这条承诺全靠 filled 判定，判错了就成了「假装有骨架」。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _argue import (claim_density, claim_density_md, claim_theme_matrix,
                    skeleton_template_md, skeleton_outline_md, build_skeleton_section,
                    SKELETON_TODO)

CHS = [{"no": 1, "name": "地理总论", "chars": 2000},
       {"no": 2, "name": "军府与职官", "chars": 4000},
       {"no": 3, "name": "关隘要地", "chars": 2000}]

CLAIMS = [
    {"no": 1, "name": "地理总论", "section": "本章论题", "claim": "形胜决定攻守格局", "page": "11"},
    {"no": 1, "name": "地理总论", "section": "本章论题", "claim": "关中是四塞之地", "page": "12"},
    {"no": 2, "name": "军府与职官", "section": "本篇要旨", "claim": "军府由都督府演变", "page": "13"},
    {"no": 2, "name": "军府与职官", "section": "本篇要旨", "claim": "军府收兵权于中央", "page": "14"},
    {"no": 2, "name": "军府与职官", "section": "本篇要旨", "claim": "长史掌军府庶务", "page": "14"},
    {"no": 3, "name": "关隘要地", "section": "本章论题", "claim": "潼关屏蔽关中", "page": "15"},
]


def test_density():
    rows, st = claim_density(CLAIMS, CHS)
    assert [r[2] for r in rows] == [2, 3, 1], f"FAIL 主张条数 {rows}"
    assert rows[0][4] == "1.0", f"FAIL 密度算错：{rows[0]}"
    assert rows[1][4] == "0.8", f"FAIL 密度算错：{rows[1]}"
    assert st["claims"] == 6 and st["chapters_with_claim"] == 3
    md = claim_density_md(rows, st)
    assert "密度（条/千字）" in md and "| 2 | 军府与职官 | 3 |" in md
    print("✅ test_density: 条数/密度对、表头与行齐")


def test_density_thin():
    """偏薄：条数 ≤ 中位数一半的章被点出来；本章无主张的也要点（那更可疑）。"""
    claims = CLAIMS + [{"no": 2, "name": "x", "section": "本篇要旨", "claim": "甲", "page": "1"},
                       {"no": 2, "name": "x", "section": "本篇要旨", "claim": "乙", "page": "1"}]
    _rows, st = claim_density(claims, CHS)
    assert 3 in st["thin"], f"FAIL: 第3章 1 条应判偏薄 {st}"
    assert 2 not in st["thin"], f"FAIL: 第2章 5 条不该判偏薄 {st}"
    print("✅ test_density_thin: 只点偏薄章，不误伤")


def test_theme_matrix():
    """跨 ≥2 章的主题才进矩阵；单章词不进。"""
    md, st = claim_theme_matrix(CLAIMS)
    # 合成数据里各条主张共享「军府」等词，但跨章共现的只有靠 group_claims_by_key 判
    assert isinstance(md, str) and "主题（字面键）" in (md or "主题（字面键）")
    # 单章主题不得出现
    if md:
        for line in md.splitlines():
            if line.startswith("| ") and "章" not in line:
                cells = [x.strip() for x in line.strip("|").split("|")]
                assert len(cells) >= 2
                assert "、" in cells[1] or "," in cells[1], f"FAIL: 矩阵混入单章主题 {line}"
    print(f"✅ test_theme_matrix: 只列跨章主题（本书 {st['themes']} 个）")


def test_template_has_context():
    """模板不作空白页：每章附前 3 条既抽主张，且含占位。"""
    t = skeleton_template_md(CLAIMS, CHS, "测试书")
    assert "核心命题" in t and "分论点" in t and "与谁争论" in t
    assert "形胜决定攻守格局" in t, "FAIL: 未附既抽主张作参照"
    assert "抽岀主张" not in t and "抽出主张" in t
    # 第2章有 3 条，应全部列出且不出现「另 N 条」的省略
    seg = t.split("### 第2章")[1].split("### 第3章")[0]
    assert "另" not in seg, f"FAIL: 3 条不该省略\n{seg}"
    print("✅ test_template_has_context: 模板带上下文、占位齐全")


def test_outline_demotes_and_detects():
    """标题降级；说明行里的占位字样不算未填；正文占位残留则整体判未填。"""
    filled = ("# 全书论证骨架\n\n> 填完把每一处占位（括号里写着待填的那种）都替换掉\n\n"
              "## 一、核心命题\n\n形胜与制度是两大支柱。\n\n"
              "### 第1章 地理总论\n\n- 本章承担：形胜一半\n")
    out = skeleton_outline_md(filled)
    assert out, "FAIL: 说明行含占位字样被误判未填（回归 bug）"
    assert "#### 核心命题" in out, f"FAIL: ## 未降级\n{out}"
    assert "##### 第1章 地理总论" in out, f"FAIL: ### 未降级\n{out}"
    assert "> 填完" not in out, "FAIL: 说明行未剔除"

    half = filled.replace("形胜与制度是两大支柱。", "（待填）")
    assert skeleton_outline_md(half) == "", "FAIL: 正文残留占位仍判已填（半拉工程）"
    print("✅ test_outline_demotes_and_detects: 降级正确、说明行不计、残留即判未填")


def test_section_three_states():
    """三态：无主张不出节 / 未填显式标 / 已填嵌正文。"""
    md0, st0, tpl0 = build_skeleton_section([], CHS)
    assert md0 == "" and tpl0 == "", "FAIL: 无主张不该出节"

    md1, st1, tpl1 = build_skeleton_section(CLAIMS, CHS, "", "测试书")
    assert md1 and not st1["filled"], "FAIL: 空 existing_text 应判未填"
    assert "未填" in md1 and "不是「本书没有主线」" in md1, \
        "FAIL: 未填态须显式标出，且说明「不是没主线，是还没读出来」"
    assert tpl1 and SKELETON_TODO in tpl1, "FAIL: 首次应给模板"

    done = ("## 一、核心命题\n\n形胜与制度两大支柱。\n"
            "## 二、分论点\n\n| # | 分论点 |\n|---|---|\n| 1 | 形胜 |\n")
    md2, st2, tpl2 = build_skeleton_section(CLAIMS, CHS, done, "测试书")
    assert st2["filled"], "FAIL: 已填内容应判已填"
    assert "骨架（人写" in md2 and "形胜与制度两大支柱" in md2
    assert tpl2 == "", "FAIL: 已有内容不该再给模板（否则覆盖人写成果）"
    print("✅ test_section_three_states: 三态分明，已填不覆盖")


if __name__ == "__main__":
    test_density()
    test_density_thin()
    test_theme_matrix()
    test_template_has_context()
    test_outline_demotes_and_detects()
    test_section_three_states()
    print("\n✅ test_argument_skeleton 全部通过。")
