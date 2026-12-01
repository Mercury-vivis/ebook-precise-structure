#!/usr/bin/env python3
# _argue.py —— 论点层公共模块（Q6 论点—证据表 / Q8 人物索引）
#
# 为什么需要这一层：01 按章编译 notes，02 原实现（extract_events / extract_card）也读 notes，
#   两者同源同料，02 必然只是 01 的同构子集。要让 02 具备 01 给不出的内容，只能在**编译之后**
#   再做一次跨章计算：① 把各章论点聚成「贯穿全书的主张」（跨章视图，按章写 01 时结构上做不到）；
#   ② 回到 03 干净正文里定位每条论点的支撑原句（01 只记论点与锚，不记「该页哪句话是证据」）；
#   ③ 按证据页数与转折句给出强度与限定（跨章比对才有的判定）。
#
# 本模块只被两个 assemble 与 check 类脚本 import，不是独立 CLI。
#
# 口径诚实声明（勿在文档里拔高）：
#   - 实体抽取是**字面切分 + 停用词过滤**，不是分词、不是语义理解。它判的是「字面重合」。
#   - 「强度」是按证据页数与转折词算的**结构信号**，不是对论证质量的评价。
#   - 报出的任何一条都要人核；本模块的输出定位是「把可疑处指到页」，不是判决。
#
# 编码铁律：所有写盘走调用方的 _common.safe_write（LF/原子/备份）；本模块不直接写盘。

import re

# ── 论点小节：哪些小节承载「作者主张」（进论点表）─────────────────────
# 词表来自全库 395 本已交付 01 的小节名频次实测（1490 种形态，取高频主张型）：
#   核心内容要点 6507 / 历史意义与影响 4810 / 论证要点 2758 / 几点认识 1380 /
#   政治军事制度要点 815 / 本章论题 533 / 我的认识 490 / 影响与评价 411 / 本篇要旨 215 /
#   适用范围与局限 209 / 军事地理意义 137 / 承上启下 669 / 篇间逻辑关系 615
# 只收主张型。**「关键原句摘录」（14422 次）与「核心概念」（3000 次）必须排除**——
#   前者是引文、后者是词条，混进论点表会让表被引文淹没，且两者都不是「作者主张」。
CLAIM_SECTIONS = [
    "论题", "要旨", "主旨", "核心命题", "主要观点", "结论",
    "论证", "认识", "内容要点", "核心要点", "要点",
    "历史意义", "意义", "影响", "适用范围", "局限",
    "承上启下", "篇间逻辑",
]
# 叙事/罗列型小节：明确排除，防止把「发生了什么」当「作者主张」。
# 「校勘要点」也在此列——它是整理者对底本的说明，不是本书作者的主张。
NARRATIVE_SECTIONS = [
    "过程要点", "大事编年", "纪事条目", "沿革脉络", "重要经历", "历史评价",
    "概况", "概说", "地形", "关隘", "要地", "机构", "职官", "关键制度",
    "关键原句", "摘录", "核心概念", "关键概念", "概念", "校勘", "经文",
    "存疑", "关联事件", "性格", "关键转折", "大事脉络",
]

# ── 锚点正则（与 pipeline_assemble / assemble_epub 同源口径）─────────────
_PGN = r"(\d+(?:\s*[–—~-]\s*\d+)?)"
_PSEQ = r"(?:\s*[、，,]\s*\d+(?:\s*[–—~-]\s*\d+)?)*"
_ANCHOR_PATTERNS = [
    re.compile(r"[（(]\s*原书页[码]?\s*" + _PGN + _PSEQ + r"\s*[)）]"),
    re.compile(r"[（(]\s*SEC idx=\s*" + _PGN + r"\s*[)）]"),
    re.compile(r"[（(]\s*phys\s*(\d+)\s*[)）]"),
]

# ── 停用词：用于从「字面切分」结果里剔除不承载信息的串 ─────────────────
_STOP = set("""
的 了 在 是 和 与 及 或 而 也 就 都 又 但 却 因 由 于 从 向 对 为 以 之 其 此 该 本 等 者 所 被 把 将 则 已 未 不 无 有
一个 一种 一些 这些 那些 这一 那一 其中 因此 所以 但是 然而 不过 并且 以及 不是 就是 可以 能够 已经 还是 或是
我们 他们 作者 本书 全书 本章 该章 上述 下面 以上 以下 如下 所谓 即 亦称 等于 属于 成为 作为 出现 存在
""".split())

# 转折词：用于识别「限定 / 反例」线索（不是判反例，是提示这里有让步）
CONTRAST_WORDS = ["但", "然而", "不过", "却", "虽", "惟", "然则", "反之", "相反", "例外", "仅", "只"]

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]{2,12}")


