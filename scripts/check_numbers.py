#!/usr/bin/env python3
# check_numbers.py —— 数字一致性核查（Q7）
#
# 干什么：把全书的「数字 + 单位」抽出来，按同一实体（人名/地名/番号/事项）归组，
#   同一实体给出两个不同数值的，报冲突，供人裁定是「书错 / OCR 错 / 口径不同」。
#
# 为什么军史最需要这一项：兵力、里程、编制数是引用时最容易被抓错的地方。
#   书里甲章说三万、乙章说五万，读的时候各章分开看不出来；而一旦被引到讲稿里，
#   就是硬伤。闸A 扫错字、闸B 核改动，都不管「前后自相矛盾」。
#
# 判据与边界（如实）：
#   · 只处理**带明确单位**的数字（人/骑/里/军/师/旅/团/门/艘…）。裸阿拉伯数字歧义太大，
#     不猜。中文数字按「万/千」量级还原为数值（「三万」→30000，「两万余人」→20000）；
#     末尾带万/千而后面无单位词的（「十万大军」），归兵力类。
#   · **中文数字必须处理**：军史书正文以中文写法为主，《三国军事地理》「X万」中文 44 处、
#     阿拉伯仅 7 处。只认 \d+ 会把整本书的数字几乎全漏掉（实测同一脚本：该书 15 处 vs
#     军事工程类书 742 处），漏掉的正是最该核的兵力数。
#   · 实体取数字前 12 字里最长的实体串——这是**粗糙的归属启发式**，不是句法分析。
#     故报告一律给出原文片段，人一眼能判断归属对不对。
#   · 年份/日期在抽取阶段即排除（前后置断言挡掉「第」「年/月/日/元」），不参与冲突判定。
#   · **纯报告，不阻断**。冲突不等于错：编制数分「在编/实有」、兵力分「投入/总数」，
#     都是合法差异。脚本只负责把「同一实体两个数」摆到一起。
#
# 用法：
#   python check_numbers.py --out <交付目录> [--report <路径>] [--min-count 2]
#   python check_numbers.py --root <交付父目录> --summary <汇总.md>
#
# 退出码：0 = 正常跑完（无论有无冲突）；2 = 输入不可用。

import os, sys, re, glob, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_delivery03, cn2int  # noqa: E402
from _argue import entities  # noqa: E402

# 单位 → 类别。只收语义明确的量词；「个/处/座」太泛，收了全是噪音。
UNIT_CLASS = {
    "万": "兵力", "千": "兵力", "人": "兵力", "名": "兵力", "骑": "兵力",
    "匹": "兵力", "众": "兵力", "卒": "兵力",
    "里": "里程", "公里": "里程",
    "军": "编制", "师": "编制", "旅": "编制", "团": "编制", "营": "编制", "连": "编制",
    "门": "装备", "艘": "装备", "架": "装备", "辆": "装备",
}
_UNITS = "|".join(sorted(UNIT_CLASS, key=len, reverse=True))

# —— 中文数字 ——
# 军史书正文以中文写法为主：《三国军事地理》「X万」中文 44 处、阿拉伯 7 处。
# 只认 \d+ 会把整本书的兵力数几乎全漏掉，故必须同时处理。
_CN_DIGIT = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
             "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_MULT = {"十": 10, "百": 100, "千": 1000}
_CN_SEC = {"万": 10000, "亿": 100000000}
_CN_CHARS = "零一二三四五六七八九十百千两"


# 数字 + 单位。两套并列，字符集不相交，不会双计：
#   阿拉伯：「3万」「30000 人」「5 公里」
#   中文  ：「三万」「三万人」「三万五千人」「二十余里」「五千骑」
# 前置排除「第」（序数），后置排除「元年/月/日」（日期）。
# 注意中文核心须把末尾的万/千吃进数字（「三万人」的「万」是量级、单位是「人」），
# 否则「三万」会被当成数值 3。
_CN_CORE = r"[" + _CN_CHARS + r"]+(?:[万亿][" + _CN_CHARS + r"]*)?[余多]?"
NUM_RX = re.compile(
    r"(?<![第\d.])((?P<ar>\d+(?:\.\d+)?)|(?P<cn>" + _CN_CORE + r"))\s*"
    r"(?P<u>" + _UNITS + r")(?![年月日元])"
)
# 裸中文数：末尾的万/千即量级，后面没有单位词（「十万大军」「三十余万」）。
# 只在未被上面匹配的区域生效，避免与「三万人」重复计数。
BARE_RX = re.compile(r"(?<![第\d.])([" + _CN_CHARS + r"]+[万亿][余多]?)(?![年月元\d" + _CN_CHARS + r"])")

