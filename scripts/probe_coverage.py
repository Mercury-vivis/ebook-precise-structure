#!/usr/bin/env python3
# probe_coverage.py —— 覆盖问答题（Q2）
#
# 干什么：从 03 底本逐章机械生成「问答题」，再拿 01 当唯一材料闭卷作答，
#   答不出＝该章漏了这个事实。按章出覆盖率，低于阈值须返工补写。
#
# 为什么要这一项：闸A 测「读得懂吗」（错字别字），闸B 测「书账对得上吗」（03↔04），
#   Q1 测「论点有据吗」（主张↔证据），Q3 测「锚点齐吗」（定位）。**没有一项测「有没有漏」**。
#   01 少写一整节、漏掉一章的核心数量，前面几道闸全绿——因为它们都不问「该有的有没有」。
#
# 判据与边界（如实，勿在文档里拔高）：
#   · 出题是**机械挖空**，不是人出题：题干取自 03 原句，答案即被挖掉的那一段。
#     这样题面里不含答案，出题人（脚本）也不知道答案合不合理——它只保证「原句里写着」。
#   · 答题是**字符串比对**，不是语义理解：判「01 本章是否出现同一数值/同一专名」。
#     故本脚本测的是**关键事实的可检索覆盖**，不是「换个人读 01 能不能答出来」。
#     前者漏了必然后者也漏；前者覆盖不等于后者一定答得出。报告里按此措辞，不写「已掌握」。
#   · 只出三类可机判的题：数量（≥1000 的带单位数字）、主体（≥3 字的专名）、
#     结果（含因果/收束连词句中的专名）。观点、评价、逻辑关系类题目**机判不了，不出**。
#   · 每章最多一页一题，按页均匀取样，避免全撞在同一页。
#
# 与其它脚本的关系：
#   · 数字抽取直接 import `check_numbers` 的 NUM_RX / BARE_RX / _norm（单一源，不另写一套）。
#   · 章页范围优先取 01 本章内的页锚；取不到再回退 00 的「章↔原书页」对照表。
#
# 用法：
#   python probe_coverage.py --out <交付目录> [--per-chap 5] [--threshold 0.8]
#   python probe_coverage.py --root <交付父目录> --summary <汇总.md>
#
# 退出码：0 = 跑完且全部达标；1 = 有章低于阈值（--strict 时）；2 = 输入不可用。

import os
import re
import sys
import glob
import argparse
import statistics

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_delivery03, load_proper_names_lib, cjk_ratio  # noqa: E402
from _argue import entities, split_sentences, strip_anchor  # noqa: E402
from check_numbers import NUM_RX, BARE_RX, _norm  # noqa: E402

# 因果 / 收束连词：句子含这些，说明它承载「为何」或「结果」，比纯描述句更该被 01 答出。
CAUSE_WORDS = ("故", "因此", "是以", "由是", "遂", "于是", "以致", "所以", "从而",
               "致使", "导致", "终于", "最终", "至此", "结果", "这说明", "可见")

_PAGE_RX = re.compile(r"<<<PAGE\s+phys=(\d+)(?:\s+book=(\d+))?[^>]*>>>")
_ANCHOR_PG = re.compile(r"原书页(?:码)?\s*(\d+)|SEC\s*idx\s*=\s*(\d+)")
_CHAP_H = re.compile(r"^##\s+(\d+)\.\s*(.+?)\s*$", re.M)
# 00 回退用的对照表行：| 1 | 第一章 … | phys 10–111 | 原书页 1–102 |
_OUTLINE_ROW = re.compile(
    r"^\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*phys\s*(\d+)\s*[–—\-~至]\s*(\d+)\s*"
    r"\|\s*原书页\s*(\d+)\s*[–—\-~至]\s*(\d+)\s*\|", re.M)
# EPUB 件 00 的对照表只有起点：「| 1 | 自序 | 4 |」（SEC idx）。区间靠相邻起点推。
_OUTLINE_SEC_ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*(\d{1,4})\s*\|\s*$", re.M)
_JUNK_SENT = ("如图", "见表", "详见", "见前", "同上", "下同", "略", "从略")


def split_pages(text):
    """03 → [(phys:int, book:int|None, body:str)]。"""
    parts = _PAGE_RX.split(text)
    out = []
    i = 1
    while i + 2 < len(parts):
        phys = int(parts[i])
        book = int(parts[i + 1]) if parts[i + 1] else None
        out.append((phys, book, parts[i + 2]))
        i += 3
    return out


