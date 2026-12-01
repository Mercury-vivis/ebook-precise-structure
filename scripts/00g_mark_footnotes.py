#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""00g_mark_footnotes.py —— 把「混在正文流里的注文」标成页末引用块 `> 〔注〕原文`
（候选清单 + 人裁 + 原地标注，幂等可回退）

为什么要有这一步
  03 带页码全文要「脚注与正文分得开」。现状三种来源：
    来源A·被剥离：book_ocr 把 footnote 剥进 _版式区块.md → other_strip_log.md，
                 由 gen_footnote_restore.py 按页锚搬回页末，形态 `> 〔注〕`。
    来源B·在正文：注文本就混在正文段落流里（部分上游 md 自带 `> ①…`，多数
                 连 `>` 都没有），03 里与正文无法区分——**本脚本处理的即此类**。
    来源C·注本结构：EPUB 注本走 01b_annotated.py 的 `〖注〗` 记号，形态不同。
  本脚本不搬动位置、只做「原地加前缀」：注文行变 `> 〔注〕原文`，位置不动。
  这样 03 由 `03 = fulltext_struct + corrections` 自动带出，闸B 天然零差异。

判据（四路信号，按可信度降序，全部进候选清单交人复核）
  comm      上游竖版 OCR 的「三家注标志词」命中（索隱曰／正義曰／集解…）。
            语义判定，精度最高，命中即认。
  note      上游竖版 OCR 的小字标记。**语义是「小字/孤立块」而非「注文」**：
            实测春秋左传注抓的是「楊伯峻編著」「（修訂本）」，史记抓的是
            CIP 版权页。故必须再过一道「书名页/版权页形态」剔除，才作候选。
  geometry  几何自算（复用 preprocess_nonbody 的锚定与分类）。**仅横版**：
            竖版的通栏/字号判据不成立（实测通栏行 0%），竖版一律跳过。
  text      无格式附档时的文本形态（圈码／[n]／【注释】／「注：」开头）。
            置信度最低——正文列表也用圈码，只能作提示。

  为什么不出「自动判定」而只出「候选清单」：判注是语义判断，上游信号会把版权页
  判成注、几何规则会把段末短行判成注。写成自动落盘就是假标记，比不标更有害——
  它以「已识别」的姿态进 03，后面无从分辨哪些是机器猜的。故脚本只呈现事实与
  来源标记，判断归人（与 §0.4 标题定级同一套范式）。

双向
  miss  疑似漏标：正文流里判为注、但当前行没有 `> 〔注〕` —— 要处理的主体。
  over  疑似误标：当前行已有 `> 〔注〕`，但信号判它不像注文（如很短、带版权词）
        或该页注文数与正文比例异常 —— 供人回头核对，防「标错比不标更糟」。

四态
  --work <work>                     出候选清单 + 报告 + 裁决模板（只读 struct）
  --work <work> --check             校验裁决文件（动作合法／行能否定位）
  --work <work> --apply             按裁决落 `> 〔注〕`，写台账
  --work <work> --apply --strip     按台账回退（逐字节还原）

完成判据（不设闸，靠流程约束，见 SKILL §3F）
  `footnote_candidates.json` 存在 + `footnote_decisions.json` 存在（全 skip 也要落
  文件）+ 未定位项已逐条处置，三者齐备才算「脚注已分」完成，之后才切章派工。
  退出码恒 0（缺 struct 为 2），漏标不阻断——与 00f 同口径。

产物
  work/footnote_candidates.json  候选清单（phys／struct 行号／原文／信号／置信度／方向）
  work/footnote_report.md        人读参考视图（按页分组，标信号来源）
  work/footnote_decisions.json   裁决模板（只写要处理的，未写即保持原样）
  work/footnote_mark.json        apply 台账（--strip 回退依据）