# 区间/并列连词：夹在两个数之间，说明原文给的是一个范围，不是一个矛盾。
# 不收「、」——「三里、五里」是两个并列事实，各指不同对象，该报。
RANGE_GAP = {"到", "至", "~", "～", "—", "－", "-", "或"}

# 尺寸/面积词：原文片段里出现这些，说明量的是「多大」不是「多少人」。
# 「万/千」既是兵力单位也是量级，「面积约15万平方米」会被无差别记成「兵力」，
# 故须按上下文改判。公里/里 已自成「里程」类，不受影响。
_DIM_WORDS = ("平方", "立方", "米", "尺", "丈", "步", "亩", "顷", "寸")

# 归属键明显不是主体的情形（判弱，排表尾让人先看可信的）。
# 只按「结尾词」判，宁可少判：「长安」「延长」是县名，不能用包含式过滤。
_WEAK_SUFFIX = ("约", "长", "宽", "高", "深", "厚", "广", "形", "积", "径",
                "近", "各", "公元", "表示", "估计", "不详", "余人", "多人")
_WEAK_CONTAINS = ("厘米", "毫米", "公里", "平方米", "立方")
# 地理志型文本固定句式「A 在 <县名>县西北 X 里」，字面取前 12 字只能取到方位词，
# 主体（县名）在更前面。凡「行政区字 + 方位词结尾」判弱。
# 只在这个组合下判，避免误伤「山东」「河南」「江南」这类真主体。
_ADMIN_CHARS = ("县", "州", "郡", "城", "府", "关", "镇", "村", "堡", "寨", "台", "口")
_DIR_WORDS = ("东北", "西北", "东南", "西南", "东", "西", "南", "北")
# 类别优先级：同一实体的不同量纲不互判冲突（「18 门」与「4 艘」不是同一件事）。
# 故分组键取 (实体, 单位)，类别只作展示。


def _classify(unit_cls, frag):
    """兵力类里若片段带尺寸词，改判面积/尺寸。"""
    if unit_cls == "兵力" and any(w in frag for w in _DIM_WORDS):
        return "面积/尺寸"
    return unit_cls


def is_weak_entity(ent):
    """归属键是不是明显不像主体（虚词/形状词/单位词/方位词）。只影响排序与标记，不过滤。"""
    if ent in UNIT_CLASS:
        return True
    if any(w in ent for w in _WEAK_CONTAINS):
        return True
    if len(ent) <= 4 and any(ent.endswith(d) for d in _DIR_WORDS) \
            and any(a in ent for a in _ADMIN_CHARS):
        return True
    return ent.endswith(_WEAK_SUFFIX)


def _norm(core, unit, is_cn=False):
    """归一为可比较的数值字符串。中文核心已含万/千量级，不再乘；
    阿拉伯「3万」的单位就是万，须乘回 10000。"""
    if is_cn:
        # 中文里「万/千」既可能是单位也可能是量级：「十万大军」被切成核心「十」+单位「万」，
        # 若不并回就会算成 10。凡中文核心配万/千单位，一律视该单位词为量级。
        if unit in ("万", "千") and not core.endswith(("万", "千")):
            n = float(cn2int(core + unit))
        else:
            n = float(cn2int(core))
    else:
        n = float(core)
        if unit == "万":
            n *= 10000
        elif unit == "千":
            n *= 1000
    return str(int(n)) if abs(n - int(n)) < 1e-9 else f"{n:g}"


def _ctx_entity(text, start, window=12):
    """取数字前 window 字里最长的实体串作为归属键；取不到返回空。"""
    head = text[max(0, start - window):start]
    ents = entities(head)
    if not ents:
        return ""
    return max(ents, key=len)