def split_01_chapters(text):
    """01 → [(no, title, body, (book_lo, book_hi)|None, dup_seq)]，章页范围取本章页锚。

    dup_seq 处理章号重复：有的 01 把篇、章都写成 `## N.`，于是 `## 2.` 出现两次。
    这本身违反「`## N.` 必须是全局篇序」的铁律，本工具据实报出（标 2a/2b），
    不悄悄合并——合并会把两章的页范围混成一个，覆盖率就失去意义。
    """
    heads = list(_CHAP_H.finditer(text))
    seen, out = {}, []
    for k, m in enumerate(heads):
        end = heads[k + 1].start() if k + 1 < len(heads) else len(text)
        body = text[m.end():end]
        pgs = [int(a or b) for a, b in _ANCHOR_PG.findall(body)]
        rng = (min(pgs), max(pgs)) if pgs else None
        no = int(m.group(1))
        seen[no] = seen.get(no, 0) + 1
        out.append((no, m.group(2), body, rng, seen[no]))
    return out


def outline_ranges(text00):
    """00 的章↔页对照表 → {no: (lo, hi)}。01 页锚缺失时兜底。

    两种表都要认：PDF 件给「phys N–M ｜ 原书页 N–M」区间；EPUB 件只给 SEC 起点单值，
    区间按相邻起点推（末尾一章取到最大 SEC）。不认第二种，EPUB 书就整本「无可出题章」。
    """
    out = {int(m.group(1)): (int(m.group(5)), int(m.group(6)))
           for m in _OUTLINE_ROW.finditer(text00)}
    if out:
        return out
    starts = [(int(m.group(1)), int(m.group(3))) for m in _OUTLINE_SEC_ROW.finditer(text00)]
    if not starts:
        return out
    starts.sort()
    top = 10 ** 9
    for i, (no, st) in enumerate(starts):
        end = starts[i + 1][1] - 1 if i + 1 < len(starts) else top
        out[no] = (st, max(st, end))
    return out


def numbers_in(text):
    """抽出一段文本里的全部数值（归一后字符串集合）。与 check_numbers 共用同一套正则。"""
    vals = set()
    spans = []
    for m in NUM_RX.finditer(text):
        core, unit = m.group(1), m.group("u")
        vals.add(_norm(core, unit, not core[0].isdigit()))
        spans.append((m.start(), m.end()))
    for m in BARE_RX.finditer(text):
        if any(not (m.end() <= s or m.start() >= e) for s, e in spans):
            continue
        core = m.group(1)
        vals.add(_norm(core, "万" if "万" in core else "千", True))
    return vals


_IMG_JUNK = re.compile(r"<div|^\s*[图表]\s*\d|图\s*\d+\s*[-—–]\s*\d+")
_YEAR_RX = re.compile(r"(?:公元前|公元|前)?\s*(\d{2,4})\s*年")
_BOOK_RX = re.compile(r"《[^》]{2,20}》")

# 「谁 / 哪里」题只问有专名形态的对象：以地名、军政、人名后缀收尾。
# 不加这一条，`entities()` 会把「公元前」「米左右」「万平方米」这类紧邻数字的单位词
# 当成核心对象——它们确实跨页反复出现，但读者答不答得出它们毫无意义。
_GEO_TAIL = ("城", "关", "州", "县", "郡", "府", "京", "都", "山", "河", "江", "水",
             "湖", "海", "门", "堡", "台", "塞", "口", "岭", "原", "道", "路",
             "桥", "渡", "仓", "宫", "陵", "苑", "镇", "隘", "寨", "驿", "监", "渠", "堰")
_DIR_HEAD = ("大", "小", "东", "西", "南", "北", "上", "下", "前", "后", "中")
# 含这些字的多半是数量/方位/时间串（「万平方米」「米左右」「公元前」），不是专名。
_UNIT_CHARS = set("米公里尺丈寸步亩顷吨斤升万千米年月日号代期处座个只件所余约近")
# 二字串只有落在常见姓氏或地名后缀上才算专名，否则「城墙」「都城」这类通用词会挤满题位。
_SURNAMES = set("王李张刘陈杨黄赵吴周徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾"
                "萧田董袁潘于蒋蔡杜叶程苏魏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦"
                "傅方白邹孟熊秦邱尹薛段雷侯龙史陶黎贺顾毛郝龚邵钱严武戴莫孔向汤")