def entities(text, min_len=2, max_len=8):
    """从中文文本抽「字面候选实体」：连续汉字串切分 + 停用串过滤。

    不是分词：把「曹操晚年始设都督」切成「曹操晚年始设都督」整串（超长截断），
    再取其中的 2–4 字子串会让组合爆炸。故采取「按标点/虚词断开 → 取 2–max_len 的独立串」：
    先以非汉字与常用虚词为界断开，再滤长度。对「曹操/都督/合肥」这类专名够用；
    对长句概括（「作者认为…」）抽不出实体，返回空，调用方据此降级（不强判）。
    """
    if not text:
        return set()
    out = set()
    # 以标点、书名号、数字、空白切段
    for seg in re.split(r"[^\u4e00-\u9fff]+", text):
        if not seg:
            continue
        # 段内再按虚词切：用虚词作分隔符（保留两侧），避免「曹操晚年始设」整段成一个"实体"
        parts = re.split(r"[的了在是和与及或而也就都又但却因由于从向对为以之其此该本等者所被把将则已未不无有]", seg)
        for p in parts:
            p = p.strip()
            if min_len <= len(p) <= max_len and p not in _STOP:
                out.add(p)
            elif len(p) > max_len:
                # 长串按 max_len 滑窗取若干段（覆盖「曹魏都督诸州军事」类长专名）
                for i in range(0, len(p) - min_len + 1, max(1, min_len)):
                    q = p[i:i + max_len]
                    if min_len <= len(q) <= max_len and q not in _STOP:
                        out.add(q)
    return out