def scan_book(text):
    """扫一本书，返回 [(实体, 类别, 单位, 数值, 页号, 原句片段)]。"""
    out = []
    # 逐页处理，页号即锚的 book（无则 phys）
    parts = re.split(r"<<<PAGE\s+phys=(\d+)(?:\s+book=(\d+))?[^>]*>>>", text)
    # parts: [前言, phys1, book1, 正文1, phys2, book2, 正文2, ...]
    i = 1
    while i + 2 < len(parts) + 1 and i + 2 <= len(parts):
        page = parts[i + 1] or parts[i]
        body = parts[i + 2] if i + 2 < len(parts) else ""
        hits = []          # (match, core, unit, is_cn)
        used = []          # 已被 NUM_RX 占用的区间，供 BARE_RX 去重
        for m in NUM_RX.finditer(body):
            core, unit = m.group(1), m.group("u")
            hits.append((m, core, unit, not core[0].isdigit()))
            used.append((m.start(), m.end()))
        for m in BARE_RX.finditer(body):
            if any(not (m.end() <= s or m.start() >= e) for s, e in used):
                continue
            core = m.group(1)
            hits.append((m, core, "万" if "万" in core else "千", True))
        hits.sort(key=lambda r: r[0].start())
        prev_end, prev_range = -1, False
        for m, core, unit, is_cn in hits:
            # 区间表述（「八万到十万之间」「300—500 里」）不是两个互相矛盾的值，
            # 而是原文自己给的上下限。夹在两个数之间的连接词若落在 RANGE_GAP 里即认定，
            # 该组不入冲突表（否则每处区间都会伪装成一次「冲突」）。
            gap = body[prev_end:m.start()].strip() if prev_end >= 0 else ""
            is_range = gap in RANGE_GAP
            prev_end, prev_range = m.end(), is_range
            if is_range:
                continue
            ent = _ctx_entity(body, m.start())
            if not ent or len(ent) < 2:
                continue
            val = _norm(core, unit, is_cn)
            s = max(0, m.start() - 14)
            frag = body[s:m.end() + 10].replace("\n", " ").strip()
            out.append((ent, _classify(UNIT_CLASS[unit], frag), unit, val, page, frag))
        i += 3
    return out


def find_conflicts(rows):
    """同 (实体, 单位) 下出现 ≥2 个不同数值 → 冲突。
    返回 [(实体, 类别, 单位, 是否弱归属, 是否同页, [(值,页,片段)...])]。

    分组用单位不用类别：「18 门」与「4 艘」同属装备却不同量纲，混在一起必是假冲突。
    「是否同页」是核心判别：同一页上同一实体出现多个数，绝大多数是同一句里的
    并列分项（「炮兵1300人，步兵600人」），不是前后矛盾；**真矛盾通常跨页甚至跨章**。"""
    by = {}
    for ent, cls, unit, val, page, frag in rows:
        by.setdefault((ent, unit), {"cls": cls, "vals": {}})["vals"].setdefault(
            val, []).append((page, frag))
    out = []
    for (ent, unit), d in by.items():
        vals = d["vals"]
        if len(vals) < 2:
            continue
        # 数值归一后比：「3万」与「三万」在抽取阶段已统一为同一数值字符串
        items = []
        for v, occ in vals.items():
            items.append((v, occ[0][0], occ[0][1], len(occ)))
        items.sort(key=lambda x: float(x[0]) if re.fullmatch(r"[\d.]+", x[0]) else 0)
        pages = {p for v, p, _, _ in items} | {p for occ in vals.values() for p, _ in occ}
        out.append((ent, d["cls"], unit, is_weak_entity(ent), len(pages) == 1, items))
    # 排序即优先级：跨页 + 归属可信者在前；弱归属同页并列者垫底
    out.sort(key=lambda x: (x[3], x[4], -len(x[5]), x[0]))
    return out