# 抽象名词后缀：跨页高频但它们不是「对象」，是描述（「高度」「方形」「具体位置」「夯土筑成」）。
_ABSTRACT_TAIL = ("性", "度", "置", "掘", "成", "形", "状", "系", "法", "量",
                   "质", "围", "上")


def _looks_proper(e):
    if not (2 <= len(e) <= 6) or e.startswith("《"):
        return False
    if any(c in _UNIT_CHARS for c in e) or e[0] in _DIR_HEAD:
        return False
    if e[-1] in _ABSTRACT_TAIL:
        return False
    if len(e) >= 3:
        return True
    return e[0] in _SURNAMES or e[1] in _GEO_TAIL


_HEAD_RX = re.compile(r"^\s*(?:#{1,6}\s|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十\d]+[）)]|\d+[.、])")
# 脚注/参考文献行：底本页底注与引用书目会被切句当成「正文句子」，
# 挖空后成了「据＿＿哀公七年记」「《三国志》卷1＿＿」，考的是书目不是内容。
# 判据取出版语与页码式，不按编号（编号在正文里也可能出现）。
_CITE_RX = re.compile(
    r"中华书局|商务印书馆|人民出版社|古籍出版社|上海古籍|校理|点校|注引|学报|期刊|"
    r"第\s*\d+\s*[—–-]?\s*\d*\s*页|版社，\d{4}|年版|^\s*[①②③④⑤⑥⑦⑧⑨⑩]")


def _usable(sent):
    """能当题面的句子：长度适中、不是标题行/图注表注/脚注书目、不含排版残留。"""
    if not (14 <= len(sent) <= 160):
        return False
    if _HEAD_RX.match(sent):        # 标题行不是句子，挖空后题目无意义
        return False
    return not (_IMG_JUNK.search(sent) or _CITE_RX.search(sent))


def _core_entities(page_bodies, exclude, min_pages=3):
    """本章「核心对象」＝满足专名形态、且**跨页出现 ≥min_pages 页**的串，按覆盖页数排序。

    为什么用跨页数而不是词频：真专名（人名/地名/工程名）会在多页反复出现；
    而「伴随着战争」「两个方形城池联结」这类动宾短语只存在于它所在那一句里，
    跨页数必然是 1。这一条把第一版抽出的那些「假主体」几乎全滤掉了。
    """
    pages_of, cnt = {}, {}
    for page, body in page_bodies:
        t = strip_anchor(body)[0]
        for sent in split_sentences(t):
            if not _usable(sent):
                continue
            for e in entities(sent):
                if e in exclude or not _looks_proper(e):
                    continue
                if ("《" + e) in sent:        # 书名号内的算文献，不算该章内容
                    continue
                pages_of.setdefault(e, set()).add(page)
                cnt[e] = cnt.get(e, 0) + 1
    ok = [e for e in cnt if len(pages_of[e]) >= min_pages]
    ok.sort(key=lambda e: (-len(pages_of[e]), -cnt[e], e))
    return ok


def _first_sentence(page_bodies, token):
    """token 在本章首次出现的句子 → (句子, 页)。"""
    for page, body in page_bodies:
        for sent in split_sentences(strip_anchor(body)[0]):
            if _usable(sent) and token in sent:
                return sent, page
    return None, None


def _max_number(page_bodies):
    """本章最大的带单位数值（≥1000）→ (归一值, 原串, 句子, 页)。

    先只用「数字+明确单位」的 NUM_RX；一条都没有才退到 BARE_RX（裸「十万大军」）。
    原因：BARE_RX 会把「氐王千万部」里氐王的名字当成一千万，这种姓名式误判
    优先度必须低于「万余骑」「三千人」这类带单位的确数。
    """
    for rxs in ((NUM_RX,), (NUM_RX, BARE_RX)):
        best = None
        for page, body in page_bodies:
            for sent in split_sentences(strip_anchor(body)[0]):
                if not _usable(sent):
                    continue
                for rx in rxs:
                    for m in rx.finditer(sent):
                        if rx is NUM_RX:
                            core, unit = m.group(1), m.group("u")
                            val = _norm(core, unit, not core[0].isdigit())
                        else:
                            core = m.group(1)
                            val = _norm(core, "万" if "万" in core else "千", True)
                        try:
                            fv = float(val)
                        except ValueError:
                            continue
                        if fv >= 1000 and (best is None or fv > best[0]):
                            best = (fv, val, m.group(0).strip(), sent, page)
        if best:
            return best
    return None


