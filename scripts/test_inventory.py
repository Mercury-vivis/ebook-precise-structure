#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""test_inventory.py —— 图表与征引文献清单（Q14）的回归测试。

固化能力（2026-11-29）：
  1) 管道表抽取：分隔线识别、数据行计数、列数、所属页；
  2) 无分隔线 / 列多行少表头超长 → 渲染标「⚠️无表头线」「⚠️疑似错列」（只报形态，不判书错）；
  3) HTML 表：首行单元格作文本表头，不再一律写「（HTML 表）」；
  4) 图：html/markdown 两种写法都收；`alt="Image"` 这类默认值不冒充题注；
  5) 中文书目：**按拼音字母分组**（`## B`/`## C`）时不得截断——这是实测踩到的坑，
     《东晋南朝侨州郡县》的 217 条书目全在字母组里，旧写法一条都抽不到；
  6) 英文书目：只认「姓氏, 名 + 年份在前 90 字符」，正文段落不得混入
     （旧判据「大写起头+含年份+有逗号」把 2,516 条正文段落当成条目）；
  7) 空结果如实写「未识别到」，不写「本书无」；
  8) assemble 侧：给 text 即现算并落 json；不给 text 读 json，03 改过则加时效告警。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import (INV_JSON, build_inventory, inventory_section,
                     inventory_section_md)

TABLE_TEXT = """<<<PAGE phys=1 book=1>>>
正文一行
<<<PAGE phys=2 book=2>>>
| 分类 | 举例 | 页码 |
| --- | --- | --- |
| 甲 | 乙 | 3 |
| 丙 | 丁 | 4 |
"""

BAD_TABLE_TEXT = """<<<PAGE phys=5 book=4>>>
| 司州 司州 / 洛阳(河南洛阳市东北) 虎牢(河南荥阳市西北) / 司州 司州 司州 司州 司州 / 暂寄徐、合肥、荥阳 | 第二格 |
| 河南郡 河南 河阴 缑氏 阳城 新城 河南郡 新安 新蔡 苞信 固始 汝阴 上蔡 洛阳 | 第三格 |
| 弘农郡 弘农 邯郸 圉县 卢氏 [弘农郡] 曲阳 上洛郡 上洛 商 拒阳 | 第四格 |
| 上洛郡 上洛 商 拒阳 阳亭 流民 义阳 丰阳 上洛郡 上洛 商 丰阳 阳亭 | 第五格 |
"""

HTML_TABLE_TEXT = """<<<PAGE phys=7 book=6>>>
<table><tr><th>公元纪年</th><th>干支纪年</th></tr>
<tr><td>960</td><td>庚申</td></tr>
<tr><td>961</td><td>辛酉</td></tr></table>
"""

FIG_TEXT = """<<<PAGE phys=3 book=2>>>
战役形势自此转折，双方主力在此对峙。
<div style="text-align: center;"><img src="imgs/p3_image_1.jpg" alt="Image" width="78%" /></div>

![图 3-2 淮河两岸形势](fig/fig_3_2.png)
"""

BIB_CN_TEXT = """<<<PAGE phys=9 book=8>>>
## 引用书目

(1)本篇所录引用书目，按书名首字汉语拼音排序。

## B 

《百衲本二十四史校勘记》，张元济著，商务印书馆2001年版

《宝应图经》，刘宝楠著，清光绪九年淮南书局刻本

## C 

《长水集》，谭其骧著，人民出版社1987年版
<<<PAGE phys=10 book=9>>>
"""

BIB_EN_TEXT = """<<<PAGE phys=12 book=11>>>
## BIBLIOGRAPHY

Betancourt, Philip. 1985. The History of Minoan Pottery. Princeton: Princeton University Press.

Smith, John, and Ann Lee. 1990. Warfare in the Aegean. London: Routledge.

The southern Mesara area (in which it is necessary to locate the site) appears linked to the palace (Betancourt 1985).
"""