"""
import argparse
import json
import os
import re
import sys

from _interp_guard import ensure_interpreter  # noqa: E402

ensure_interpreter()

from _common import read_text_cn, safe_write, norm_line  # noqa: E402
import preprocess_nonbody as PNB  # noqa: E402

PAGE_ANCHOR_RE = re.compile(r"^<<<PAGE\s+phys=(\d+)[^>]*>>>")
MARK = "> 〔注〕"
STRUCT_FILE = "fulltext_struct.txt"
RAW_FILE = "fulltext_raw.jsonl"
CAND_FILE = "footnote_candidates.json"
REPORT_FILE = "footnote_report.md"
DECISION_FILE = "footnote_decisions.json"
LEDGER_FILE = "footnote_mark.json"

# 书名页／版权页／出版信息形态词：出现且行短，即判「非注文材料」，从 note 轨剔除。
# 依据是实测样本（史记竖版 note=True 主要抓的是 CIP 版权页）。只在短行成立——
# 真注文里引出版社、引版本信息是常事，长行一律不按此剔除。
MATTER_RE = re.compile(
    r"圖書在版編目|图书在版编目|\bCIP\b|ISBN|書\s*號|书\s*号|出版發行|出版发行|"
    r"印\s*刷|開\s*本|开\s*本|字\s*數|字\s*数|版\s*次|印\s*次|定\s*價|定\s*价|"
    r"責任編輯|责任编辑|封面設計|封面设计|装帧设计|裝幀設計"
)
# 强特征：这些几乎只出现在版权页/书名页，出现即判（不受行长限制）。
# 实测两处必须拦：荀子新注 phys=3「850×1168毫米1/32 18十印张 434千字…印数：
# 1—26，000册」60 余字；史记竖版 note 轨抓到的「〔漢〕司馬遷撰〔宋〕裴駰集解…」
# 「Ⅰ. 史… Ⅱ. ①司…」「中國版本圖書館 CIP 數據核字(2014)第 160295 號」——
# 它们同属「小字层」却不是注文，属书名页/版权页/CIP 分类。
MATTER_STRONG_RE = re.compile(
    r"\d+\s*[×xX]\s*\d+\s*毫米|\d+\s*[十百千]?[千字]\b|印\s*数\s*[：:]|"
    r"第\s*\d+\s*版\s*\d|統一書號|统一书号|新华书店.*发行|新華書店.*發行|"
    r"\bCIP\b|中國版本圖書館|中国版本图书馆|"
    r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]\s*[.、]|"
    r"^卷\s*第?\s*[一二三四五六七八九十百\d]+|"
    r"^〔[^〕]{1,4}〕.{0,24}(?:撰|編|编|譯|译|校|注)"
)
# 文本形态判注（无格式附档时的降级轨）：圈码／[n]／【n】／（n）／「注：」开头。
TEXT_NOTE_RE = re.compile(
    r"^(?:[①-⑳⒈-⒛]|[\[［【〔]\s*\d{1,3}\s*[\]］】〕]"
    r"|[（(]\s*\d{1,3}\s*[）)]|注\s*[一二三四五六七八九十\d]*\s*[：:.])"
)
# 行内注号：出现在行中间而非行首，说明这是「正文里带注号引用」的段落，不是注文。
# 用于剔除跨页续行的误报（实测荀子新注 phys=14 首行「君子不近，庶人不服⑦。其质
# 非不美也…⑦⑧⑨」是正文段，被当成续行候选）。
INLINE_MARK_RE = re.compile(r"[①-⑳⒈-⒛]")
# 目录行形态：短行且以页码结尾（「五非相……….50」「二十一解蔽…343」「二十三性恶389」）。
# 目录页整页是小字，几何判据会把每行都判成注——它不是注，是目录。
# 判据：≤20 字 + 结尾 1–4 位数字 + 不含句读标点（注文几乎必带标点）。
TOC_LINE_RE = re.compile(r"^[^。，、；：！？]{1,20}\d{1,4}\s*$")


# ── struct 切页块 ────────────────────────────────────────────────────────
def split_pages(lines):
    """返回 [(phys, [(行号, 行文本)])]；锚行本身不进正文行列表。首个锚之前的导言丢弃。"""
    pages, cur, buf = [], None, []
    for i, ln in enumerate(lines):
        m = PAGE_ANCHOR_RE.match(ln)
        if m:
            if cur is not None:
                pages.append((cur, buf))
            cur, buf = int(m.group(1)), []
            continue
        if cur is not None:
            buf.append((i, ln))
    if cur is not None:
        pages.append((cur, buf))
    return pages


def load_raw(path):
    """读 fulltext_raw.jsonl（一行一块）。文件缺失/空 → 空列表（走 text 轨）。"""
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


# ── 形态判据 ─────────────────────────────────────────────────────────────
def is_front_matter(text):
    """书名页／版权页形态。

    强特征（开本／印数／千字／统一书号／新华书店发行）出现即判，不受行长限制；
    弱特征（出版／印刷／版次…）只在短行（≤24 字）成立——真注文里引出版社、
    引版本信息是常事，长行按弱特征判会把注文误剔。
    """
    t = (text or "").strip()
    if not t:
        return False
    if MATTER_STRONG_RE.search(t):
        return True
    if len(t) > 24:
        return False
    return bool(MATTER_RE.search(t))


def is_nonnote_material(text):
    """非注文材料（版权页／书名页／目录行）：整页小字但并非注文。

    实测两例必须剔除：phys 3「中华书局出版…重庆新华印刷厂印刷」（版权页）、
    phys 9「五非相……….50」（目录行）。它们字号小，几何判据一律判注；若不剔，
    03 里版权页与目录会被标成脚注，比不标更误导。
    """
    t = (text or "").strip()
    return is_front_matter(t) or bool(TOC_LINE_RE.search(t))


def is_marked(line):
    """该 struct 行是否已带注文标记（`> 〔注〕` 或上游已有的 `> ` 引用块）。"""
    s = line.lstrip()
    return s.startswith("> 〔注〕") or s.startswith(">〔注〕")


def strip_mark_prefix(line):
    """去掉本脚本加的 `> 〔注〕` 前缀，还原该行原貌（保留原有缩进）。

    为什么需要它：apply 之后行文本变成 `> 〔注〕原文`，而裁决/台账里记的是
    原文。若不先剥前缀再比对，第二次 apply 会认不出「自己刚标过的那行」，
    报成「找不到该行」；strip 更会一条都回退不了（实测踩过）。
    """
    indent = len(line) - len(line.lstrip())
    s = line[indent:]
    for p in ("> 〔注〕", ">〔注〕"):
        if s.startswith(p):
            return line[:indent] + s[len(p):]
    return line


def looks_like_note_text(text):
    """文本形态像注文（圈码／[n]／【注释】／「注：」开头）。置信度低，仅作提示。"""
    return bool(TEXT_NOTE_RE.match((text or "").lstrip()))


# ── 信号判定：一条 raw 块 → (signal, confidence) 或 None ──────────────────
def decide_signal(block, vertical, frame, page_w, page_h):
    """按四路信号判该块是否为注文。返回 (signal, confidence) 或 None。

    优先级即可信度：comm > note（过形态剔除）> geometry（仅横版）。
    """
    text = str(block.get("text", "")).strip()
    if not text:
        return None
    if block.get("comm") is True:
        return "comm", "high"
    if is_nonnote_material(text):
        return None                # 版权页/书名页/目录行：小字但不是注文
    if block.get("note") is True:
        return "note", "mid"
    if vertical:
        return None                # 竖版几何判据不成立，不硬猜
    kind = PNB.classify_nonbody(
        block.get("size"), block.get("color"), block.get("bbox"),
        page_w, page_h, frame["anchor"],
        body_x1=frame["body_x1"], body_x2=frame["body_x2"],
        body_y_top=frame["body_y_top"], body_y_bot=frame["body_y_bot"],
    )
    if kind == "zhu":
        return "geometry", "mid"
    return None


def map_to_struct(raw_block, page_rows, used):
    """把一条 raw 块映射到 struct 行号。返回 (行号, 行文本) 或 None。

    三级匹配，从严到宽：
      1. 归一后等值（OCR 断行一致时命中）
      2. struct 行包含 raw 文本（struct 把多块合了一行）
      3. raw 文本包含 struct 行，且 struct 行 ≥ 8 字（struct 断得比 raw 细）
    命中即占位（used），防一行被多条 raw 重复认领。
    """
    target = norm_line(raw_block.get("text", ""))
    if not target:
        return None
    for lineno, text in page_rows:
        if lineno in used:
            continue
        if norm_line(text) == target:
            used.add(lineno)
            return lineno, text
    for lineno, text in page_rows:
        if lineno in used:
            continue
        nt = norm_line(text)
        if nt and len(nt) >= 8 and nt in target:
            used.add(lineno)
            return lineno, text
    for lineno, text in page_rows:
        if lineno in used:
            continue
        nt = norm_line(text)
        if nt and len(nt) >= 8 and target in nt:
            used.add(lineno)
            return lineno, text
    return None


def build_candidates(pages, raw_blocks):
    """产出候选列表。返回 (items, stats)。

    items: [{phys, lineno, text, signal, confidence, direction, hint}]
    stats: {raw, matched, miss, over, unmapped, vertical}
    """
    by_phys = {}
    for phys, rows in pages:
        by_phys.setdefault(phys, []).extend(rows)
    page_rows = {phys: sorted(rows) for phys, rows in by_phys.items()}

    raw_pages = {}
    for b in raw_blocks:
        raw_pages.setdefault(b.get("phys"), []).append(b)

    vertical = PNB.detect_vertical(raw_blocks)[0] if raw_blocks else False
    frame = PNB.compute_frame(raw_pages) if raw_blocks else None

    items, used = [], set()
    matched = unmapped = 0
    for phys, blocks in raw_pages.items():
        rows = page_rows.get(phys)
        if not rows:
            unmapped += len(blocks)
            continue
        page_w = 1.0
        page_h = 1.0
        for b in blocks:
            bbox = b.get("bbox")
            if isinstance(bbox, (list, tuple)) and len(bbox) >= 4:
                try:
                    page_w = max(page_w, float(bbox[2]))
                    page_h = max(page_h, float(bbox[3]))
                except (TypeError, ValueError):
                    pass
        for b in blocks:
            sig = decide_signal(b, vertical, frame, page_w, page_h)
            if not sig:
                continue
            hit = map_to_struct(b, rows, used)
            if not hit:
                unmapped += 1
                continue
            # 形态判据在 struct 行上再做一次：OCR 常把目录行切成「七 仲尼……」
            # 与「77」两块，raw 块本身看不出是目录，映射到的 struct 行才完整。
            if is_nonnote_material(hit[1]):
                continue
            matched += 1
            items.append({
                "phys": phys,
                "lineno": hit[0],
                "text": hit[1],
                "signal": sig[0],
                "confidence": sig[1],
                "direction": "agree" if is_marked(hit[1]) else "miss",
                "hint": _hint(hit[1]),
            })

    # 文本形态轨**始终跑**，不是「无附档才用」的降级：几何判据只能认出「字号明显
    # 不同」的注，同字号注释本（注与正文同级、仅缩进不同）一块都认不出——实测荀子
    # 新注 24025 块仅命中 449 条，而注文本就以圈码独立成段、文本轨能认出三千余条。
    # 两轨互补：几何认「小字注」，文本认「注号开头」，去重后合并。
    seen = {it["lineno"] for it in items}
    for phys, rows in page_rows.items():
        for lineno, text in rows:
            if lineno in seen or is_marked(text) or not text.strip():
                continue
            if looks_like_note_text(text) and not is_nonnote_material(text):
                seen.add(lineno)
                items.append({
                    "phys": phys, "lineno": lineno, "text": text,
                    "signal": "text", "confidence": "low",
                    "direction": "miss", "hint": _hint(text),
                })

    _add_continuation_items(items, page_rows)
    _add_over_items(items, page_rows)
    items.sort(key=lambda it: (it["phys"], it["lineno"]))
    stats = {
        "raw": len(raw_blocks),
        "matched": matched,
        "miss": sum(1 for it in items if it["direction"] == "miss"),
        "agree": sum(1 for it in items if it["direction"] == "agree"),
        "over": sum(1 for it in items if it["direction"] == "over"),
        "unmapped": unmapped,
        "vertical": vertical,
    }
    return items, stats


def _add_over_items(items, page_rows):
    """补「已标但形态可疑」候选（direction=over）：回头核对标错没有。

    为什么要有这一向：`> 〔注〕` 一旦标错，03 里正文被当成脚注、或版权页被标成
    脚注，读者无从分辨——标错比不标更糟。故对已标行再扫一遍形态：极短（≤4 字）、
    出版信息形态、目录行形态，任一命中即列为 over 供人核。它不自动改动任何行。
    """
    seen = {(it["phys"], it["lineno"]) for it in items}
    for phys, rows in page_rows.items():
        for lineno, text in rows:
            if (phys, lineno) in seen or not is_marked(text):
                continue
            body = strip_mark_prefix(text).strip()
            if not body:
                continue
            reasons = []
            if len(body) <= 4:
                reasons.append(f"极短({len(body)}字)")
            if is_front_matter(body):
                reasons.append("出版信息形态")
            if TOC_LINE_RE.search(body):
                reasons.append("目录行形态")
            if not reasons:
                continue
            items.append({
                "phys": phys, "lineno": lineno, "text": text,
                "signal": "form", "confidence": "low", "direction": "over",
                "hint": "、".join(reasons) + "（已标，形态可疑，请核对）",
            })


def _hint(text):
    """给候选加一行形态提示（不构成判定，只帮人快速扫读）。"""
    t = strip_mark_prefix(text or "").strip()   # 已标行先剥前缀，否则判不出注号开头
    bits = []
    if len(t) <= 12:
        bits.append(f"短行({len(t)}字)")
    if is_front_matter(t):
        bits.append("出版信息形态")
    if TOC_LINE_RE.search(t):
        bits.append("目录行形态")
    if looks_like_note_text(t):
        bits.append("注号开头")
    if t.endswith(("。", "！", "？", "”", "」")):
        bits.append("句末标点")
    return "、".join(bits)


def _add_continuation_items(items, page_rows):
    """补「跨页续行」候选：页首短段可能是上页注文被页锚截断的尾巴。

    实测依据（荀子新注 phys=12）：上页末条注 ② 被页锚切成两半，本页首行
    「事例，形象地说明了后来者居上的事实。」正是它的下半截——它不以注号开头，
    任何“注号开头”判据都抓不到，但它确实是注文，漏了 03 里就会孤零零夹在
    正文段之间。

    判据刻意保守：只有该页已有 ≥2 条注号候选（说明这页是集中注释版式）、
    且页首首个非空行短于 60 字时，才列为首个候选。**仍只是低置信提示**——
    正文段也会落在页首，是注是正文由人读上下文定。
    """
    for phys, rows in page_rows.items():
        page_items = [it for it in items if it["phys"] == phys]
        if len(page_items) < 2:
            continue
        first_note_ln = min(it["lineno"] for it in page_items)
        for lineno, text in rows:
            if lineno >= first_note_ln:
                break
            t = text.strip()
            if not t:
                continue
            if is_marked(t) or looks_like_note_text(t):
                break
            if INLINE_MARK_RE.search(t):
                break        # 行内有注号 = 正文在引用注，不是续行
            if len(t) <= 60:
                items.append({
                    "phys": phys, "lineno": lineno, "text": text,
                    "signal": "continuation", "confidence": "low",
                    "direction": "miss",
                    "hint": "页首短段，疑为上页注文的跨页续行（请对照上页末条注）",
                })
            break        # 只看页首首个非空行


# ── 落盘 ─────────────────────────────────────────────────────────────────
def write_candidates(work, items, stats, struct_path):
    obj = {
        "purpose": "00g 脚注候选清单：脚本只呈现事实与信号来源，判断归人",
        "struct": os.path.basename(struct_path),
        "_meta": {
            "vertical": stats["vertical"],
            "raw_blocks": stats["raw"],
            "matched": stats["matched"],
            "miss": stats["miss"],
            "agree": stats["agree"],
            "over": stats["over"],
            "unmapped": stats["unmapped"],
            "signals": ["comm", "note", "geometry", "text", "continuation", "form"],
            "note": "comm=上游三家注标志词；note=上游小字层；geometry=几何自算(仅横版)；"
                    "text=文本形态(注号开头)；continuation=跨页续行；form=已标但形态可疑",
        },
        "total": len(items),
        "items": items,
    }
    p = os.path.join(work, CAND_FILE)
    safe_write(p, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    return p


def write_report(work, items, stats):
    """人读视图：按页分组，逐条给行号／信号／方向／形态提示。"""
    lines = [
        "# 脚注候选清单（00g）",
        "",
        f"> 格式：排版={'竖版' if stats['vertical'] else '横版'}；"
        f"格式附档 {stats['raw']} 块，映射命中 {stats['matched']} 条，"
        f"候选 {len(items)} 条（漏标 {stats['miss']} / 已标符 {stats['agree']} / "
        f"误标可 {stats['over']}），"
        f"无法映射 {stats['unmapped']} 条。",
        ">",
        "> 信号：`comm` 三家注标志词（高）／`note` 上游小字（中）／"
        "`geometry` 几何自算（中，仅横版）／`text` 文本形态（低）／"
        "`continuation` 跨页续行（低）／`form` 形态可疑（低）。",
        "> 方向：`miss` 疑似漏标（正文里的注文，待标）；`agree` 已标且信号相符（无需处理）；"
        "`over` 已标但形态可疑（待核）。",
        "> **脚本只报事实，不判定对错**；确认要标的写进 `footnote_decisions.json` 再 `--apply`。",
        "",
    ]
    if not items:
        lines.append("_无候选。_")
    else:
        cur = None
        for it in items:
            if it["phys"] != cur:
                cur = it["phys"]
                lines.append(f"## phys {cur}")
                lines.append("")
                lines.append("| 行号 | 方向 | 信号 | 提示 | 原文 |")
                lines.append("|---:|---|---|---|---|")
            txt = it["text"].replace("|", "\\|")
            if len(txt) > 90:
                txt = txt[:90] + "…"
            lines.append(f"| {it['lineno']} | {it['direction']} | "
                         f"{it['signal']}/{it['confidence']} | {it['hint']} | {txt} |")
    p = os.path.join(work, REPORT_FILE)
    safe_write(p, "\n".join(lines) + "\n")
    return p


def write_decision_template(work, items):
    """裁决模板：decisions 为空即「全部保持原样」（与 00f 同语义）。"""
    p = os.path.join(work, DECISION_FILE)
    obj = {
        "_meta": {
            "note": "只写要处理的条目；未写即保持原样。"
                    "action=mark 落 `> 〔注〕`；action=skip 显式记录看过不改（需 reason）。"
                    "定位键：(phys, text)——text 为 struct 中该行原文，不需行号（重跑行号会变）。",
            "candidates": len(items),
            "how": "读 footnote_report.md 后填写；全 skip 也要落文件，作为「已复核」凭证",
        },
        "decisions": [],
    }
    safe_write(p, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    return p


# ── 裁决执行 ─────────────────────────────────────────────────────────────
def load_decisions(work):
    p = os.path.join(work, DECISION_FILE)
    if not os.path.isfile(p):
        return None
    try:
        obj = json.loads(read_text_cn(p))
    except ValueError:
        return None
    return obj.get("decisions", [])


def check_decisions(work):
    """校验裁决文件本身：动作合法、必填 reason、条目能在 struct 定位。返回问题列表。"""
    decs = load_decisions(work)
    if decs is None:
        print(f"[i] 未找到 {DECISION_FILE}：视为尚未复核（流程要求出清单后必须落此文件）。")
        return []
    lines = read_text_cn(os.path.join(work, STRUCT_FILE)).splitlines()
    pages = {phys: rows for phys, rows in split_pages(lines)}
    problems = []
    for i, d in enumerate(decs):
        act = d.get("action")
        if act not in ("mark", "skip"):
            problems.append(f"#{i}: action 非法（{act}），只允许 mark/skip")
            continue
        if act == "skip" and not (d.get("reason") or "").strip():
            problems.append(f"#{i}: skip 必须写 reason")
        phys = d.get("phys")
        rows = pages.get(phys)
        if rows is None:
            problems.append(f"#{i}: phys {phys} 在 struct 中无页锚")
            continue
        if not any(norm_line(t) == norm_line(d.get("text", "")) for _, t in rows):
            problems.append(f"#{i}: phys {phys} 中找不到该行原文，裁决无法定位")
    if problems:
        print(f"[!] {DECISION_FILE} 有 {len(problems)} 处问题：")
        for x in problems:
            print("    " + x)
    else:
        print(f"[✔] {DECISION_FILE} 校验通过（{len(decs)} 条裁决）")
    return problems


def apply_decisions(work):
    """按裁决在 struct 原地加 `> 〔注〕`，写台账。返回 (新增数, 跳过数, 未定位数)。"""
    decs = load_decisions(work)
    if decs is None:
        print(f"[i] 未找到 {DECISION_FILE}：未裁决不落盘。先跑无参形式出清单与模板。")
        return 0, 0, 0
    struct_path = os.path.join(work, STRUCT_FILE)
    lines = read_text_cn(struct_path).splitlines()
    pages = {}
    for phys, rows in split_pages(lines):
        pages[phys] = rows

    ledger = load_ledger(work)
    known = {(it.get("phys"), norm_line(it.get("text", ""))) for it in ledger}
    new_items, changed, skipped, missing = [], 0, 0, 0

    for d in decs:
        if d.get("action") != "mark":
            skipped += 1
            continue
        phys, target = d.get("phys"), norm_line(d.get("text", ""))
        rows = pages.get(phys) or []
        hit = next((ln for ln, t in rows if norm_line(t) == target), None)
        if hit is None:
            # 二次 apply：该行已带前缀，比对时先剥掉再认
            hit = next((ln for ln, t in rows
                        if norm_line(strip_mark_prefix(t)) == target), None)
        if hit is None:
            missing += 1
            print(f"[!] phys {phys} 找不到该行（{d.get('text', '')[:40]}…），跳过")
            continue
        if is_marked(lines[hit]):
            skipped += 1     # 幂等：已标过
            continue
        if (phys, target) in known:
            skipped += 1     # 台账已登记（可能上次 apply 后又被手工还原），不重复
            continue
        lines[hit] = MARK + lines[hit]
        new_items.append({"phys": phys, "text": lines[hit][len(MARK):],
                          "lineno_at_apply": hit + 1})
        changed += 1

    if changed:
        safe_write(struct_path, "\n".join(lines) + "\n")
        save_ledger(work, ledger + new_items)
    print(f"[i] 裁决 {len(decs)} 条：新标 {changed} / 跳过 {skipped} / 未定位 {missing}")
    if changed:
        print(f"[✔] 已在 {STRUCT_FILE} 原地标注 {changed} 行，台账 {LEDGER_FILE} 已更新。")
        print("ℹ 下一步：重跑 assemble（03 即带 `> 〔注〕`），再跑 check_book 核闸A/闸B。")
    else:
        print("[i] 零改动。")
    return changed, skipped, missing


def load_ledger(work):
    p = os.path.join(work, LEDGER_FILE)
    if not os.path.isfile(p):
        return []
    try:
        return json.loads(read_text_cn(p)).get("items", [])
    except (ValueError, OSError):
        return []


def save_ledger(work, items):
    obj = {
        "purpose": "00g 台账：记录由本脚本加的 `> 〔注〕` 前缀，供 --strip 精确回退",
        "target": STRUCT_FILE,
        "items": items,
    }
    safe_write(os.path.join(work, LEDGER_FILE),
               json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def strip_marks(work):
    """按台账删掉本脚本加的 `> 〔注〕` 前缀（只删前缀，不动行内容与位置）。"""
    ledger = load_ledger(work)
    if not ledger:
        print("[i] 台账为空或不存在，无需回退。")
        return 0
    struct_path = os.path.join(work, STRUCT_FILE)
    lines = read_text_cn(struct_path).splitlines()
    pages = {}
    for phys, rows in split_pages(lines):
        pages[phys] = rows
    removed = 0
    for it in ledger:
        phys, target = it.get("phys"), norm_line(it.get("text", ""))
        for ln, t in pages.get(phys) or []:
            if is_marked(t) and norm_line(strip_mark_prefix(t)) == target:
                lines[ln] = strip_mark_prefix(t)
                removed += 1
                break
    print(f"[i] 台账 {len(ledger)} 条，正文命中并回退 {removed} 条。")
    if removed:
        safe_write(struct_path, "\n".join(lines) + "\n")
    p = os.path.join(work, LEDGER_FILE)
    if os.path.isfile(p):
        os.remove(p)
    print("[✔] 已回退（非本脚本所加的 `> 〔注〕` 不受影响）。")
    return removed


# ── CLI ──────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(
        description="识别混在正文流里的注文，出候选清单，按裁决原地标 `> 〔注〕`（幂等可回退）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
四态：
  --work <work>                出候选清单 + 报告 + 裁决模板（只读 struct）
  --work <work> --check        校验裁决文件
  --work <work> --apply        按裁决落 `> 〔注〕`
  --work <work> --apply --strip 按台账回退

完成判据：候选清单 + 裁决文件（全 skip 也要落）齐备，才算脚注已分。
        """)
    ap.add_argument("--work", required=True, help="工作目录（含 fulltext_struct.txt）")
    ap.add_argument("--jsonl", default="", help=f"格式附档路径；缺省取 work/{RAW_FILE}")
    ap.add_argument("--apply", action="store_true", help="落盘（默认只出清单，不写 struct）")
    ap.add_argument("--strip", action="store_true", help="按台账回退本脚本加的前缀")
    ap.add_argument("--check", action="store_true", help="只校验裁决文件")
    args = ap.parse_args()

    struct_path = os.path.join(args.work, STRUCT_FILE)
    if not os.path.isfile(struct_path):
        print(f"[错误] 未找到 {STRUCT_FILE}：{struct_path}")
        return 2

    if args.strip:
        strip_marks(args.work)
        return 0
    if args.check:
        check_decisions(args.work)
        return 0
    if args.apply:
        apply_decisions(args.work)
        return 0

    lines = read_text_cn(struct_path).splitlines()
    pages = split_pages(lines)
    if not pages:
        print("[i] fulltext_struct.txt 无页锚，无法分页（路径三/EPUB 均应有页锚）。")
        return 0

    raw_path = args.jsonl or os.path.join(args.work, RAW_FILE)
    raw_blocks = load_raw(raw_path)
    if not raw_blocks:
        print(f"[i] 无格式附档（{os.path.basename(raw_path)}）：降级为文本形态扫描，置信度低。")
        print("    路径三请确认 book_ocr 已产 `<名>_blocks.jsonl`（默认产出），"
              "并用 00_ingest_bookocr.py（默认接入）转出 fulltext_raw.jsonl。")

    items, stats = build_candidates(pages, raw_blocks)
    cp = write_candidates(args.work, items, stats, struct_path)
    rp = write_report(args.work, items, stats)
    dp = write_decision_template(args.work, items)

    print(f"[i] 排版={'竖版' if stats['vertical'] else '横版'}；"
          f"格式附档 {stats['raw']} 块 → 映射命中 {stats['matched']} 条")
    print(f"[✔] 候选 {len(items)} 条（漏标 {stats['miss']} / 已标符 {stats['agree']} / "
          f"误标可 {stats['over']}），无法映射 {stats['unmapped']} 条")
    print(f"    {os.path.basename(cp)} / {os.path.basename(rp)} / {os.path.basename(dp)}")
    print("ℹ 下一步：读报告逐条核，把要标的写进 footnote_decisions.json（action=mark），"
          "再 --apply；全 skip 也要落文件，作为已复核凭证。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