def _year_span(page_bodies):
    """本章年份跨度 → 最早、最晚各一条 (序值, 数字串, 原串, 句子, 页)。"""
    lo = hi = None
    for page, body in page_bodies:
        for sent in split_sentences(strip_anchor(body)[0]):
            if not _usable(sent):
                continue
            for m in _YEAR_RX.finditer(sent):
                y = int(m.group(1))
                v = -y if "前" in m.group(0) else y
                rec = (v, m.group(1), m.group(0).strip(), sent, page)
                if lo is None or v < lo[0]:
                    lo = rec
                if hi is None or v > hi[0]:
                    hi = rec
    return lo, hi


def pick_probes(page_bodies, per_chap=5):
    """出一章的题：谁/哪里 ×2 + 何时 ×1 + 多少 ×1 + 结果 ×1。

    题面取该对象在 03 里的首次出现句并挖空，答案即被挖掉的片段——
    判分对象由统计量决定（稳定、有代表性），题面由原句决定（可读、不带答案）。
    某一类抽不到就少出题，不硬凑（覆盖率按实际题数算）。
    """
    if not page_bodies:
        return []
    probes = []

    def add(kind, ans, sent, page):
        i = sent.find(ans)
        if i < 0:
            return
        q = sent[:i] + "＿" * min(4, max(2, len(ans))) + sent[i + len(ans):]
        probes.append((kind, q, ans, ans, page))

    def add_span(kind, ans, shown, sent, page):
        q = sent.replace(shown, "＿" * min(4, max(2, len(shown))), 1)
        probes.append((kind, q, ans, shown, page))

    for e in _core_entities(page_bodies, exclude=set())[:2]:
        s, p = _first_sentence(page_bodies, e)
        if s:
            add("谁/哪里", e, s, p)

    _, hi = _year_span(page_bodies)
    if hi:
        _, digits, shown, s, p = hi
        add_span("何时", digits, shown, s, p)

    mx = _max_number(page_bodies)
    if mx:
        _, val, shown, s, p = mx
        add_span("多少", val, shown, s, p)

    if len(probes) < per_chap:
        tail = page_bodies[max(0, int(len(page_bodies) * 0.85)):]
        used = {q[2] for q in probes}
        for e in _core_entities(tail, exclude=set(), min_pages=2):
            if e in used:
                continue
            s, p = _first_sentence(tail, e)
            if s:
                add("结果", e, s, p)
                break
    return probes[:per_chap]


def _find_deliv(out_dir, suffix):
    """按后缀找交付件；交付件前缀随书名，故用 glob 而非拼名。"""
    cand = sorted(glob.glob(os.path.join(out_dir, "*" + suffix)))
    if cand:
        return cand[0]
    direct = os.path.join(out_dir, suffix)
    return direct if os.path.isfile(direct) else None


def _alias_map():
    """专名库的 {正名: [异名...]}，供判分时认异名（01 写「曹公」也算答出「曹操」）。

    判分若只认正名，01 用了异名会被判成漏，这是**假阴**，比假阳更伤——
    它会让报告把写对了的章也标成须返工。库里没有的专名按正名处理，不影响。
    """
    lib = load_proper_names_lib() or {}
    out = {}
    for e in (lib.get("names") or []):
        nm = (e.get("name") or "").strip()
        if nm:
            out.setdefault(nm, set()).update(a for a in (e.get("aliases") or []) if a)
    for k, v in (lib.get("compound_words") or {}).items():
        out.setdefault(k, set()).update(a for a in ((v or {}).get("aliases") or []) if a)
    return out


ALIASES = {}


def judge(kind, ans, chap01_text, num_set):
    """闭卷判分：只看 01 本章文本。数量比数值集合，专名比子串（含异名）。"""
    if kind in ("数量", "多少", "何时"):
        return ans in num_set or ans in chap01_text
    if ans in chap01_text:
        return True
    return any(a in chap01_text for a in ALIASES.get(ans, ()))


