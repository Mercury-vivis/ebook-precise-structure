#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pipeline_state.py —— 阶段状态机（Q12，2026-11-29）

一句话：**从盘面事实推断「这本书做到哪一步、能不能安全重跑」，写一份人读的状态页。**

为什么需要：本流水线一次跑几十道工序、断在中间是常态（换底本、Agent 中断、闸报错停工、
隔天接着做）。此前「做到哪了」只存在于人的记忆和 git log 里——两者都不指向具体产物，
而 work 目录里几十个文件名长得差不多（fulltext_raw / fulltext_struct / fulltext_clean）。

与同类做法的分界（照 `cangjie-skill` 的思路但只取其形）：
  · 它靠人每阶段手填 `PIPELINE_STATE.md`。手填的状态是**声明**，不是事实；断了之后再回来，
    看到「阶段 3 已完成」也无法判断这句话今天还成不成立（底本换过？03 被手改过？）。
  · 本脚本一律**从盘面证据推断**：没有可核产物就是「未开始」，没有 100% 覆盖记录就是
    「未证明读完」。人不填任何东西，所以也不会填错。

第二项职责（Q13 的直接产物）——**重跑风险**：交付件 04 末尾记着 00/01/02/03 的 sha256
（assemble 定稿前算）。若当前 03 的 sha 与登记不符，说明交付后有人改过 03。
此时直接重跑 assemble 会把那些改动**冲掉且不留痕**。实测全库 394 本有 04 台账的书里，
165 本（88% 有指纹者）03 在交付后被改过——所以这一栏不是理论风险，是常态。

用法：
  python scripts/pipeline_state.py --work <work> --out <交付目录> [--json] [--no-reading-check]

产物：`<work>/PIPELINE_STATE.md`（覆盖写，内容全由本次盘面事实生成）。
顺带副作用：核覆盖率会调 `check_reading.py`，刷新 `work/reading_check.log`（--no-reading-check 可免）。

