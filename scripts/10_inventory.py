#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""10_inventory.py —— 图表与征引文献清单（Q14，2026-11-29）

用途：把 03 里散落在正文的**表格、图、征引书目**抽成三张带页锚的清单，供写讲稿时
按图索骥：「某战役的兵力表在哪一页」「这本书引了哪些一手史料」。

为什么值得单列一项：03 全库已有四万余行表格、一万两千余处图引用、数十本书带
「引用书目」节，全埋在正文里，只能靠通读翻找；而这三样恰好是精读产物里最像检索
工具的东西——读者要的不是又一次叙述，是索引。

边界（只做抽取，不做判定）：
  - 表重建得好不好、书目条目齐不齐，归人核；本脚本只给位置与形态事实
    （行数/列数/有无表头分隔线）。
  - 书目解析（书名/作者/出版）按标点切分，解析不出即留空并保留整行原文——
    空列不代表原书缺项，拆错比留原文更坏（会让人按错的作者去查）。
  - 未识别到书目节时如实写「未识别到」，不写「本书无参考文献」。

时序：清单一律从**交付目录的 03** 抽，并把 03 的 sha256 记进 `work/inventory.json`；
assemble 渲染 00 第七节时复核该指纹，03 改过而清单没重跑即当场告警（页号是旧页号）。

用法：
  python scripts/10_inventory.py --work <work> --out <交付目录> [--json]

产物：`<work>/inventory.json`（机读，assemble 消费）、`<work>/inventory.md`（人读全量）。
清单进 00 第七节由两路径 assemble 自动完成，本脚本不直接改 00。

退出码：0=完成（含「未识别到」这类空结果）；2=入参/文件缺失。
"""

import argparse
import json
import os
import sys

from _common import (  # 解释器守卫在 _common 内，必须先于其它第三方 import
    INV_JSON, INV_MD, build_inventory, derive_prefix,
    inventory_section_md, read_delivery03, safe_write, sha256_delivery03,
)


def main():
    ap = argparse.ArgumentParser(description="从交付的 03 抽取表 / 图 / 征引书目清单")
    ap.add_argument("--work", required=True, help="work 目录（清单落 <work>/inventory.json|md）")
    ap.add_argument("--out", required=True, help="交付目录（读其 03，不写交付件）")
    ap.add_argument("--json", action="store_true", help="stdout 只输出机读摘要")
    args = ap.parse_args()

    if not os.path.isdir(args.work):
        sys.stderr.write(f"[inventory] work 目录不存在：{args.work}\n")
        sys.exit(2)
    if not os.path.isdir(args.out):
        sys.stderr.write(f"[inventory] 交付目录不存在：{args.out}\n")
        sys.exit(2)

    prefix = derive_prefix(args.out)
    text = read_delivery03(args.out, prefix)
    if not text:
        sys.stderr.write(f"[inventory] 交付目录下未找到 03（{prefix}03_带页码全文*.md）：{args.out}\n"
                         "  清单从 03 抽，assemble 前无法运行；请先出 03。\n")
        sys.exit(2)

    sha = sha256_delivery03(args.out, prefix)
    md_name = f"{prefix}03_带页码全文.md"
    inv = build_inventory(text, md_name=md_name, md_sha256=sha)

    safe_write(os.path.join(args.work, INV_JSON),
               json.dumps(inv, ensure_ascii=False, indent=1) + "\n")
    # 人读版：全量，不套 00 的显示上限
    safe_write(os.path.join(args.work, INV_MD),
               inventory_section_md(inv, max_tables=10 ** 9, max_figures=10 ** 9, max_bib=10 ** 9))

    st = inv["stats"]
    summary = {
        "md": md_name, "md_sha256": sha, "chars": inv["chars"],
        "tables": st["tables"], "figures": st["figures"],
        "bib_sections": st["bib_sections"], "bib_items": st["bib_items"],
        "bib_parsed_pub": st["bib_parsed_pub"],
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"清单已抽取：{md_name}（{inv['chars']} 字符）")
        print(f"  表 {st['tables']} 个（HTML 表 {st['tbl_html']} 个，"
              f"无表头分隔线 {sum(1 for t in inv['tables'] if not t['has_sep'])} 个）")
        print(f"  图 {st['figures']} 幅")
        print(f"  征引文献 {st['bib_items']} 条（{st['bib_sections']} 节；"
              f"解析出出版项 {st['bib_parsed_pub']} 条）")
        if not st["tables"] and not st["figures"] and not st["bib_items"]:
            print("  ⚠️ 三类皆空：本书可能是纯文本古籍；但若书里确有图表，"
                  "先核 03 是否漏嵌（§6.4），不要当成「本来没有」。")
        print(f"产物：{os.path.join(args.work, INV_JSON)} / {INV_MD}")
        print("下一步：重跑 assemble 即可把清单写入 00 第七节（无需再手工贴）。")
    sys.exit(0)


if __name__ == "__main__":
    main()