def build_one(out_dir):
    """跑一本书，返回 (markdown, per_chap_rate, book)。"""
    book = os.path.basename(os.path.normpath(out_dir))
    txt03 = read_delivery03(out_dir, book)
    p01 = _find_deliv(out_dir, "01_章节详解.md")
    p00 = _find_deliv(out_dir, "00_梳理总览与目录对照.md")
    if not p01:
        raise FileNotFoundError("交付目录下没有 *01_章节详解.md")
    txt01 = open(p01, encoding="utf-8").read()
    txt00 = open(p00, encoding="utf-8").read() if p00 else ""

    pages = split_pages(txt03)
    chaps = split_01_chapters(txt01)
    fallback = outline_ranges(txt00)
    max_sec = max([bp for _ph, bp, _b in pages if bp is not None] or [0])
    # EPUB 件无印页，页标签要说 SEC idx；说「原书页」会让读者去翻一本不存在的页码
    plabel = "SEC idx" if ("SEC" in txt00[:3000] or "原书页" not in txt03[:30000]) else "原书页"

    lines = [f"# 覆盖问答题（《{book}》）", "",
             "> 题面按 03 原句机械挖空，答案即被挖掉的片段——出题时脚本不知道答案合不合理，",
             "> 只保证「底本原句里写着」。判分是**字符串比对**（数量比数值、专名比子串），",
             "> 故本表测的是**关键事实在 01 里的可检索覆盖**，不是「换个人读 01 能不能答出来」。",
             "> 覆盖不等于已掌握；但覆盖为零的，读者一定答不出。", "",
             "> 未命中的题不是「01 写错了」，而是**该章可能漏了这条事实**：或补写，或在派工 brief 里点名。",
             ""]
    rates, skipped, dups = [], [], []
    for no, title, body01, rng, dseq in chaps:
        label = f"{no}" if dseq == 1 else f"{no}{chr(96 + dseq)}"
        if dseq > 1:
            dups.append(label)
        if rng is None:
            rng = fallback.get(no)
        if rng is None:
            lines += [f"## {label}. {title}", "",
                      "⚠️ 本章在 01 里没有页锚，00 对照表也无此章，**跳过出题**。", ""]
            skipped.append(f"{label}(无页锚)")
            continue
        lo, hi = rng
        hi = min(hi, max_sec)
        pbs = [(bp, b) for ph, bp, b in pages if bp is not None and lo <= bp <= hi]
        if not pbs:
            lines += [f"## {label}. {title}", "",
                      f"⚠️ {plabel} {lo}–{hi} 在 03 里未找到对应页块，**跳过**。", ""]
            skipped.append(f"{label}(页块缺失)")
            continue
        chap_txt = "".join(b for _, b in pbs)
        if cjk_ratio(chap_txt) < 0.30:
            lines += [f"## {label}. {title}", "",
                      "⚠️ 本章正文非中文（汉字占比 <30%），本工具**不适用**——题面抽取依赖汉字切分，",
                      "英文/其他语种需另设分词路径，此处不出题、不计入覆盖率。", ""]
            skipped.append(f"{label}(非中文)")
            continue
        probes = pick_probes(pbs, per_chap=PER_CHAP)
        if not probes:
            lines += [f"## {label}. {title}", "",
                      f"⚠️ 本章可出题的材料不足（{plabel} {lo}–{hi} 内无合格句），**跳过**、"
                      f"不计入覆盖率——这不是达标，是没测。", ""]
            skipped.append(f"{label}(材料不足)")
            continue
        # 判分前先剥掉 01 的页锚：「（原书页 252、253）」里的页码会让「252 年」这类
        # 时间题被自己的定位串蒙对，属假阳。
        body01_clean = strip_anchor(body01)[0]
        num01 = numbers_in(body01_clean)
        rows, hit = [], 0
        for kind, q, ans, shown, page in probes:
            ok = judge(kind, ans, body01_clean, num01)
            hit += 1 if ok else 0
            rows.append((kind, q, ans, shown, page, ok))
        rate = hit / len(probes) if probes else 1.0
        rates.append((label, title, rate, hit, len(probes)))
        lines += [f"## {label}. {title}", ""]
        lines.append(f"**覆盖 {hit}/{len(probes)} = {rate:.0%}**{{MARK:{rate:.4f}}}")
        lines.append(f"（本章页范围 {plabel} {lo}–{hi}）")
        lines.append("")
        if rows:
            lines += ["| # | 类型 | 题面（挖空） | 应答 | 页 | 01 答出 |", "|---|---|---|---|---|---|"]
            for i, (kind, q, ans, shown, page, ok) in enumerate(rows, 1):
                lines.append(f"| {i} | {kind} | {q.replace('|', '\\|')[:80]} | "
                             f"{shown.replace('|', '\\|')} | p{page} | {'✅' if ok else '❌ 未答出'} |")
            lines.append("")
    tot_hit = sum(r[3] for r in rates)
    tot_n = sum(r[4] for r in rates)
    med = statistics.median([r[2] for r in rates]) if rates else 0.0
    rel_line = med - REL_MARGIN

    # 双判据回填：绝对线（--threshold）与相对线（本书中位数 - REL_MARGIN）都不过才算返工。
    # 只设绝对线不公平：整本书都写得粗时，每章都能「达标」；整本都细时，稍薄的一章被误判。
    out_lines = []
    for ln in lines:
        m = re.search(r"\{MARK:([\d.]+)\}", ln)
        if not m:
            out_lines.append(ln)
            continue
        rate = float(m.group(1))
        abs_ok, rel_ok = rate >= THRESHOLD, rate >= rel_line
        if abs_ok and rel_ok:
            tag = "✅"
        elif abs_ok or rel_ok:
            tag = "⚠️"
        else:
            tag = "❌"
        tail = "" if tag == "✅" else (
            f"　低于绝对线 {THRESHOLD:.0%}、也低于本书中位数 {med:.0%}，本章须返工补写"
            if tag == "❌" else f"　偏薄（绝对线 {THRESHOLD:.0%}／中位数 {med:.0%}）")
        out_lines.append(ln.replace(m.group(0), "　" + tag + tail))
    lines = out_lines

    head = (f"> **全书 {tot_hit}/{tot_n} = {tot_hit / tot_n:.0%}**（{len(rates)} 章出题，"
            f"各章中位数 {med:.0%}）" if tot_n else "> 无可出题的章。")
    if skipped:
        head += f"\n> 未出题 {len(skipped)} 处：{'、'.join(skipped[:12])}" \
                f"{'…' if len(skipped) > 12 else ''}"
    if dups:
        head += f"\n> ⚠️ **章号重复**：{'、'.join(dups)}——01 的 `## N.` 必须是全局篇序，" \
                f"篇、章各编一套号会让 02 速查卡静默漏抽，请先改正编号再看覆盖率。"
    lines.insert(7, head)
    return "\n".join(lines) + "\n", rates, book