# 书目节里同时出现两种中文起法，末尾还挂了两行「看着像书目、其实是正文」的句子。
# 第二种起法（作者：《书名》）是 EPUB 端到端实测暴露的：`李零：《兵以诈立》，中华书局2006年版`
# 旧写法只抽出 1 条。
BIB_CN_COLON_TEXT = """<<<PAGE phys=20 book=18>>>
## 参考文献

李零：《兵以诈立》，中华书局2006年版

《史记》，司马迁著

（唐）姚思廉：《陈书》

13.李济：《东北史纲》,Chinese Social and Political Science Review 16,pp.226-259。

张三：《某书》记载了这件事，值得注意。

《资治通鉴》对于此事的记载与后世各本颇有异同，涉及编年体的起讫问题，此处不赘，读者可参看本书第三章第二节的相关讨论与注释。
"""

EMPTY_TEXT = """<<<PAGE phys=1 book=1>>>
古籍正文，无表无图无书目。
"""


def test_pipe_table():
    inv = build_inventory(TABLE_TEXT)
    assert len(inv["tables"]) == 1, f"FAIL: 应抽出 1 表，实际 {len(inv['tables'])}"
    t = inv["tables"][0]
    assert (t["rows"], t["cols"]) == (2, 3), f"FAIL: 行×列应为 2×3，实际 {t['rows']}×{t['cols']}"
    assert t["where"] == "2/2", f"FAIL: 应属 phys2/原书页2，实际 {t['where']}"
    assert t["has_sep"] and t["kind"] == "pipe", "FAIL: 有分隔线的管道表应 has_sep=True / kind=pipe"
    print("✅ test_pipe_table: 表抽取（行/列/页/分隔线）")


def test_bad_table_flags():
    inv = build_inventory(BAD_TABLE_TEXT)
    assert len(inv["tables"]) == 1, f"FAIL: 应合并为 1 个表块，实际 {len(inv['tables'])}"
    t = inv["tables"][0]
    assert not t["has_sep"], "FAIL: 该块无分隔行，has_sep 应为 False"
    md = inventory_section_md(inv)
    assert "⚠️无表头线" in md and "⚠️疑似错列" in md, "FAIL: 两个形态标记都应出现"
    assert "不判书错" in md, "FAIL: 标记说明须讲清只是形态事实"
    print("✅ test_bad_table_flags: 无分隔线/疑似错列 双标记")


def test_html_table():
    inv = build_inventory(HTML_TABLE_TEXT)
    assert len(inv["tables"]) == 1, f"FAIL: 应抽出 1 个 HTML 表，实际 {len(inv['tables'])}"
    t = inv["tables"][0]
    assert t["kind"] == "html", "FAIL: kind 应为 html"
    assert t["cols"] == 2, f"FAIL: 列数应为 2，实际 {t['cols']}"
    assert "公元纪年" in t["header"] and "干支纪年" in t["header"], \
        f"FAIL: 表头应取首行单元格文本，实际 {t['header']!r}"
    assert inv["stats"]["tbl_html"] == 1, "FAIL: stats 应计 HTML 表 1 个"
    print("✅ test_html_table: HTML 表首行作文本表头")


def test_figures():
    inv = build_inventory(FIG_TEXT)
    assert len(inv["figures"]) == 2, f"FAIL: 应抽出 2 幅图，实际 {len(inv['figures'])}"
    f0, f1 = inv["figures"]
    assert f0["path"] == "imgs/p3_image_1.jpg" and f0["where"] == "3/2", \
        f"FAIL: 首图路径/页不符：{f0}"
    assert f0["alt"] == "Image", "FAIL: alt 应原样保留在数据里"
    md = inventory_section_md(inv)
    assert "〔Image〕" not in md, "FAIL: alt=Image 是 book_ocr 默认值，不得当题注展示"
    assert "淮河两岸形势" in md, "FAIL: markdown 图的 alt 应作为题注显示"
    assert "![图" not in md and "](fig/" not in md, \
        f"FAIL: 清单不得抄进 markdown 图源码；摘录：{[l for l in md.splitlines() if 'fig/' in l]}"
    print("✅ test_figures: 两种图写法都收，默认 alt 不冒充题注")