def main():
    ap = argparse.ArgumentParser(description="数字一致性核查（纯报告，不阻断）")
    ap.add_argument("--out", default="", help="交付目录（含 03）")
    ap.add_argument("--root", default="", help="批量：交付父目录")
    ap.add_argument("--report", default="", help="报告落点（默认 <out>/number_consistency_report.md）")
    ap.add_argument("--summary", default="", help="批量模式汇总落点")
    ap.add_argument("--max-items", type=int, default=300, help="单本最多列多少条冲突")
    args = ap.parse_args()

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

    summary = ["# 数字一致性核查汇总", "", "| 书 | 抽取数字 | 冲突组 | 涉及条目 |", "|---|---|---|---|"]
    for out in targets:
        book = os.path.basename(os.path.normpath(out))
        try:
            txt = read_delivery03(out, book)
        except Exception as e:
            print(f"⚠️ 跳过 {book}：{e}")
            continue
        rows = scan_book(txt)
        conf = find_conflicts(rows)
        n_items = sum(len(c[5]) for c in conf)
        n_weak = sum(1 for c in conf if c[3])
        n_same = sum(1 for c in conf if c[4])
        n_key = sum(1 for c in conf if not c[3] and not c[4])
        print(f"\n【{book}】抽取数字 {len(rows)} 处 → 冲突组 {len(conf)}"
              f"（涉及 {n_items} 个不同数值；跨页可信 {n_key} 组 / 同页并列 {n_same} 组 /"
              f" 归属疑误 {n_weak} 组，后两类排表尾）")

        lines = [f"# 数字一致性核查（《{book}》）", "",
                 f"> 抽取带单位数字 {len(rows)} 处；同一实体同一单位出现 ≥2 个不同数值者 {len(conf)} 组。",
                 f"> 其中**跨页且归属可信 {n_key} 组**（最可能是真矛盾，排表头）、"
                 f"同页并列 {n_same} 组、归属疑误 {n_weak} 组。",
                 "> **冲突不等于错**：编制数分「在编/实有」、兵力分「投入/总数」、里程分「直线/道里」，",
                 "> 都是合法差异。本节把「同一实体的两个数」摆到一起，裁定归人。",
                 "> **分布**列：同页多条绝大多数是同一句里的并列分项（「炮兵1300人，步兵600人」），",
                 "> 不是前后矛盾；真矛盾一般跨页甚至跨章，故按「跨页优先」排序。",
                 "> **归属**列：标 ⚠️ 者，实体取到的是形状词/虚词/单位词（「长方形」「面积约」「公里」），",
                 "> 大致可判为抽取误。",
                 ""]
        if not conf:
            lines.append("✅ 未发现同一实体下的数值冲突（仅表示本口径下没冲突，不代表全书数字无误）。")
        else:
            lines += ["| # | 实体 | 类别 | 单位 | 数值（页） | 分布 | 归属 | 原文片段 |",
                      "|---|---|---|---|---|---|---|---|"]
            for i, (ent, cls, unit, weak, same, items) in enumerate(conf[:args.max_items], 1):
                vals = " ／ ".join(f"{v}（p{p}）" for v, p, _, _ in items)
                frag = items[0][2][:50].replace("|", "\\|")
                lines.append(f"| {i} | {ent} | {cls} | {unit} | {vals} | "
                             f"{'同页' if same else '跨页'} | {'⚠️ 疑误' if weak else '✅'} | {frag} |")
            if len(conf) > args.max_items:
                lines.append(f"\n（另有 {len(conf) - args.max_items} 组未列）")
        lines += ["", "## 处置建议", "",
                  "逐组三选一，并把裁定写进 04 §四 4.4（`work/04_dispositions.md`）：",
                  "① **书错**：底本排印/OCR 之误 → 走补丁改 03 并留痕；",
                  "② **口径不同**：在 02 或 01 该条注明「在编与实有之分」「投入与总数之分」，不改书；",
                  "③ **抽取误**：实体归属判错（数字前的词不是主体）→ 本条忽略，不必处置。", ""]
        rp = args.report or os.path.join(out if not args.root else out, "number_consistency_report.md")
        try:
            with open(rp, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(lines) + "\n")
            print(f"  报告 → {rp}")
        except Exception as e:
            print(f"  ⚠️ 报告落盘失败：{e}")
        summary.append(f"| {book} | {len(rows)} | {len(conf)} | {n_items} |")

    if args.root and args.summary:
        try:
            with open(args.summary, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(summary) + "\n")
            print(f"\n汇总 → {args.summary}")
        except Exception as e:
            print(f"⚠️ 汇总落盘失败：{e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