def write_checklist(out_dir, pages, chaps, fallback, path):
    """写 `work/coverage_checklist.md`：每章「必须写到」的核心对象与最大数量。

    这是给**写笔记时**用的防漏清单，不是判分表——列的都是底本里跨页反复出现的
    专名与该章最大数量，凡是这一章绕不过去的东西。派工 brief 直接注入此文件。
    """
    rows = [f"# 各章须覆盖的核心对象（防漏清单）", "",
            "> 由 `probe_coverage.py --checklist` 从 03 统计生成：**跨页出现 ≥3 页**的专名"
            "与该章最大数量。写笔记时逐项自问「这一条我写到了吗」。",
            "> 不是判分表，也不要求逐字照抄——是要点清单，写少了读者就答不出这一章。", ""]
    for no, title, _b, rng, dseq in chaps:
        label = f"{no}" if dseq == 1 else f"{no}{chr(96 + dseq)}"
        rng = rng or fallback.get(no)
        if not rng:
            continue
        lo, hi = rng
        hi = min(hi, max_sec)
        pbs = [(bp, b) for ph, bp, b in pages if bp is not None and lo <= bp <= hi]
        if not pbs:
            continue
        ents = _core_entities(pbs, exclude=set())[:12]
        mx = _max_number(pbs)
        rows.append(f"## {label}. {title}")
        rows.append("")
        if ents:
            rows.append("- 核心对象：" + "、".join(ents))
        if mx:
            rows.append(f"- 该章最大数量：{mx[2]}（p{mx[4]}）")
        rows.append("")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rows) + "\n")
    return path