退出码：0=已生成；2=work 目录不存在。
"""

import argparse
import glob
import json
import os
import re
import sys

from _common import (derive_prefix, read_json_cn, read_text_cn,
                     reading_coverage_summary, sha256_file)

OK, WIP, TODO, BLOCK, NA, OPT, DRIFT = ("done", "partial", "todo", "blocked",
                                        "n/a", "optional", "drift")
MARK = {OK: "✅ 已完成", WIP: "🟡 进行中", TODO: "⬜ 未开始", BLOCK: "⛔ 受阻",
        NA: "➖ 不适用", OPT: "◻ 可选未做", DRIFT: "⚠️ 已脱离定稿"}
# 「下一步」只在**必经**阶段里挑；可选工序与不适用项不占位
_ADVANCE = (BLOCK, TODO, WIP, DRIFT)


def _n(work, pat):
    return len(glob.glob(os.path.join(work, pat)))


def _detect_kind(work, meta):
    """PDF 还是 EPUB：以 toc_tree.json（EPUB 的 NCX 产物）为准，退看 pagemap_desc。"""
    if os.path.isfile(os.path.join(work, "toc_tree.json")):
        return "EPUB"
    if "SEC" in str(meta.get("pagemap_desc", "")):
        return "EPUB"
    return "PDF"


def _parse_fingerprints(text):
    """从 04 的「五、交付指纹」行解析 {00: hex, 01: ..., 03: ...}。无则空 dict。"""
    m = re.search(r"^##\s*五、交付指纹\s*$(.*?)(?=^##\s|\Z)", text, re.S | re.M)
    if not m:
        return {}
    out = {}
    for k, _kind, h in re.findall(r"(0[0-4])\s*=\s*(sha256|md5)\s*:\s*([0-9a-fA-F]{32,64})", m.group(1)):
        out[k] = h.lower()
    return out


def _delivery_file(out, prefix, key, suffix):
    return os.path.join(out, f"{prefix}{key}_{suffix}.md")


SUFFIX = {"00": "梳理总览与目录对照", "01": "章节详解",
          "02": "脉络与速查卡", "03": "带页码全文", "04": "改错留痕"}


def _find_delivery(out, prefix, key):
    """交付件路径：先按标准名，再宽松 glob（防历史命名偏差）。"""
    p = _delivery_file(out, prefix, key, SUFFIX[key])
    if os.path.isfile(p):
        return p
    g = sorted(glob.glob(os.path.join(out, f"*{key}_{SUFFIX[key]}*.md")))
    return g[0] if g else ""


def probe(work, out, *, reading_check=True):
    """盘面事实 → 阶段状态 + 重跑风险。返回 dict（供渲染与 --json）。"""
    meta_p = os.path.join(work, "book_meta.json")
    meta = {}
    meta_err = ""
    if os.path.isfile(meta_p):
        try:
            meta = read_json_cn(meta_p)
        except Exception as e:                  # noqa: BLE001 —— 坏 meta 只降级本阶段判定
            meta_err = str(e)
    kind = _detect_kind(work, meta)
    prefix = derive_prefix(out) if os.path.isdir(out) else os.path.basename(os.path.normpath(work))
    stages = []

    def add(sid, name, status, evidence, action="", note=""):
        stages.append({"id": sid, "name": name, "status": status,
                       "evidence": evidence, "action": action, "note": note})

    # ---- S0 受理 ----
    if not meta:
        add("S0", "任务受理（书类型与元数据）", TODO,
            "work/book_meta.json 不存在" + (f"（读取失败：{meta_err}）" if meta_err else ""),
            "按 §3E 写 book_meta.json：book / type / chapters 三键必填，type 决定全流程模板。")
    else:
        miss = [k for k in ("book", "type", "chapters") if not meta.get(k)]
        if miss:
            add("S0", "任务受理（书类型与元数据）", WIP,
                f"book_meta.json 缺 {'/'.join(miss)}", "补齐上述键；type 未定则先按 §4 类型库与用户确认。")
        else:
            add("S0", "任务受理（书类型与元数据）", OK,
                f"类型「{meta.get('type')}」，{len(meta.get('chapters') or [])} 章，"
                f"{meta.get('total_phys', '?')} 页")

    # ---- S1 原样底本 ----
    raw = os.path.join(work, "fulltext_raw.txt")
    if os.path.isfile(raw):
        t = read_text_cn(raw)
        n_pg = len(re.findall(r"<<<PAGE", t))
        add("S1", "原样底本（法医底本）", OK if n_pg else WIP,
            f"fulltext_raw.txt：{n_pg} 个页锚，{len(t)} 字符" if n_pg else "fulltext_raw.txt 存在但无页锚（形态异常）",
            "" if n_pg else "核 01a_raw.py / 01a_ocr.py 是否正常产出（无锚则下游全部落空）。")
    else:
        add("S1", "原样底本（法医底本）", TODO, "work/fulltext_raw.txt 不存在",
            "python scripts/01a_raw.py <pdf> <work>（文字层劣化改 01a_ocr.py）" if kind == "PDF"
            else "python scripts/01b_extract_epub.py <epub> <work>")

    # ---- S2 结构 ----
    st_p = os.path.join(work, "fulltext_struct.txt")
    if kind == "PDF":
        if os.path.isfile(st_p):
            t = read_text_cn(st_p)
            n_anchor = len(re.findall(r"<<<PAGE\s+phys=\d+\s+book=", t))
            add("S2", "结构清洗（去书眉/页脚 + 页锚）", OK if n_anchor else WIP,
                f"fulltext_struct.txt：{n_anchor} 个 `phys/book` 锚" if n_anchor
                else "fulltext_struct.txt 存在但锚不含 book=（疑似拿 raw 顶替）",
                "" if n_anchor else "重跑 01b_struct.py；**raw 不能顶替 struct**，会静默得到 0 页。")
        else:
            add("S2", "结构清洗（去书眉/页脚 + 页锚）", TODO if os.path.isfile(raw) else BLOCK,
                "无 fulltext_struct.txt" + ("" if os.path.isfile(raw) else "（且无底本）"),
                "python scripts/01b_struct.py <pdf> <work> [--offset N]")
    else:
        add("S2", "结构清洗（EPUB 已并入 Stage 1）", NA, "EPUB 路径由 01b_extract_epub.py 一次完成")
        if os.path.isfile(os.path.join(work, "toc_tree.json")):
            add("S2e", "NCX 节锚细化", OK,
                "toc_tree.json 存在（SEC 已细化到节级）"
                if _n(work, "fulltext_struct.txt") else "toc_tree.json 存在")
        else:
            add("S2e", "NCX 节锚细化", TODO, "无 toc_tree.json",
                "python scripts/02_ncx_split_epub.py <epub> <work> --apply")

    # ---- P 预处理审计（可选件，只报做了几个）----
    pre = {"table_audit.md": "表格审计", "region_noise_log.md": "碎片剥离",
           "figure_gaps_report.md": "图缺口", "simplify_leak_report.md": "简繁抖动",
           "heading_map.md": "标题视图"}
    have = [v for k, v in pre.items() if os.path.isfile(os.path.join(work, k))]
    add("P", "预处理审计（可选）", OK if len(have) == len(pre) else OPT,
        f"已做 {len(have)}/{len(pre)}：{'、'.join(have)}" if have else "一件未做（可选工序，不阻断）",
        "" if len(have) == len(pre) else "按需补：00b 表审计 / 00c 剥噪 / 00d 图缺口 / 00e 简繁 / 00f 标题。",
        note="全为可选；缺件不等于书有问题，只说明这几项没查。")

    # ---- S3 语义清洗 ----
    n_corr = _n(work, os.path.join("corrections", "*.json"))
    n_notes = _n(work, os.path.join("notes", "*.md"))
    cov = ""
    _ap = os.path.join(work, "audit_report.md")
    if os.path.isfile(_ap):
        _m = re.search(r"(?m)^-\s*精读覆盖率（逐行）[：:]\s*(.+)$", read_text_cn(_ap))
        if _m:
            cov = _m.group(1).strip()
    if not cov:                                 # 没有 audit_report 才真去跑一遍检查
        cov = reading_coverage_summary(work) if reading_check else "— 未核（无 audit_report 且 --no-reading-check）"
    cov_ok = cov.startswith("✅")
    if n_corr or n_notes or os.path.isfile(os.path.join(work, "reading_progress.md")):
        add("S3", "语义清洗与分章精读", OK if (n_notes and cov_ok) else WIP,
            f"corrections {n_corr} 份 / notes {n_notes} 份；覆盖率：{cov}",
            "" if (n_notes and cov_ok) else
            "补 notes 或补读：覆盖率不是 100% 时不得进 Stage 5（纪律三）。")
    else:
        add("S3", "语义清洗与分章精读", TODO if os.path.isfile(st_p) else BLOCK,
            "无 corrections/ notes/ reading_progress.md",
            "按 §5 派工：每组分章 Agent 同批产出 corrections/*.json 与 notes/*.md，"
            "progress 由阅读者本人填。")

    # ---- S4/S6 交付五件 ----
    paths = {k: _find_delivery(out, prefix, k) for k in ("00", "01", "02", "03", "04")}
    has = {k: bool(v) for k, v in paths.items()}
    if has["03"] and has["04"]:
        add("S4", "组装 03 + 04", OK,
            f"03 {os.path.getsize(paths['03']) // 1024} KB / 04 {os.path.getsize(paths['04']) // 1024} KB")
    elif has["03"] or has["04"]:
        add("S4", "组装 03 + 04", WIP,
            f"只有 {'03' if has['03'] else '04'}，另一件缺",
            "重跑 assemble（两件必须同批产出，缺一件说明上一轮中断）。")
    else:
        add("S4", "组装 03 + 04", TODO if has["03"] or n_notes else BLOCK,
            "交付目录无 03/04",
            "python scripts/pipeline_assemble.py --work <work> --out <dir> --meta <meta>"
            if kind == "PDF" else
            "python scripts/assemble_epub.py --work <work> --out <dir> --meta <meta>")

    gate_p = os.path.join(work, "gate_report.md")
    if os.path.isfile(gate_p):
        # 判据只认 check_book 写的「- 结论：」行。初版用「含『阻断』字样」判，
        # 而报告里满是「报告项，不阻断」——正常交付被误判成未通过（实测该书 7/9 阶段全绿却报 🟡）。
        _g = read_text_cn(gate_p)
        _m = re.search(r"(?m)^-\s*结论[：:]\s*(.+?)\s*$", _g)
        verdict = _m.group(1) if _m else ""
        if verdict.startswith("通过"):
            add("S5", "终检（闸A/闸B/完整性）", OK, f"gate_report.md 结论：{verdict}")
        else:
            add("S5", "终检（闸A/闸B/完整性）", WIP,
                f"gate_report.md 结论：{verdict or '未见「结论」行'}",
                "按 gate_report.md 逐项处置；闸报错而书好 → 停工报告，不改计数。")
    else:
        add("S5", "终检（闸A/闸B/完整性）", TODO if has["03"] else BLOCK,
            "无 work/gate_report.md",
            "python scripts/check_book.py --work <work> --out <交付目录>")

    n_all = sum(1 for k in ("00", "01", "02") if has[k])
    add("S6", "生成 00 / 01 / 02", OK if n_all == 3 else (WIP if n_all else TODO if has["03"] else BLOCK),
        f"已出 {n_all}/3（{'、'.join(k for k in ('00', '01', '02') if has[k]) or '无'}）",
        "" if n_all == 3 else "重跑 assemble（00/01/02 与 03/04 同批产出，不单独生成）。")

    # ---- S7 定稿与指纹 ----
    fps = _parse_fingerprints(read_text_cn(paths["04"])) if has["04"] else {}
    risk = []
    if has["04"] and fps:
        for k in ("00", "01", "02", "03"):
            cur = sha256_file(paths[k]) if has[k] else ""
            risk.append({"key": k, "reg": fps.get(k, ""), "cur": cur,
                         "same": bool(cur) and cur == fps.get(k, "")})
        n_diff = sum(1 for r in risk if r["cur"] and not r["same"])
        add("S7", "定稿（交付指纹一致）", OK if n_diff == 0 else DRIFT,
            f"04 §五 登记 00/01/02/03 指纹；当前 {'全部一致' if n_diff == 0 else f'{n_diff} 件已被改动'}",
            "" if n_diff == 0 else "见第二节：**不要直接重跑 assemble**，先定这些改动记没记进 04。")
    elif has["04"]:
        add("S7", "定稿（交付指纹一致）", WIP, "04 无「五、交付指纹」行（未定稿或旧版交付）",
            "重跑 assemble 会在定稿时补记指纹。")
    else:
        add("S7", "定稿（交付指纹一致）", TODO if has["03"] else BLOCK, "无 04，无指纹可核")

    nxt = next((s for s in stages if s["status"] in _ADVANCE), None)
    return {"book": meta.get("book") or prefix, "kind": kind, "prefix": prefix,
            "work": work, "out": out, "stages": stages,
            "fingerprints": fps, "risk": risk,
            "next": nxt, "coverage": cov,
            "after_hook": os.path.isfile(os.path.join(work, "00_after.md"))}


def render(st, when=""):
    L = [f"# 《{st['book']}》流水线状态（{st['kind']} 路径）", "",
         "> 由 `scripts/pipeline_state.py` 从**盘面事实**推断" + (f"，{when}" if when else "") + "。",
         "> 本页不采信任何历史声明：拿不出可核产物的一律「未开始」，没有 100% 覆盖记录的一律「未证明读完」。",
         "> 重跑本脚本即刷新（除顺带刷新 `reading_check.log` 外不改动任何文件）。", "",
         "## 一、阶段状态", "",
         "| 阶段 | 状态 | 判定依据 |", "|---|---|---|"]
    for s in st["stages"]:
        L.append(f"| {s['id']} {s['name']} | {MARK[s['status']]} | {s['evidence']} |")
    L.append("")

    todo = [s for s in st["stages"] if s["status"] in _ADVANCE]
    if todo:
        L += ["### 待办（按顺序）", ""]
        for s in todo[:4]:
            if s["action"]:
                L.append(f"- **{s['id']} {s['name']}**（{MARK[s['status']]}）：{s['action']}")
            if s["note"]:
                L.append(f"  - {s['note']}")
        L.append("")

    # ---- 重跑风险 ----
    L += ["## 二、重跑风险（交付后被手改的产物）", ""]
    if not st["risk"]:
        L += ["04 里没有交付指纹：本批交付件**尚未定稿**，没有历史可丢，重跑是安全的。", ""]
    else:
        L += ["| 产物 | 04 登记 | 当前 | 结论 |", "|---|---|---|---|"]
        for r in st["risk"]:
            if not r["cur"]:
                verdict = "缺件"
            elif r["same"]:
                verdict = "一致"
            else:
                verdict = "**已被改动 ⚠️**"
            L.append(f"| {r['key']} | `{(r['reg'] or '—')[:12]}…` | "
                     f"`{(r['cur'] or '—')[:12]}…` | {verdict} |")
        L.append("")
        diff = [r for r in st["risk"] if r["cur"] and not r["same"]]
        if diff:
            keys = "、".join(r["key"] for r in diff)
            L += [f"> ⚠️ **{keys} 在 assemble 之后被改动过**。直接重跑 assemble 会把这些改动"
                  "**覆盖且事后不可查**（新 03 只体现台账里的改动，手改部分不留痕）。",
                  ">",
                  "> 三条出路，按顺序试：",
                  "> 1. 这些改动若已在 04 §四「撤销与人工修订」有记录 → 同步回 `corrections/` 台账，"
                  "再重跑（重跑后 03 仍保留它们）。",
                  "> 2. 改动未记录 → 先把当前交付件整体归档（`work/_bak/`），再补 04 §四，最后才重跑。",
                  "> 3. 只是想补一两个错字 → 走**修订路径**（§0）：定点改 03 + 04 留痕，**不重跑**。",
                  ""]
        if st["after_hook"]:
            L += ["> `work/00_after.md` 存在：00 的「成书过程」走的是后置钩子，重跑 assemble 会自动并入，"
                  "这部分**不会丢**。", ""]

    # ---- 下一步 ----
    L += ["## 三、下一步", ""]
    if st["next"]:
        L.append(f"**{st['next']['id']} {st['next']['name']}**（{MARK[st['next']['status']]}）")
        L.append("")
        if st["next"]["action"]:
            L.append(f"- {st['next']['action']}")
        if st["next"]["note"]:
            L.append(f"- {st['next']['note']}")
    else:
        L.append("全部阶段已完成；若仍要改，走修订路径（§0），不要重跑。")
    L.append("")
    L.append(f"> 覆盖率结论：{st['coverage']}")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description="从盘面事实推断流水线阶段与重跑风险")
    ap.add_argument("--work", required=True, help="work 目录")
    ap.add_argument("--out", required=True, help="交付目录（读其五件与 04 指纹）")
    ap.add_argument("--json", action="store_true", help="stdout 输出机读结果（不写 md）")
    ap.add_argument("--no-reading-check", action="store_true",
                    help="跳过覆盖率核算（不调 check_reading.py，收获快、代价是覆盖率一栏写「未核」）")
    args = ap.parse_args()

    if not os.path.isdir(args.work):
        sys.stderr.write(f"[pipeline_state] work 目录不存在：{args.work}\n")
        sys.exit(2)

    st = probe(args.work, args.out, reading_check=not args.no_reading_check)
    if args.json:
        print(json.dumps(st, ensure_ascii=False, indent=1))
        sys.exit(0)

    import datetime
    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    md = render(st, when)
    from _common import safe_write
    p = os.path.join(args.work, "PIPELINE_STATE.md")
    safe_write(p, md)

    done = sum(1 for s in st["stages"] if s["status"] == OK)
    print(f"已生成 {p}")
    print(f"  阶段 {done}/{len(st['stages'])} 完成；路径 {st['kind']}")
    if st["next"]:
        print(f"  下一步：{st['next']['id']} {st['next']['name']}（{MARK[st['next']['status']]}）")
    diff = [r["key"] for r in st["risk"] if r["cur"] and not r["same"]]
    if diff:
        print(f"  ⚠️ 交付后被改动：{'、'.join(diff)} —— 直接重跑 assemble 会覆盖，见 md 第二节")
    sys.exit(0)


if __name__ == "__main__":
    main()