def test_bib_cn_grouped():
    inv = build_inventory(BIB_CN_TEXT)
    st = inv["stats"]
    assert st["bib_items"] == 3, f"FAIL: 3 条书目应全部收下，实际 {st['bib_items']}"
    assert st["bib_sections"] == 1, f"FAIL: 字母分组应合并为 1 节，实际 {st['bib_sections']}"
    first = inv["bib"][0]["items"][0]
    assert first["title"] == "《百衲本二十四史校勘记》", f"FAIL: 书名解析错：{first}"
    assert first["author"] == "张元济著", f"FAIL: 作者解析错：{first}"
    assert "商务印书馆" in first["pub"], f"FAIL: 出版解析错：{first}"
    assert first["year"] == "2001", f"FAIL: 年份解析错：{first}"
    print("✅ test_bib_cn_grouped: 拼音字母分组不截断，书名/作者/出版/年份可解析")


def test_bib_cn_author_colon():
    """`作者：《书名》，出版` 起法要收；只有「长句」正文才拒——这是实测出来的边界。

    初版想用「无出版项/年份/著译校即不算条目」一刀切，实测 393 本误杀 374 行，
    大半是真条目（《中国历史地貌与古地图研究》整个引用书目都是「（朝代）作者：《书名》」）。
    故本用例同时守住两头：古籍短条目必须留，长句必须拒。
    """
    inv = build_inventory(BIB_CN_COLON_TEXT)
    st = inv["stats"]
    raws = [i["raw"] for b in inv["bib"] for i in b["items"]]
    assert st["bib_items"] == 5, \
        f"FAIL: 应收 5 条（4 条真条目 + 1 条短句），实际 {st['bib_items']}：{raws}"
    it = inv["bib"][0]["items"][0]
    assert it["title"] == "《兵以诈立》", f"FAIL: 书名解析错：{it}"
    assert it["author"] == "李零", f"FAIL: 作者应在冒号前，实际 {it['author']!r}"
    assert it["year"] == "2006", f"FAIL: 年份解析错：{it}"
    assert "中华书局" in it["pub"], f"FAIL: 出版项解析错：{it}"
    # 裸条目必须留：只有「著」、无出版无年份，也是真实的引用证据
    assert any(i["title"] == "《史记》" and i["author"] == "司马迁著"
               for b in inv["bib"] for i in b["items"]), "FAIL: 裸条目被误杀"
    # 只有朝代+作者+古籍名，连「著」都没有，同样要留
    assert any("（唐）姚思廉" in r for r in raws), "FAIL: 古籍短条目被误杀"
    # 脚注体例：只有页码、无出版无年份，页码也是引用证据
    assert any("pp.226-259" in r for r in raws), "FAIL: 带页码的条目被误杀"
    # 长句（>55 字 + 句末标点 + 无任何引用证据）才拒
    assert not any("此处不赘" in r for r in raws), "FAIL: 正文长句不得混入书目清单"
    # 短句即使像正文、只要没长到不可能是条目，宁可留（漏收比误收更难发现）
    assert any("值得注意" in r for r in raws), \
        "FAIL: 边界应定在「长句」，短句一律保留——判定标准变了要先改本用例与 §6.10"
    print("✅ test_bib_cn_author_colon: 作者：《书名》可解析；古籍短条目/页码条目留，长句拒")


def test_bib_en_strict():
    inv = build_inventory(BIB_EN_TEXT)
    assert inv["stats"]["bib_items"] == 2, \
        f"FAIL: 只应收 2 条真条目（正文段落须排除），实际 {inv['stats']['bib_items']}"
    print("✅ test_bib_en_strict: 英文条目只认「姓氏, 名 + 年份在前」，正文段落不混入")