def split_sentences(text):
    """按句末标点与换行切句（中文句读稀少时以换行为主）。"""
    if not text:
        return []
    parts = re.split(r"(?<=[。！？；])|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def strip_anchor(text):
    """剥掉文本中的页锚，返回 (无锚文本, 页号字符串)。页号取首个命中。"""
    page = ""
    out = text
    for rx in _ANCHOR_PATTERNS:
        m = rx.search(out)
        if m and not page:
            page = re.sub(r"\s*([–—~-])\s*", "–", m.group(1))
        out = rx.sub("", out)
    return out.strip(), page


def _claim_section(sec):
    """判断小节名是否承载「作者主张」，返回 True/False。"""
    if not sec:
        return False
    if any(k in sec for k in NARRATIVE_SECTIONS):
        return False
    return any(k in sec for k in CLAIM_SECTIONS)


def extract_claims(note_text, default_no=1, default_name=""):
    """从单份笔记抽论点条目。

    返回 [{"no","name","section","claim","page"}]。
    只收主张型小节（CLAIM_SECTIONS）下的 `- ` 与 `> ` 行；正文叙述段不计（那是转述，不是主张）。
    """
    claims = []
    cur_no, cur_name, cur_sec = default_no, default_name, None
    for line in (note_text or "").splitlines():
        m = re.match(r"^##\s+(\d+)\.\s+(.+?)\s*$", line)
        if m:
            cur_no, cur_name, cur_sec = int(m.group(1)), m.group(2).strip(), None
            continue
        m = re.match(r"^##\s+第?\s*([一二三四五六七八九十百千]+)[、章]\s*(.+?)\s*$", line)
        if m:
            cur_no = _cn2int(m.group(1))
            cur_name, cur_sec = m.group(2).strip(), None
            continue
        m = re.match(r"^\*\*\s*(.+?)\s*\*\*", line)
        if m:
            cur_sec = m.group(1)
            continue
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            # 三级标题视为新的小节边界（卷首/子节），不再沿用上级主张小节
            cur_sec = m.group(1)
            continue
        if not _claim_section(cur_sec):
            continue
        m = re.match(r"^\s*[-*]\s+(.+?)\s*$", line) or re.match(r"^\s*>\s*(.+?)\s*$", line)
        if not m:
            continue
        body, page = strip_anchor(m.group(1))
        body = re.sub(r"^\s*\d+[.、)]\s*", "", body).strip()
        if len(body) < 6:
            continue
        claims.append({"no": cur_no, "name": cur_name, "section": cur_sec,
                       "claim": body, "page": page})
    return claims


def _cn2int(s):
    """中文数字转整数。实现已并到 `_common.cn2int`（单一源），此处只作转发。
    旧本地版本遇「万」返回 0 而不报错，属静默错值，故不再保留第二份。"""
    from _common import cn2int
    return cn2int(s)


def group_claims_by_key(claims, min_len=3, min_df=2, df_ratio=0.15, max_df=30):
    """把跨章论述按「共享关键词」分组，返回 [(键, 成员列表)]。

    为什么不用并查集聚类（三次实测结论）：并查集有**链式传染**——A~B、B~C 连接后 A 与 C
    也同簇，即使二者毫无关系。《建国以来毛泽东文稿·第15册》实测：888 条论点被并成一个
    672 条的巨簇（ml=3/nk=1），等于什么也没分。簇一旦大到这个程度，就没有索引价值了。

    改「按键分组 + 多标签」：每组由一个明确的字面键定义，一条论述可同时出现在多组里，
    不做传递、不强行归并。好处是**每组都可解释**（"因『断陇道』而聚"），读者一眼能判
    这组是否成立；坏处是不构成互斥的整体划分——但这里本来也不需要互斥，需要的是"沿哪条
    线找得到"。

    去冗余：若组 A 的键是组 B 的键的子串、且 A 的成员被 B 覆盖，则丢 A（更具体的键胜出）。

    诚实边界：这是**主题线索的分布**，不是「作者论证骨架」的重建。骨架要靠人读出来，
    机器只能给出它的可检索入口。
    """
    n = len(claims)
    if n < 2:
        return []
    ents = [entities(c["claim"]) for c in claims]
    texts = [c["claim"] for c in claims]
    df = {}
    for e in ents:
        for t in e:
            df[t] = df.get(t, 0) + 1
    cap = min(max(min_df, int(n * df_ratio)), max_df)

    groups = []
    for t, d in df.items():
        if len(t) < min_len or d < min_df or d > cap:
            continue
        members = [c for i, c in enumerate(claims) if t in texts[i]]
        if len({c["no"] for c in members}) < 2:
            continue  # 只在一章内出现，不构成「跨章线索」
        groups.append((t, members))

    # 去冗余：具体键优先（键长且成员被覆盖者留下）
    groups.sort(key=lambda g: (-len(g[0]), -len(g[1])))
    kept = []
    for t, mem in groups:
        ids = {id(c) for c in mem}
        redundant = False
        for t2, mem2 in kept:
            if t2 != t and t in t2 and ids <= {id(c) for c in mem2}:
                redundant = True
                break
        if not redundant:
            kept.append((t, mem))
    # 跨章最多的排前面
    kept.sort(key=lambda g: (-len({c["no"] for c in g[1]}), -len(g[1])))
    return kept


def find_evidence(page_text, claim, maxlen=48):
    """在给定页块文本里找与 claim 字面重合最多的句子，作为「支撑原文」。

    返回 (句子, 重合实体数)。无重合返回 ("", 0)。
    这是定位辅助，不是判决：重合多不等于语义支持，须人核。
    """
    ce = entities(claim)
    if not ce or not page_text:
        return "", 0
    best, best_hit = "", 0
    for s in split_sentences(page_text):
        se = entities(s)
        hit = len(ce & se)
        if hit > best_hit and len(s) >= 8:
            best, best_hit = s, hit
    if len(best) > maxlen:
        best = best[:maxlen] + "…"
    return best, best_hit


def has_contrast(sentence):
    return any(w in (sentence or "") for w in CONTRAST_WORDS)


def strength_of(pages, contrast=False):
    """按「独立证据页数」给结构强度：≥3 强 / 2 中 / 1 弱。

    有转折线索的标「有限定」，不自动降档——降档与否是人判。
    """
    p = {x for x in pages if x}
    n = len(p)
    label = "强" if n >= 3 else ("中" if n == 2 else "弱")
    return label + ("（有限定）" if contrast else ""), n


def _near_pages(blocks, max_span=2):
    """构造「页号 → 邻近页号列表」映射（按整数页序，±max_span）。

    为什么需要：笔记的页锚是「该要点概括所据的主页」，原书论证常跨前后页；
    声明页找不到对应原句时，扩到邻页再找一次，命中即标「邻近页 N（须核）」——
    宁可多给一条可疑线索，也不要一整列「未定位」把表变成废纸。
    """
    nums = sorted(int(p) for p in blocks if str(p).isdigit())
    pos = {p: i for i, p in enumerate(nums)}
    out = {}
    for p in nums:
        i = pos[p]
        out[str(p)] = [str(nums[j]) for j in range(max(0, i - max_span), min(len(nums), i + max_span + 1))
                       if nums[j] != p]
    return out


def build_argument_sections(claims, blocks, prefix="", page_label="原书页",
                            max_groups=12, detail_no_evidence=False):
    """生成 02 的两节 markdown：跨章主题线索 + 论证索引。

    claims: extract_claims 的合并结果（全部章）
    blocks: {页号字符串: 文本}（03 干净正文按页切块）
    max_groups: 跨章线索最多列几组（888 条论点的书写出 179 组会把 02 撑爆，
                实测《建国以来毛泽东文稿·第15册》）。截断时显式写出总数。
    detail_no_evidence: True 时无证据条目也逐条列（默认汇总，清单另落报告）。

    返回 (线索节, 索引节, stats)。stats 含 no_evidence 计数与待落报告的清单。
    """
    if not claims:
        return "", "", {"claims": 0, "clusters": 0, "no_evidence": 0, "no_ev_items": []}

    near = _near_pages(blocks)
    # 每条论点补「支撑原文 / 证据状态 / 限定」
    enriched = []
    no_ev = 0
    for c in claims:
        page = c.get("page") or ""
        p0 = re.split(r"[–—~-]", page)[0] if page else ""
        sent, hit, where = "", 0, ""
        if p0 and p0 in blocks:
            sent, hit = find_evidence(blocks[p0], c["claim"])
            where = p0 if sent else ""
        if not sent and p0:
            # 声明页无对应原句 → 邻页兜底（最多 ±2 页），命中须人核
            for q in near.get(p0, []):
                s2, h2 = find_evidence(blocks.get(q, ""), c["claim"])
                if s2:
                    sent, hit, where = s2, h2, q
                    break
        if p0 and not sent:
            no_ev += 1
        enriched.append(dict(c, evidence=sent, ev_hit=hit, ev_page=where,
                             contrast=has_contrast(sent) or has_contrast(c["claim"])))

    # ① 跨章主题线索：按关键词分组（每组可解释、可核），写明聚合键与分布章节
    all_groups = group_claims_by_key(enriched)
    groups = all_groups[:max_groups]
    cross_lines = []
    for gi, (key, grp) in enumerate(groups, 1):
        chapters = sorted({c["no"] for c in grp})
        pages = [c.get("page", "") for c in grp if c.get("page")]
        contrast = any(c["contrast"] for c in grp)
        st, npg = strength_of(pages, contrast)
        cross_lines.append(f"### 线索 {gi}｜「{key}」（第 {'、'.join(str(x) for x in chapters)} 章，{len(grp)} 条）")
        cross_lines.append(f"- 分布：{len(chapters)} 章 / {len(grp)} 条论述 / 独立证据页 {npg} 页")
        cross_lines.append(f"- 结构信号：{st}"
                           "（按独立证据页数判定，**不是**论证质量的评价）")
        cross_lines.append(f"- 分组依据：字面共享「{key}」。同组只说明都提到这个词，"
                           "是否属同一主张须人核——本表给的是可检索线索，不是作者论证骨架")
        cross_lines.append("")
        cross_lines.append("| 章 | 论述 | 页 | 该页支撑原文 |")
        cross_lines.append("|---|---|---|---|")
        for c in grp:
            ev = c["evidence"] or "未定位到同页原句"
            if c["evidence"] and c["ev_page"] and c["ev_page"] != c["page"]:
                ev += f"（邻近页 {c['ev_page']}，须核）"
            cross_lines.append(f"| {c['no']} | {_esc(c['claim'])} | {c['page'] or '—'} | {_esc(ev)} |")
        cross_lines.append("")
    if len(all_groups) > len(groups):
        cross_lines.append(f"（全书共检出 {len(all_groups)} 组跨章线索，按跨章数与条数取前 "
                           f"{len(groups)} 组；其余见本卡论证索引与 01。）")
        cross_lines.append("")

    # ② 论证索引：按章列主张。有证据的逐条列；无证据的默认汇总（清单另落报告文件）——
    #    888 条论点的经验：全逐条列会把 02 从「速查卡」变成第二本 01。
    idx_lines = []
    no_ev_items = []
    by_ch = {}
    for c in enriched:
        by_ch.setdefault(c["no"], []).append(c)
    for no in sorted(by_ch):
        items = by_ch[no]
        name = items[0].get("name") or ""
        ev_items = [c for c in items if c["evidence"]]
        miss = [c for c in items if not c["evidence"]]
        no_ev_items += [dict(c, chapter_name=name) for c in miss]
        idx_lines.append(f"### 第{no}章 {name}")
        if ev_items:
            idx_lines.append("| 主张 | 支撑原文（同页） | 页 | 证据 | 反例/限定 |")
            idx_lines.append("|---|---|---|---|---|")
            for c in ev_items:
                ev = f"命中共现 {c['ev_hit']} 词"
                if c["ev_page"] and c["ev_page"] != c["page"]:
                    ev += f"；邻近页 {c['ev_page']}"
                limit = ""
                if c["contrast"]:
                    limit = "该页含让步/转折表述，须核是否构成反例"
                idx_lines.append(
                    f"| {_esc(c['claim'])} | {_esc(c['evidence'])} | {c['page'] or '—'} "
                    f"| {ev} | {limit or '未见'} |")
        if detail_no_evidence:
            for c in miss:
                idx_lines.append(f"| {_esc(c['claim'])} | — | {c['page'] or '—'} | 未定位到原句 | 未见 |")
        elif miss:
            # 显式写出条数与去处：空白会被读成"没查"，而这一列恰是"该论点在本页找不到支撑"的信号
            idx_lines.append(f"> ⚠️ 本章另有 **{len(miss)} 条**主张在本页及邻近 2 页未定位到支撑原句"
                             f"（清单见 `work/claim_no_evidence.md`）。这不是「论点错」，可能是"
                             f"笔记概括跨了多页、或该论点属精读者的推断（应带 `〔C 推断〕`）。")
        idx_lines.append("")

    stats = {"claims": len(enriched), "clusters": len(groups),
             "clusters_all": len(all_groups), "no_evidence": no_ev, "no_ev_items": no_ev_items}
    return "\n".join(cross_lines).strip(), "\n".join(idx_lines).strip(), stats


def no_evidence_report_md(stats, book=""):
    """把「未定位到支撑原句」的主张清单渲染成 work 层报告。

    为什么单独立文件而不全塞进 02：这些条目在 02 里只留一行汇总（保 02 的速查属性），
    但它们是**最需要人看的东西**——一条主张在书里找不到支撑，要么笔记概括跨了多页、
    要么它是精读者的推断（应带 `〔C 推断〕`）、要么是过度概括。汇总行指到这里，人可逐条核。
    """
    items = stats.get("no_ev_items") or []
    lines = [f"# 未定位到支撑原句的主张清单{'（《' + book + '》）' if book else ''}", "",
             f"> 共 {len(items)} 条 / 全书主张 {stats.get('claims', 0)} 条"
             f"（{len(items) / max(1, stats.get('claims', 1)) * 100:.1f}%）。",
             "> 判定口径：在该主张所标页及前后各 2 页内，未找到与其字面重合 ≥1 个实体的句子。",
             "> **这不是「主张错了」**。三种常见成因：① 笔记的一句话概括跨了多页，单页哪句都不完全对应；",
             "> ② 该主张本是精读者的推断，按 §6.7 应标 `〔C 推断〕`；③ 概括过度，把作者未说的说成作者观点。",
             "> 逐条核过之后：属 ① 的，在笔记里补第二页锚；属 ② 的，补 C 标签；属 ③ 的，改写成原文能支撑的表述。",
             ""]
    cur = None
    for it in items:
        if it.get("no") != cur:
            cur = it.get("no")
            lines.append(f"## 第{cur}章 {it.get('chapter_name', '')}")
            lines.append("")
        lines.append(f"- p{it.get('page') or '—'}｜{it.get('claim', '')}（小节：{it.get('section', '')}）")
    return "\n".join(lines) + "\n"


# ============================================================================
# 全书论证骨架：可机制化的那半（Q9-甲）
# ----------------------------------------------------------------------------
# 为什么只做一半：Q9 的原意是「核心命题 → 分论点 → 承担章节 → 证据类型」的论证层级。
# 其中「核心命题是什么」「作者在跟谁争论」机判不了——Q6 的跨章线索已证过这一点：
# 字面分组只能给出「都提到同一个词」，给不出「这个论点由哪几章承担」。
# 叠加上 Q6 实践里的三次失败（交集聚出 0 簇 / 过度聚合 / 并查集链式传染），
# 结论是：**脚本做不出论证层级，硬做只会产出看着成套、实则无意义的表**。
# 故只做两件能被字面统计支撑的事，其余交人：
#   ① 主张密度（每章主张条数 / 千字）—— 找出「这章几乎没有主张」的结构性偏薄；
#   ② 主张 × 章节覆盖矩阵 —— 哪些主题只有一章提、哪些跨了多章（跨章才有资格叫主线）。
# 骨架本体写成**待填模板**，并如实标「须人写」——不做半拉工程的假装完成。
# ============================================================================

SKELETON_TODO = "（待填）"


def claim_density(claims, chapters):
    """每章主张条数与密度。返回 (rows, stats)。

    rows: [(no, name, 主张条数, 字数或None, 密度串)]
    stats: {claims, chapters_with_claim, thin: [章号]}
    「偏薄」的判据只用绝对条数（0 条或 ≤ 全书中位数的一半），不设阈值常量——
    这类书的章篇幅差异极大，比例判据会误伤短章。
    """
    by = {}
    for c in claims:
        by.setdefault(c.get("no"), []).append(c)
    rows, nums = [], []
    for ch in chapters or []:
        no = ch.get("no")
        n = len(by.get(no, []))
        nums.append(n)
        chars = ch.get("chars")
        dens = (f"{n / (chars / 1000):.1f}" if isinstance(chars, int) and chars > 0 else "—")
        rows.append((no, ch.get("name", ""), n, chars, dens))
    med = sorted(nums)[len(nums) // 2] if nums else 0
    thin = [r[0] for r in rows if med and r[2] <= med * 0.5]
    return rows, {"claims": len(claims), "chapters_with_claim": sum(1 for x in nums if x),
                  "thin": thin, "median": med}


def claim_density_md(rows, stats):
    """主张密度表（可直接嵌 02）。"""
    lines = ["| 章 | 章名 | 主张 | 字数 | 密度（条/千字） |", "|---|---|---|---|---|"]
    for no, name, n, chars, dens in rows:
        mark = " ◀ 偏薄" if no in stats["thin"] else ""
        lines.append(f"| {no} | {_esc(name)}{mark} | {n} | {chars if chars else '—'} | {dens} |")
    lines.append("")
    if stats["thin"]:
        lines.append(f"> 标 ◀ 的 {len(stats['thin'])} 章主张条数不到全书中位数（{stats['median']} 条）"
                     f"的一半：**可能是这章确实以叙述为主，也可能是整章没抽出主张**。"
                     f"两种情况的处置完全不同——前者不必动，后者要回看该章笔记的「论题/要旨/结论」类小节"
                     f"是否写成了一句话（`_argue.CLAIM_SECTIONS` 有全表）。"
                     f"**本表不下结论，只把偏薄的章点出来。**")
    else:
        lines.append("> 各章主张条数均在中位数一半以上，未发现明显的结构性偏薄。")
    lines.append("")
    return "\n".join(lines)


def claim_theme_matrix(claims, max_rows=24):
    """主题 × 章节覆盖矩阵：哪些字面主题跨了几章。

    与 02「跨章主题线索」的区别：那节逐组展开论述与证据（给人读），本节只给**一张计数表**
    （给自己判断主线）。同一套分组函数，两种粒度。

    只列**跨 ≥2 章**的主题——只在一章出现的词不构成「主线」的证据。
    """
    groups = group_claims_by_key(claims)
    rows = []
    for key, grp in groups:
        chs = sorted({c.get("no") for c in grp})
        if len(chs) < 2:
            continue
        rows.append((key, chs, len(grp)))
    rows.sort(key=lambda x: (-len(x[1]), -x[2], x[0]))
    if not rows:
        return "", {"themes": 0}
    lines = ["| 主题（字面键） | 承担章节 | 论述条数 |", "|---|---|---|"]
    for key, chs, n in rows[:max_rows]:
        lines.append(f"| {_esc(key)} | {'、'.join(str(x) for x in chs)} | {n} |")
    lines.append("")
    if len(rows) > max_rows:
        lines.append(f"（跨 ≥2 章的主题共 {len(rows)} 个，按承担章数取前 {max_rows} 个。）")
        lines.append("")
    lines.append("> 本表只按**字面键**统计覆盖章数，不判「是否同一论点」——"
                 "跨章多的词往往是人物名或地名（凡讲某事必提到某人），"
                 "真正的主线要人在骨架里认定。故本表是**筛子**，不是结论。")
    lines.append("")
    return "\n".join(lines), {"themes": len(rows)}


def skeleton_template_md(claims, chapters, book=""):
    """生成 `work/argument_skeleton.md` 待填模板（Q9-甲的人写入口）。

    设计要点：**不给人空白页**。每章先摆出「这章抽出 N 条主张，前 3 条是……」，
    人看着具体句子填，比对着空表凭空想「本章核心命题是什么」容易得多。
    填完把 `（待填）` 全部替换掉，脚本据此判定「已填」。
    """
    by = {}
    for c in claims:
        by.setdefault(c.get("no"), []).append(c)
    lines = [f"# 全书论证骨架{'（《' + book + '》）' if book else ''}", "",
             "> **这一份由人写，脚本给不了。** 骨架要回答的是「作者的核心命题是什么、由哪几章承担、"
             "在跟谁争论」——这三件都是语义判断，字面统计做不出来。",
             "> 下面的底数由 `_argue.extract_claims` 从笔记抽，供你落笔时参照。",
             "> 填完把每一处占位（括号里写着待填的那种）都替换成本书实情；"
             "只要还剩一处，`assemble` 就判本节未填、并如实标出。", "",
             "## 一、核心命题（一句话说清作者要证明什么）", "", SKELETON_TODO, "",
             "## 二、分论点 → 承担章节 → 证据类型 → 与谁争论", "",
             "| # | 分论点 | 承担章节 | 证据类型 | 与谁争论 |", "|---|---|---|---|---|",
             f"| 1 | {SKELETON_TODO} | | | |", f"| 2 | {SKELETON_TODO} | | | |", "",
             "> 证据类型按实际填：原始档案 / 考古实物 / 前人研究 / 统计推断 / 文本细读。",
             "> 「与谁争论」写具体人名与著作；书里没有明确论敌的，写「未见明确论敌」，不要编。", "",
             "## 三、各章在骨架中的位置", ""]
    for ch in chapters or []:
        no = ch.get("no")
        cs = by.get(no, [])
        lines.append(f"### 第{no}章 {ch.get('name', '')}")
        lines.append("")
        lines.append(f"- 抽出主张 {len(cs)} 条")
        for c in cs[:3]:
            lines.append(f"  - （{c.get('page') or '—'}）{c.get('claim', '')}")
        if len(cs) > 3:
            lines.append(f"  - …另 {len(cs) - 3} 条见 02 论证索引")
        if not cs:
            lines.append("  - ⚠ 本章未抽出主张：若本章实为叙述/制度铺陈，写「本章为后文铺垫」，"
                         "不要硬造命题。")
        lines.append(f"- 本章承担：{SKELETON_TODO}")
        lines.append("")
    return "\n".join(lines)


def skeleton_outline_md(text):
    """从人写好的骨架文件里取内容嵌进 02；只取正文，去掉一级标题与引用说明行。

    判「是否还留着占位」时，**先剔除 `> ` 说明行与 HTML 注释**：
    使用者完全可能在说明里提到占位字样（模板自己的提示就这样），那不构成「没填」。
    只要有任意一处正文占位残留，就整体判未填——防「填了一半当完成」。
    """
    if not text:
        return ""
    body_lines = [ln for ln in text.splitlines()
                  if not ln.startswith("> ") and not ln.strip().startswith("<!--")]
    if SKELETON_TODO in "\n".join(body_lines):
        return ""
    out = []
    for ln in text.splitlines():
        if ln.startswith("# ") or ln.startswith("> "):
            continue
        # 标题降级：骨架文件是独立文档（## 一、核心命题），嵌进 02 后不能与 02 的节号撞车。
        # 去掉「一、」这类独立编号（02 里已有二.1/二.2/二.3），层级降到 #### / #####。
        m = re.match(r"^(#{2,3})\s+(?:[一二三四五六七八九十]+、)?\s*(.*)$", ln)
        if m:
            ln = "#" * (len(m.group(1)) + 2) + " " + m.group(2)
        out.append(ln)
    return "\n".join(out).strip()


def build_skeleton_section(claims, chapters, existing_text="", book="", heading="##",
                           sec_no="二"):
    """组装 02 的「全书论证骨架」一节。返回 (md, stats, template_md)。

    本模块不写盘（见文件头约定），三件事都由调用方做：
      · 首次调用时 template_md 非空 → 调用方落盘 `work/argument_skeleton.md`；
      · 之后调用方读该文件传进 existing_text；
      · md 为空表示无主张可统计，调用方不出此节。

    三态，如实标注（「不留半拉工程」的落点）：
      ① 无 claims             → md = ""，不出节
      ② 模板在但仍是（待填）   → 出底数 + 覆盖矩阵，并**显式写「未填」**，不冒充完成
      ③ 已填                  → 底数 + 覆盖矩阵 + 人写正文
    """
    if not claims:
        return "", {"claims": 0, "filled": False}, ""

    rows, dstat = claim_density(claims, chapters)
    theme_md, tstat = claim_theme_matrix(claims)
    body = skeleton_outline_md(existing_text or "")
    filled = bool(body)
    template_md = "" if (existing_text or "").strip() else skeleton_template_md(
        claims, chapters, book)
    if template_md and SKELETON_TODO not in template_md:
        template_md = ""   # 理论上不会发生；防生成器与判据脱节

    L = []
    L.append(f"{heading} {sec_no}、全书论证骨架（核心命题 → 分论点 → 承担章节 → 证据类型）")
    L.append("> 这一节要回答的是：**作者要证明什么、由哪几章承担、在跟谁争论**。")
    L.append("> 这三件是语义判断，脚本做不出来（Q6 的跨章线索已证过：字面分组只能给出"
             "「都提到同一个词」）。故本节分两层——")
    L.append("> **自动层**给底数与覆盖筛子，**人写层**给骨架本体。")
    L.append("")

    L.append(f"{heading}# {sec_no}.1 底数（自动统计，可直接引用）")
    L.append("")
    L.append(claim_density_md(rows, dstat))
    if theme_md:
        L.append(f"{heading}# {sec_no}.2 主题 × 章节覆盖矩阵（自动·筛子）")
        L.append("")
        L.append(theme_md)

    if filled:
        L.append(f"{heading}# {sec_no}.3 骨架（人写，见 `work/argument_skeleton.md`）")
        L.append("")
        L.append(body)
    else:
        L.append(f"{heading}# {sec_no}.3 骨架（**未填**）")
        L.append("")
        L.append("⚠ **本节尚未填写**——不是「本书没有主线」，是「还没人把它读出来」。")
        L.append("")
        L.append("填写入口：`work/argument_skeleton.md`（模板已按章生成，每章附前 3 条既抽主张作参照）。"
                 "填完重跑 assemble，本节自动替换为正文。")
        L.append("")
        L.append("补写要求三条：① 核心命题一句话；② 每条分论点写明**承担章节**与**证据类型**；"
                 "③ 「与谁争论」写具体人名与著作，书中无论敌的写「未见明确论敌」——不要编。")
        L.append("")
    return "\n".join(L), {"claims": len(claims), "filled": filled,
                           "themes": tstat.get("themes", 0), "thin": len(dstat["thin"])}, template_md


def is_person_like(s):
    """判一个串是否像人名（用于从专名库里筛可入人物索引的条目）。

    规则：2–6 个汉字（可含「·」），不含数字/拉丁/标点/空格。
    现有库里有大量「整句片段」条目（如「5月24日晚占领安顺场。在尾追之国民党军」），
    用本函数挡在人物索引之外——它们只作纠错对照，不是人物。
    """
    if not s:
        return False
    if not re.fullmatch(r"[\u4e00-\u9fff·]{2,6}", s):
        return False
    return s not in _STOP


def build_name_index(blocks, lib_names, extra_names=None, max_pages=12):
    """生成「专名索引（正名 → 异名 → 页）」。

    lib_names: [{"name","aliases":[...]}]——只取 is_person_like 的条目
    extra_names: book_meta.proper_names（本书白名单，可能只给正名）
    返回 (markdown, 覆盖统计 dict)。

    只覆盖**已登记**专名：未登记的不会凭空出现。这是检索入口，不是专名全集；
    要扩大覆盖靠 export_proper_names.py 攒库 + 精读时登记异名（见 SKILL §5.2）。
    """
    entries = []
    seen = set()
    for e in (lib_names or []):
        nm = (e.get("name") or "").strip()
        if not is_person_like(nm):
            continue
        aliases = [a for a in (e.get("aliases") or []) if is_person_like(a)]
        entries.append({"name": nm, "aliases": aliases})
        seen.add(nm)
    for nm in (extra_names or []):
        nm = (nm or "").strip()
        if is_person_like(nm) and nm not in seen:
            entries.append({"name": nm, "aliases": []})
            seen.add(nm)
    if not entries:
        return "", {"persons": 0, "hit": 0}

    # 预先拼全文，逐页定位（一次遍历，避免 N 次 grep）
    page_text = {p: t for p, t in (blocks or {}).items()}
    rows, hit = [], 0
    for e in entries:
        forms = [e["name"]] + e["aliases"]
        pages, count = [], 0
        for p, t in page_text.items():
            n = sum(t.count(f) for f in forms)
            if n:
                count += n
                if len(pages) < max_pages:
                    pages.append(p)
        if not count:
            continue
        hit += 1
        alias_txt = "、".join(e["aliases"]) if e["aliases"] else "—"
        pg = "、".join(pages) + ("…" if len(pages) >= max_pages else "")
        rows.append(f"| {_esc(e['name'])} | {_esc(alias_txt)} | {pg} | {count} |")

    if not rows:
        return "", {"persons": len(entries), "hit": 0}
    head = ["> 覆盖范围＝本书已登记的专名（跨卷专名库 + `book_meta.proper_names`），"
            "含人名、地名、机构名等。**未登记的专名不在此表**——这不是全集，是检索入口；缺谁就补进专名库。",
            "> 异名为「—」表示库内尚未登记该专名的其他称谓（如蒋介石/蒋中正/蒋委员长），"
            "此时检索只认正名一条。补异名：在 `references/proper_names_cross_book.json` 对应条目加 "
            "`aliases: [...]`，下次生成即生效。", "",
            "| 正名 | 异名 | 出现页 | 次数 |", "|---|---|---|---|"]
    return "\n".join(head + rows), {"persons": len(entries), "hit": hit}


def _esc(s):
    """表格单元格转义（与 _common.esc_cell 同口径的最小实现，避免循环 import）。"""
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()