def main():
    global PER_CHAP, THRESHOLD
    ap = argparse.ArgumentParser(description="覆盖问答题（机检关键事实覆盖，非语义问答）")
    ap.add_argument("--out", default="", help="交付目录")
    ap.add_argument("--root", default="", help="批量：交付父目录")
    ap.add_argument("--report", default="", help="报告落点（默认 <out>/work/coverage_probe.md）")
    ap.add_argument("--summary", default="", help="批量汇总落点")
    ap.add_argument("--per-chap", type=int, default=5, help="每章题数（默认 5）")
    ap.add_argument("--threshold", type=float, default=0.5,
                    help="绝对达标线（默认 0.5，实测已交付件中位数约 50%%；见文件头）")
    ap.add_argument("--strict", action="store_true", help="有章不达标时退出码 1")
    ap.add_argument("--checklist", action="store_true",
                    help="另写 work/coverage_checklist.md（派工自查清单，brief 会注入）")
    args = ap.parse_args()
    PER_CHAP, THRESHOLD = args.per_chap, args.threshold
    global ALIASES
    try:
        ALIASES = _alias_map()
    except Exception as e:
        print(f"⚠️ 专名库不可用，判分只认正名（异名会被判成漏）：{e}")
        ALIASES = {}

    targets = []
    if args.root:
        for d in sorted(os.listdir(args.root)):
            p = os.path.join(args.root, d)
            if os.path.isdir(p) and (glob.glob(os.path.join(p, "*03_带页码全文.md"))
                                     or glob.glob(os.path.join(p, "*03_带页码全文_*.md"))):
                targets.append(p)
    elif args.out:
        targets.append(args.out)
    if not targets:
        print("❌ 需指定 --out 或 --root（指向含 03 的交付目录）")
        return 2

    summary = ["# 覆盖问答题汇总", "", "| 书 | 出题数 | 答出 | 覆盖率 | 未达标章 |", "|---|---|---|---|---|"]
    worst = []
    for out in targets:
        try:
            md, rates, book = build_one(out)
        except Exception as e:
            print(f"⚠️ 跳过 {book if 'book' in dir() else out}：{e}")
            continue
        tot_n = sum(r[4] for r in rates)
        tot_h = sum(r[3] for r in rates)
        _med = statistics.median([r[2] for r in rates]) if rates else 0.0
        bad = [f"{r[0]}({r[2]:.0%})" for r in rates
               if r[2] < THRESHOLD and r[2] < _med - REL_MARGIN]
        print(f"\n【{book}】出题 {tot_n} 道 → 答出 {tot_h}"
              f"（覆盖率 {tot_h / tot_n:.0%}）" if tot_n else f"\n【{book}】无可出题章")
        if bad:
            print(f"  未达标章：{'、'.join(bad)}")
            worst.append((book, bad))
        rp = args.report or os.path.join(out, "work", "coverage_probe.md")
        os.makedirs(os.path.dirname(rp), exist_ok=True)
        with open(rp, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
        print(f"  报告 → {rp}")
        if args.checklist:
            try:
                _t03 = read_delivery03(out, book)
                _pg = split_pages(_t03)
                _p01 = _find_deliv(out, "01_章节详解.md")
                _p00 = _find_deliv(out, "00_梳理总览与目录对照.md")
                _ch = split_01_chapters(open(_p01, encoding="utf-8").read()) if _p01 else []
                _fb = outline_ranges(open(_p00, encoding="utf-8").read()) if _p00 else {}
                cp = write_checklist(out, _pg, _ch, _fb,
                                     os.path.join(out, "work", "coverage_checklist.md"))
                print(f"  自查清单 → {cp}")
            except Exception as e:
                print(f"  ⚠️ 自查清单生成失败：{e}")
        summary.append(f"| {book} | {tot_n} | {tot_h} | {tot_h / tot_n:.0%} | {'、'.join(bad) or '无'} |"
                       if tot_n else f"| {book} | 0 | 0 | — | 无可出题章 |")

    if args.root and args.summary:
        with open(args.summary, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(summary) + "\n")
        print(f"\n汇总 → {args.summary}")
    if args.strict and worst:
        return 1
    return 0


PER_CHAP = 5
THRESHOLD = 0.5
REL_MARGIN = 0.15

if __name__ == "__main__":
    sys.exit(main())