def test_empty_state():
    inv = build_inventory(EMPTY_TEXT)
    st = inv["stats"]
    assert st["tables"] == 0 and st["figures"] == 0 and st["bib_items"] == 0, f"FAIL: 空书应为全 0：{st}"
    md = inventory_section_md(inv)
    assert "未识别到表格" in md and "未识别到图引用" in md and "未识别到征引书目节" in md, \
        "FAIL: 三类空结果都应如实写「未识别到」"
    assert "本书无参考文献" not in md and "本书没有图" not in md, \
        "FAIL: 不得把「未识别到」写成「本书没有」"
    print("✅ test_empty_state: 空结果如实标注，不冒充「本书没有」")


def test_esc_in_table():
    """表头里的竖线必须转义，否则往 00 里一贴就把表撑破。"""
    inv = build_inventory("""<<<PAGE phys=1 book=1>>>
<table><tr><th>甲|乙</th><th>丙</th></tr>
<tr><td>1</td><td>2</td></tr></table>
""")
    md = inventory_section_md(inv)
    assert "甲\\|乙" in md, f"FAIL: 单元格内竖线未转义；摘录：{[l for l in md.splitlines() if '甲' in l]}"
    print("✅ test_esc_in_table: 单元格竖线转义")


def test_pipe_escaped_cell():
    """管道表里 `\\|` 是一个单元格内部的竖线，不得算成两列。"""
    inv = build_inventory("""<<<PAGE phys=1 book=1>>>
| a \\| b | c |
| --- | --- |
| 1 | 2 |
""")
    t = inv["tables"][0]
    assert t["cols"] == 2, f"FAIL: 转义竖线不应分列，实际列数 {t['cols']}，表头 {t['header']!r}"
    print("✅ test_pipe_escaped_cell: 转义竖线不虚增列数")


def test_section_live_and_stale():
    with tempfile.TemporaryDirectory() as d:
        work = os.path.join(d, "work")
        out = os.path.join(d, "out")
        os.makedirs(work)
        os.makedirs(out)
        md_path = os.path.join(out, "03_带页码全文.md")
        with open(md_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(TABLE_TEXT)

        md, warn = inventory_section(work, out, "", text=TABLE_TEXT)
        assert "七、图表与征引文献清单" in md, "FAIL: 现算应直接出第七节"
        assert warn is False, "FAIL: 现算不应带过期告警"
        jp = os.path.join(work, INV_JSON)
        assert os.path.isfile(jp), "FAIL: 现算应落 work/inventory.json"
        assert json.load(open(jp, encoding="utf-8"))["md_sha256"], "FAIL: json 须记 03 指纹"

        # 03 改了、清单没重抽 → 读旧 json 时必须报过期
        with open(md_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(TABLE_TEXT + "\n新增一行\n")
        md2, warn2 = inventory_section(work, out, "")
        assert warn2 is True and "旧版 03" in md2, "FAIL: 03 改动后应告警页号可能失准"

        # 无 json 且不给 text → 明写未抽取，不冒充「本书无图表」
        os.remove(jp)
        md3, warn3 = inventory_section(work, out, "")
        assert warn3 is True and "未抽取" in md3 and "不代表本书没有" in md3, \
            f"FAIL: 无清单时应如实标注，实际：{md3[:80]}"
    print("✅ test_section_live_and_stale: 现算/过期告警/未抽取 三态")


if __name__ == "__main__":
    for fn in (test_pipe_table, test_bad_table_flags, test_html_table, test_figures,
               test_bib_cn_grouped, test_bib_cn_author_colon, test_bib_en_strict,
               test_empty_state, test_esc_in_table, test_pipe_escaped_cell,
               test_section_live_and_stale):
        fn()
    print("\n全部通过")
