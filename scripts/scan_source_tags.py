#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scan_source_tags.py —— 陈述来源标签扫描（v1.28.0 新增 · P0）

用途：精读笔记（notes/*.md，含 01_章节详解.md）里的每条陈述，其来源归属必须可辨。
本工具机械扫描四类来源标签的覆盖情况，并抓出「疑似推断但未标注」的句子——
这是把「正确性优先」从纠错层推进到**陈述层**的关键一环：错字查完还不够，
还得说清楚哪些话是原文、哪些话是精读者自己的推断。

四类来源标签（写法见 SKILL.md §6.7，全角括号，与既有 〔存疑〕 记号同族）：
  〔A 原意〕  作者原意 / 原文直引——可在底本逐字回查
  〔B 事实〕  原文载明的事实或数据（转述，非直引，但可回查到）
  〔C 推断〕  精读者（AI）的合理推断，原文无直接依据
  〔D 未验证〕 不可验证 / 待核（含联网也查不到的）

**负向标注原则（精简优先）**：A/B 属「原文层」，是笔记的默认层，**不强制逐条标**；
只有 C/D 这类「非原文层」陈述**必须标**。本工具因此只把 C/D 缺失判为问题。

用法：
  python scan_source_tags.py --work <work目录>            # 扫 work/notes/
  python scan_source_tags.py --notes <notes目录>          # 直接指定目录
  python scan_source_tags.py --work <work> --strict       # 疑似未标 >0 即退出 1（可作交付前自检）
  python scan_source_tags.py --work <work> --report <路径> # 指定报告落点（默认 work/source_tag_report.md）
  python scan_source_tags.py --work <work> --out <交付目录> # 另核引用红线（单条 ≤100 字 / 总量 ≤5%）

退出码：0=无问题（或仅报告）；1=--strict 下存在疑似未标推断；2=入参/目录缺失。
"""

import argparse
import os
import re
import sys

from _common import (safe_write, extract_quote_section, read_delivery03, derive_prefix,
                     _strip_citation_anchor, _strip_citation_quotes)

# 四类标签（顺序即报告输出顺序）
TAGS = [
    ("〔A 原意〕", "A", "作者原意 / 原文直引"),
    ("〔B 事实〕", "B", "原文载明事实或数据"),
    ("〔C 推断〕", "C", "精读者推断（原文无直接依据）"),
    ("〔D 未验证〕", "D", "不可验证 / 待核"),
]
TAG_RE = re.compile(r"〔([ABCD])\s*(原意|事实|推断|未验证)?〕")
# 已有任何来源标签的行视为「已标注」
ANY_TAG_RE = re.compile(r"〔[ABCD]\s*(?:原意|事实|推断|未验证)?〕")

# 推断信号词：句含其一且行内无 C/D 标签 → 疑似推断未标
INFER_WORDS = [
    "推测", "推断", "大概", "大约", "似乎", "似乎", "应当", "应该", "估计",
    "或许", "也许", "可能", "恐怕", "恐系", "当是", "疑为", "疑似", "不排除",
    "倾向于", "据此判断", "由此推见", "看来", "我以为", "我们判断", "很可能是",
]
INFER_RE = re.compile("|".join(re.escape(w) for w in INFER_WORDS))

# ── 空话 / 套话（Q5 批判层配套）──────────────────────────────────────
# 批判层字段（②⑦ 的「作者与史料」「可商之处」）最容易被写成这类句子：
# 看着像评价，实际什么也没说，且无任何可核查依据。判据取「含套话词 + 无页锚 + 无数字」
# 三条同时成立——带锚点带数据的「有重要价值（原书页 12）」是有据判断，不算空话。
HOLLOW_WORDS = [
    "具有重要价值", "具有较高价值", "具有重要意义", "具有深远意义", "意义重大", "影响深远",
    "价值极高", "价值很高", "客观公允", "客观公正", "持论公允", "史料翔实", "资料翔实",
    "论证严密", "论证严谨", "结构严谨", "填补空白", "填补了空白", "不可忽视", "不容忽视",
    "值得重视", "极为重要", "十分重要", "博大精深", "体大思精", "开创性", "具有开创性",
    "里程碑", "集大成", "堪称典范", "学术价值高", "具有较高学术价值", "令人信服",
    "具有借鉴意义", "有重要参考价值", "系统全面", "内容翔实", "深入浅出",
]
HOLLOW_RE = re.compile("|".join(re.escape(w) for w in HOLLOW_WORDS))
# 有锚点或有数字 → 视为「有据判断」，不计空话
ANCHOR_ANY = re.compile(r"原书页(?:码)?\s*\d|SEC\s*idx\s*=\s*\d|phys\s*\d")
DIGIT_ANY = re.compile(r"\d")

# ── 空动词（Q11，2026-11-29）──────────────────────────────────────────
# Q5 的空话机检抓的是**评价套话**（「具有重要价值」）——那是「没有依据的判断」。
# Q11 抓的是另一类：**说了起什么作用，没说怎么做的动作句**——
# 「加强了防御」「提高了战斗力」，读者读完仍不知道具体做了什么。
# 两类同族（都是「看着写了、实际没给信息」），故同脚本、同报告，分节列出。
#
# 判据三条同时成立才报：
#   ① 命中「空动词 + 抽象宾语」组合；
#   ② 句内无数字（有量就是给了信息）；
#   ③ 句内无手段标记（「增设」「修筑」「通过」——说了怎么做就不算空）。
#
# **页锚不作为免责条件**（这是第一版的错误）：01 每条都带（原书页 N），
# 若「有锚即不判空」，等于在 01 上把全部句子排除，本项彻底失效。锚只证明有出处，
# 不证明精读者交代了做法——那正是要抓的东西。判前先把锚与引号内容剥掉。
#
# **引号内不算**：`「…」`/`"…"` 里是原文，作者自己说「创造了条件」不是精读者的空转。
# 第一版没剥引号，实测 5 条命中里 3 条是引文，误报率过半。
EMPTY_VERB_RX = [
    # 强组合：动词与宾语都指向抽象状态，中间最多隔 4 字修饰（「九边的防御」）
    re.compile(r"(?:" + "|".join(["加强", "增强", "提高", "提升", "巩固", "发挥", "改善",
                                  "完善", "保证", "保障", "实现", "增强"]) + r")"
               r"[^，。；、！？「」]{0,4}?"
               r"(?:" + "|".join(["防御", "战斗力", "战力", "效率", "水平", "能力", "作用",
                                  "地位", "影响", "质量", "素质", "实力", "国力", "军力",
                                  "效能", "成效", "优势", "主动性"]) + r")"),
    # 弱组合：只认「促进/推动 + 发展/建设」这一类；「发展」也可作动词，
    # 故不收进强组合（会把「创造性发展了战法」误判成空）。
    re.compile(r"(?:促进|推动|带动)(?:了)?[^，。；、！？「」]{0,4}?(?:发展|建设|繁荣)"),
]
# 手段标记：句内出现即视为「说了怎么做」，不算空。宁可漏报，不可误报——
# 误报会让人去改本来合格的句子，比漏报代价大（与闸C 的取舍同理）。
MEANS_WORDS = [
    "通过", "增设", "增筑", "加高", "加厚", "扩建", "改建", "改用", "配备", "颁布",
    "下令", "规定", "采用", "依据", "按照", "分设", "设立", "裁撤", "合并", "驻扎",
    "驻守", "征调", "征募", "募兵", "购买", "购置", "引进", "仿制", "自造", "铸造",
    "训练", "演习", "抽调", "调集", "部署", "修筑", "开凿", "疏浚", "屯田", "移民",
]
MEANS_RE = re.compile("|".join(sorted(MEANS_WORDS, key=len, reverse=True)))
SENT_SPLIT = re.compile(r"[。！？；\n]")
# 判前剥离：引号内原文（各式引号）+ 页锚括注
QUOTED_RE = re.compile(r"「[^」]*」|『[^』]*』|“[^”]*”|\"[^\"]*\"")
PAREN_ANCHOR_RE = re.compile(r"（[^）]*(?:原书页(?:码)?|SEC\s*idx|phys)\s*[^）]*）"
                             r"|\([^)]*(?:原书页(?:码)?|SEC\s*idx|phys)\s*[^)]*\)")


def empty_verbs(sentence):
    """返回句中「空动词 + 抽象宾语」的命中片段；不空返回 []。

    只判一句，不做跨句推断——跨句会引入「上句有手段、下句说作用」的歧义，
    而那种句子恰恰该报（作用句独立成句时，读者确实拿不到做法）。
    """
    body = QUOTED_RE.sub("", sentence)
    body = PAREN_ANCHOR_RE.sub("", body)
    frags = []
    for rx in EMPTY_VERB_RX:
        frags += [m.group(0) for m in rx.finditer(body)]
    if not frags:
        return []
    if DIGIT_ANY.search(body):
        return []
    if MEANS_RE.search(body):
        return []
    return frags


# 跳过行：原文引用行（引用块 / 整句被书名号或引号包裹 / 纯标题 / 表格分隔）
SKIP_LINE_RE = re.compile(r"^\s*(?:>|#{1,6}\s|\||[-*]\s*$|---)")

# ── 引用红线（Q15，2026-11-29）────────────────────────────────────────
# 笔记的用途是「让人读懂这本书」，不是「把书抄一遍」。两条硬线：
#   ① 单条原文直引 ≤100 字（不可分割的条文/判词/名录可全引，但须写明理由）；
#   ② 交付件里原文直引总量 ≤ 03 正文总字数的 5%（版权常识线，也是「不搬运」的线）。
# 实测基线（2026-11-29，51 本已交付中文书）：占比中位 0.41%、最高 1.91%，无一超 5%；
# 单条超 100 字的有 26 本。故 5% 是**远未触及的安全线**、100 字是真会触发的日常线。
#
# 只统计「关键原句摘录」小节（C 口径）——正文里的引号还用于强调、术语、反讽、
# 译者按与自造框架名，把它们算成引文会得出一个既不可比也不可改的数字（同 §6.8 的取舍）。
QUOTA_MAX_ONE = 100
QUOTA_RATIO = 5.0


def quota_scan(files, book_chars=0):
    """引用红线统计。返回 {n, total, max, over[], ratio, rows}。

    字数为**去除空白与锚注/外层引号后**的字符数：中文一字一字符、英文一字母一字符，
    读者自己数得出来；不去标点（标点也是占篇幅的实在字符，去了反而不好复核）。
    """
    rows, total = [], 0
    for p in files:
        try:
            with open(p, encoding="utf-8") as fh:
                text = fh.read()
        except Exception:                       # noqa: BLE001 —— 读不了就跳过，别让本节拖垮主报告
            continue
        for ln, raw in extract_quote_section(text):
            s = _strip_citation_quotes(_strip_citation_anchor(raw.lstrip(">").strip()))
            s = re.sub(r"\s+", "", s)
            if len(s) < 2:
                continue
            rows.append((os.path.basename(p), ln, len(s), s[:40]))
            total += len(s)
    over = [r for r in rows if r[2] > QUOTA_MAX_ONE]
    return {"n": len(rows), "total": total,
            "max": max((r[2] for r in rows), default=0),
            "over": over,
            "ratio": (total / book_chars * 100) if book_chars else None,
            "rows": rows}





def iter_note_files(notes_dir):
    """返回 notes 目录下的 .md 文件（按名排序）。"""
    if not os.path.isdir(notes_dir):
        return []
    out = []
    for name in sorted(os.listdir(notes_dir)):
        if name.lower().endswith(".md"):
            p = os.path.join(notes_dir, name)
            if os.path.isfile(p):
                out.append(p)
    return out


def scan_file(path):
    """扫描单个 md 文件，返回 (counts, suspects, hollow, vague)。

    counts: {"A":n, "B":n, "C":n, "D":n}
    suspects: [(行号, 行内容)]  疑似推断但无 C/D 标签的行
    hollow:   [(行号, 行内容)]  空话/套话（含套话词、无锚点、无数字）
    vague:    [(行号, 句子, [命中片段])]  空动词句（有抽象作用、无具体做法）
    """
    counts = {k: 0 for k in "ABCD"}
    suspects, hollow, vague = [], [], []
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    for i, line in enumerate(lines, 1):
        for m in TAG_RE.finditer(line):
            counts[m.group(1)] += 1
        if SKIP_LINE_RE.match(line):
            continue
        stripped = line.strip()
        if HOLLOW_RE.search(line) and len(stripped) >= 8 \
                and not ANCHOR_ANY.search(line) and not DIGIT_ANY.search(line):
            hollow.append((i, stripped))
            continue          # 已计空话，不再重复计为疑似推断
        # 空动词：逐句判（一行可能多句，其中一句空、其余有手段，不能整行否掉）
        if len(stripped) >= 10:
            for sent in SENT_SPLIT.split(stripped):
                _sg = sent.strip()
                if len(_sg) < 10:
                    continue
                _frags = empty_verbs(_sg)
                if _frags:
                    vague.append((i, _sg, _frags))
        if ANY_TAG_RE.search(line):
            continue
        # 整句被「」/""包裹 → 视为原文直引，跳过（作者自己说"可能"不算推断）
        if (stripped.startswith("「") and stripped.rstrip("。！？").endswith("」")) or \
           (stripped.startswith('"') and stripped.rstrip("。！？").endswith('"')):
            continue
        if INFER_RE.search(line):
            # 命中词需有实质上下文，过短的行（如仅标题残片）忽略
            if len(stripped) >= 8:
                suspects.append((i, stripped))
    return counts, suspects, hollow, vague


def main():
    ap = argparse.ArgumentParser(description="陈述来源标签扫描（A原意/B事实/C推断/D未验证）")
    ap.add_argument("--work", help="work 目录（扫其下 notes/）")
    ap.add_argument("--notes", help="直接指定 notes 目录（优先于 --work）")
    ap.add_argument("--report", help="报告落点（默认 <work>/source_tag_report.md）")
    ap.add_argument("--out", help="交付目录（给则另核引用红线：读其 03 算引文总量占比）")
    ap.add_argument("--strict", action="store_true", help="存在疑似未标推断时退出 1（交付前自检用）")
    args = ap.parse_args()

    if args.notes:
        notes_dir = args.notes
    elif args.work:
        notes_dir = os.path.join(args.work, "notes")
    else:
        sys.stderr.write("[scan_source_tags] 需指定 --work 或 --notes\n")
        sys.exit(2)

    files = iter_note_files(notes_dir)
    if not files:
        sys.stderr.write(f"[scan_source_tags] 目录下无 .md 文件：{notes_dir}\n")
        sys.exit(2)

    total = {k: 0 for k in "ABCD"}
    per_file = []
    all_suspects = []
    all_hollow = []
    all_vague = []
    for p in files:
        counts, suspects, hollow, vague = scan_file(p)
        for k in "ABCD":
            total[k] += counts[k]
        per_file.append((os.path.basename(p), counts, suspects, hollow, len(vague)))
        for ln, txt in suspects:
            all_suspects.append((os.path.basename(p), ln, txt))
        for ln, txt in hollow:
            all_hollow.append((os.path.basename(p), ln, txt))
        for ln, sent, frags in vague:
            all_vague.append((os.path.basename(p), ln, sent, frags))

    labeled = sum(total.values())
    cd = total["C"] + total["D"]

    # 引用红线（Q15）：分母取交付 03 的去空白字数——同一份 03 才有可比性
    book_chars = 0
    if args.out:
        try:
            book_chars = len(re.sub(r"\s+", "", read_delivery03(args.out, derive_prefix(args.out))))
        except Exception:                       # noqa: BLE001 —— 03 缺件只影响占比，不影响单条核查
            book_chars = 0
    quota = quota_scan(files, book_chars)
    _ratio = f"{quota['ratio']:.2f}%" if quota["ratio"] is not None else "未算（未给 --out 或 03 缺失）"

    print(f"扫描笔记 {len(files)} 个文件：{notes_dir}")
    for tag_text, key, desc in TAGS:
        print(f"  {tag_text} {desc}：{total[key]} 处")
    print(f"  合计已标注 {labeled} 处（其中非原文层 C/D {cd} 处）")
    print(f"  疑似推断未标：{len(all_suspects)} 处")
    for fn, ln, txt in all_suspects[:20]:
        print(f"    ⚠ {fn}:{ln}  {txt[:70]}")
    if len(all_suspects) > 20:
        print(f"    … 另有 {len(all_suspects) - 20} 处（见报告）")
    print(f"  空话/套话（无锚点无数字的评价句）：{len(all_hollow)} 处")
    for fn, ln, txt in all_hollow[:10]:
        print(f"    ○ {fn}:{ln}  {txt[:70]}")
    if len(all_hollow) > 10:
        print(f"    … 另有 {len(all_hollow) - 10} 处（见报告）")
    print(f"  空动词句（说了作用、没说做法）：{len(all_vague)} 处")
    for fn, ln, sent, frags in all_vague[:10]:
        print(f"    △ {fn}:{ln}  [{('/'.join(frags))}]  {sent[:60]}")
    if len(all_vague) > 10:
        print(f"    … 另有 {len(all_vague) - 10} 处（见报告）")
    print(f"  引文红线：{quota['n']} 条引文，合计 {quota['total']} 字"
          f"（占 03 正文字数 {_ratio}，上限 {QUOTA_RATIO:g}%）；"
          f"单条 >{QUOTA_MAX_ONE} 字 {len(quota['over'])} 条（最长 {quota['max']} 字）")
    for fn, ln, n, head in quota["over"][:5]:
        print(f"    ✂ {fn}:{ln}  {n} 字  {head}…")

    report_path = args.report or (os.path.join(args.work, "source_tag_report.md") if args.work else None)
    if report_path:
        lines = ["# 陈述来源标签扫描报告", "",
                 "标签口径：`〔A 原意〕` 原文直引 · `〔B 事实〕` 原文事实/数据 · "
                 "`〔C 推断〕` 精读者推断 · `〔D 未验证〕` 不可验证。",
                 "**负向标注**：A/B 为默认层不强制标；C/D 为必标层（详见 SKILL.md §6.7）。", ""]
        lines.append("## 一、标签统计")
        lines.append("")
        lines.append("| 标签 | 含义 | 处数 |")
        lines.append("|---|---|---|")
        for tag_text, key, desc in TAGS:
            lines.append(f"| `{tag_text}` | {desc} | {total[key]} |")
        lines.append(f"| **合计** | | **{labeled}** |")
        lines.append("")
        lines.append("## 二、分文件明细")
        lines.append("")
        lines.append("| 文件 | A | B | C | D | 疑似未标 | 空话 | 空动词 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for fn, counts, suspects, hollow, n_vague in per_file:
            lines.append(f"| {fn} | {counts['A']} | {counts['B']} | {counts['C']} | "
                         f"{counts['D']} | {len(suspects)} | {len(hollow)} | {n_vague} |")
        lines.append("")
        lines.append("## 三、疑似推断未标（须人工判级）")
        lines.append("")
        if all_suspects:
            for fn, ln, txt in all_suspects:
                lines.append(f"- `{fn}:{ln}` {txt}")
        else:
            lines.append("（无）")
        lines.append("")
        lines.append("> 判级指引：确有原文依据 → 补 `〔A 原意〕`/`〔B 事实〕` 或改为直引；"
                     "属我方推断 → 标 `〔C 推断〕`；查不到出处的 → 标 `〔D 未验证〕`。"
                     "原文作者自己使用「可能/大约」等词的，按 `〔A 原意〕` 处理（本工具已跳过引号整句）。")
        lines.append("## 四、空话/套话（批判层字段须改写）")
        lines.append("")
        lines.append("判据：含套话词（`具有重要价值`/`客观公允`/`填补空白` 等）**且**无页锚**且**无数字。"
                     "带锚点或带数据的评价是有据判断，不计入此处。")
        lines.append("")
        if all_hollow:
            for fn, ln, txt in all_hollow:
                lines.append(f"- `{fn}:{ln}` {txt}")
            lines.append("")
            lines.append("> 改写方向：不说「具有重要价值」，说清**凭什么**——依据哪份材料（页锚）、"
                         "与谁的观点相对、在什么条件下才成立。②⑦ 的 `**可商之处**` 尤其忌这种写法。")
        else:
            lines.append("（无）")
        lines.append("")
        lines.append("## 五、空动词句（说了作用、没说做法）")
        lines.append("")
        lines.append("判据：句内命中「空动词 + 抽象宾语」组合（`加强…防御`/`提高…效率`/`促进…发展`），"
                     "**且**无数字、**且**无页锚、**且**无手段标记（`增设`/`通过`/`修筑` 等）。"
                     "三条同时成立才报；带数字或带手段的句子是有内容的叙述，不在此列。")
        lines.append("")
        lines.append("> 与第四节的区别：第四节抓**评价套话**（没有依据的判断），本节抓**动作空转**"
                     "（没有做法的动作）。前者是「凭什么这么说」，后者是「到底做了什么」。")
        lines.append("")
        if all_vague:
            lines.append("| 文件:行 | 命中 | 原句 |")
            lines.append("|---|---|---|")
            for fn, ln, sent, frags in all_vague:
                _s = sent[:90].replace("|", "\\|")
                lines.append(f"| `{fn}:{ln}` | {'/'.join(frags)} | {_s} |")
            lines.append("")
            lines.append("> 改写方向：把「加强了防御」改成「怎么加强的」——增筑哪段、加高多少、"
                         "增设几处（有数字）；或直接引原文的交代（有页锚）。**若书里本就没写做法**，"
                         "写明「作者未交代具体做法」也比留一句空转的动词可信。")
        else:
            lines.append("（无）")
        lines.append("")
        lines.append("## 六、引用红线（单条篇幅 + 总量占比）")
        lines.append("")
        lines.append(f"判据：单条原文直引 ≤{QUOTA_MAX_ONE} 字；交付件引文总量 ≤03 正文总字数的 "
                     f"{QUOTA_RATIO:g}%。字数按**去除空白、锚注与外层引号后**的字符数计"
                     "（中文一字一字符，标点未去——标点也占篇幅）。只统计「关键原句摘录」小节。")
        lines.append("")
        lines.append(f"- 引文条数：**{quota['n']}**；合计 **{quota['total']}** 字；"
                     f"占 03 正文字数：**{_ratio}**（上限 {QUOTA_RATIO:g}%）")
        lines.append(f"- 单条最长：**{quota['max']}** 字；超 {QUOTA_MAX_ONE} 字：**{len(quota['over'])}** 条")
        lines.append("")
        if quota["over"]:
            lines.append("| 文件:行 | 字数 | 引文开头 |")
            lines.append("|---|---|---|")
            for fn, ln, n, head in quota["over"]:
                lines.append(f"| `{fn}:{ln}` | {n} | {head.replace('|', '\\|')}… |")
            lines.append("")
            lines.append("> 处置：能断则断（用 `……` 连接首尾）；能转述则转述并保留关键短语；"
                         "只有**不可分割的条文、判词、名录**可整段照录，且须在该条后写明「全文引：<理由>」。"
                         "**超长本身不是错**，是「读者不如直接去读 03」的信号——按此改，不必为凑字数硬砍。")
        else:
            lines.append("（无超长单条）")
        lines.append("")
        if quota["ratio"] is not None and quota["ratio"] > QUOTA_RATIO:
            lines.append(f"> ⚠️ 总量占比 {quota['ratio']:.2f}% 超过 {QUOTA_RATIO:g}%：笔记正在变成摘抄本。"
                         "优先把成段的直引改成转述（保留页锚），只留论证必需的原句。")
            lines.append("")
        elif quota["ratio"] is None:
            lines.append("> 总量占比未算：未提供 `--out`（交付目录）或该目录下无 03。"
                         "单条核查不受影响。")
            lines.append("")
        safe_write(report_path, "\n".join(lines) + "\n")
        print(f"\n报告已写入：{report_path}")

    if args.strict and all_suspects:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
