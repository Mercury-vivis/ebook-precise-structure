#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
_common.py —— ebook-precise-structure 技能共享内部模块

pipeline_assemble.py（PDF 路径）与 assemble_epub.py（EPUB 路径）共用的确定性匹配工具。
抽到此处单一真相源，避免「改一处忘另一处」的双路径漂移（B3 一期）。

两脚本运行方式均为 `python scripts/<脚本>.py ...`，脚本所在目录自动进入 sys.path[0]，
故 `from _common import ...` 可直接解析（无需改 PYTHONPATH）。

版本双轨：本文件及各处脚本注释里的 v1.x（如「v1.16.2 修复」「v1.28.0 新增」）是**内部沿革标记**——
记录该处改动发生于哪次维护，不是脚本版本号。技能版本只守两处：SKILL.md frontmatter 的
`version` 与 `_meta/SKILLS_REGISTRY.json` 的 `version`；升版本只改这两处，脚本头历史标记不动。
"""

import os
import sys
import subprocess  # reading_coverage_summary：调 check_reading.py 取真实覆盖结论
import re  # _lb_re/find_span 第 2 级「仅容忍换行」正则、_norm_fast 全角替换、各扫描正则均依赖
import glob  # _load_corr_entries / collect_systematic_olds 扫描 corrections/*.json 用
import hashlib  # make_staging_dir：work 绝对路径取摘要（同名 work 不共用暂存区）
import shutil  # reset_staging_dir：暂存区整体重建
import tempfile  # make_staging_dir：暂存区落系统临时目录
import time  # reset_staging_dir：同步盘释放句柄有延迟，清理重试之间要等待
import bisect  # 清单抽取：按预建行起点把字符位置换算成行号（大书逐表 count("\n") 太慢）
from collections import defaultdict  # build_body0：systematic 同 old 多 new 的冲突归并

# ---- 解释器守卫（v1.30.0）：本模块被 import 即生效 ----
# 调用方（含 agent 平台）用哪个解释器唤起脚本不受技能控制，故把选择权收回脚本自身：
# EBOOK_PY 指向的 venv 存在且与当前解释器不一致时，execv 切换后重跑，依赖永远在
# venv 里找（杜绝「往托管解释器反复补装、升级后蒸发再装」的死循环）。
# 约束：调用方脚本须先 import 本模块、后 import 第三方库，否则切换前就已 ImportError。
from _interp_guard import ensure_interpreter  # noqa: E402

ensure_interpreter()


# ---- R6 性能修复（2026-09-08）：快速归一化 ----
# 归一化语义：全角 ASCII -> 半角；\u3000 保留为空格（占位语义）；其余空白一律删除。
# _WS_CHARS 是 CPython str.isspace() 的完整字符集；归一化时除 \u3000（保留为空格语义）外全部删除。
# 实现用正则两步（全 C 级）：全角区替换（稀疏回调）+ 空白删除。37 万字符 ~3ms
# （逐字符生成器 ~190ms；str.translate 的 dict 映射走慢路径 ~70ms，弃用）。
_WS_CHARS = "\t\n\r\v\f\x1c\x1d\x1e\x1f \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
_DEL_SET = frozenset(c for c in _WS_CHARS if c != "\u3000")  # 归一化时被删除的字符（命中后位置映射用）
_WS_RE = re.compile("[\t\n\r\v\f\x1c-\x1f \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f]+")
_FW_RE = re.compile("[\uff01-\uff5e]")


def _norm_fast(s):
    """快速归一化：全角 ASCII -> 半角；\\u3000 原样保留（占位语义 = 半角空格，两侧同函数故匹配一致）；其余 isspace 删除。
    匹配语义经随机 fuzz 验证：needle/hay 中 \\u3000 与半角空格的交叉场景，新旧实现的命中/失配
    判定完全相同。
    快路径：全角字符在 OCR 文本中极稀疏，无全角时跳过全角替换步（37 万字符 ~19ms -> ~10ms）。"""
    if _FW_RE.search(s):
        s = _FW_RE.sub(lambda m: chr(ord(m.group()) - 0xFEE0), s)
    return _WS_RE.sub("", s)


# ---- 行级比对归一（标题落前缀 / 注文行匹配共用同一把尺）----
# 与 _norm_fast 的分工：_norm_fast 保留 \u3000 以便位置映射回原文；此处要的是
# 「两句是不是同一句」的等价判定，空白全删（含全角空格），并去掉句末数字脚注号
# `(12)`——OCR 常把注号粘在句末，去与不去会让同一行判成两行。
# 01c_add_headings（标题）与 00g_mark_footnotes（注文）都用它：比对口径若各写一份，
# 改一处忘另一处就会出现「标题认得出、注文认不出」这类静默漂移。
_FN_MARK_RE = re.compile(r"\(\d+\)")
_ANY_WS_RE = re.compile(r"[\s\u3000]+")


def norm_line(s):
    """行级比对归一：删除全部空白（含全角空格）+ 删除句末数字脚注号 `(N)`。"""
    return _FN_MARK_RE.sub("", _ANY_WS_RE.sub("", s or ""))


# 「仅容忍换行」正则的进程内缓存（无上限）。
# find_span 第 2 级与 systematic 通改共用同一个模式构造（needle 去 \n\r 后逐字 re.escape、
# 字间插 [\n\r]*），此前每次都现编：re 模块的内建缓存仅 512 项，而本库 needle 种类
# （逐页补丁 + 通改合计近 2800 条）远超此数，命中率低、反复重编——实测 4029 次
# re.compile 占 apply_corrections_core 全程耗时约 32%。此处按模式串直接缓存，一次编译复用。
_LB_RE_CACHE = {}


def _lb_re(ns):
    """取（或新建）「ns 各字间允许任意 \\n/\\r」的正则。ns 须为已去 \\n\\r 的串。"""
    rx = _LB_RE_CACHE.get(ns)
    if rx is None:
        rx = re.compile("[\n\r]*".join(re.escape(ch) for ch in ns))
        _LB_RE_CACHE[ns] = rx
    return rx


def find_span(hay, needle):
    """返回 (start,end) 首个匹配 span。依次：精确 -> 容忍换行 -> 容忍空白/全角半角。
    容错匹配对 hay/needle 做「去空白 + 全角转半角」归一化后定位，再映射回原文位置，
    故原文本里的全角空格、半角/全角句号差异等 OCR 常见噪声不再导致补丁失配。
    （2026-09-08 R6 提速：匹配语义与提速前完全一致；第 2 级 C 级正则等价替代原
      O(n·m) 逐字符双循环，第 3 级归一化改 _norm_fast，位置映射仅在命中后执行。）
    """
    if not needle:
        return None
    # 1) 精确
    i = hay.find(needle)
    if i >= 0:
        return i, i + len(needle)
    # 2) 容忍换行（\n\r 在 hay/needle 中可有可无；正则逐字符 re.escape，无特殊语义）
    ns = needle.replace("\n", "").replace("\r", "")
    if ns:
        m = _lb_re(ns).search(hay)
        if m:
            return m.start(), m.end()
    # 3) 容忍空白/全角：归一化后匹配，再映射回原位置
    nh = _norm_fast(hay)
    nn = _norm_fast(needle)
    if not nn:
        return None
    p = nh.find(nn)
    if p < 0:
        return None
    keep = [oi for oi, ch in enumerate(hay) if ch not in _DEL_SET]  # 位置映射：第 i 个未删字符的原下标
    start = keep[p]
    end = keep[p + len(nn) - 1] + 1
    return start, end


def find_span_dual(raw_body, body0_body, old):
    """逐页补丁定位的单一判据：body0 优先、raw 兜底。

    §3.4 规定逐页 `old` 写 body0 形态；施加器同时兼容「通改前原文形态」的长锚——
    通改对逐页补丁声明区间让位后，该形态原样留存并被施加（见 apply_corrections
    的 per_phys 段注释）。只用一种基准会各漏一半：check_ledger 曾只认 body0，
    check_book / 05b 曾只认 raw。本函数把两种基准的优先级固定在一处：
    body0 命中判规范形态，raw 命中判让位形态，两者皆无才是真账/底本不一致。

    返回 (kind, span)：kind ∈ {"body0", "raw"}；皆无返回 (None, None)。
    """
    if not old:
        return None, None
    sp = find_span(body0_body or "", old)
    if sp is not None:
        return "body0", sp
    sp = find_span(raw_body or "", old)
    if sp is not None:
        return "raw", sp
    return None, None


def iter_spans(body, needle):
    """容忍匹配取 needle 在 body 中的**全部** span（与 find_span 同一匹配语义）。

    补丁施加的统一入口：systematic 通改、存疑标记、per-phys 逐处纠错都走这里，
    保证「同一错形在全书/全页各处一律按同一判据命中」，不再出现某一路径用裸
    str.replace（只在逐字相同时命中）而静默漏掉 OCR 硬换行切断的词
    （如「阗\\n闾」；2026-09-22 实测 345 条通改中 18 条各漏 1 处）。

    返回按位置升序的 (start, end) 列表；**调用方必须反向施加**，否则前段插入/替换
    会移动后段坐标。"""
    spans, pos = [], 0
    while True:
        sp = find_span(body[pos:], needle)
        if sp is None:
            return spans
        s, e = sp
        spans.append((pos + s, pos + e))
        pos += e


def compile_linebreak(old):
    """为 systematic 通改预编译「仅容忍换行」正则：old 各字之间允许插入任意 \\n/\\r。

    通改是**全局声明式改写**（作者按原文所见形态书写），故只容忍 OCR 硬换行这一种
    噪声；不并入 find_span 的"去空白/全角折半"归一——那会让「”,」与「”，」这类
    全半角规则互相命中，命中判定失去意义、残留自检也无从判定。
    预编译后逐页 search，避免 345 条 × N 页重复构造正则。"""
    return _lb_re(old.replace("\n", "").replace("\r", ""))


def build_body0(struct, active):
    """struct 施加全部 active systematic 通改 → body0（逐页补丁 old 的判定基准）。

    三处校验共用此单一实现（check_ledger 可落地性 / check_book 闸B 反向 /
    05b phys 归位）。与 apply_corrections 同口径：裸 sub，不做 yield 让位
    （那是施加侧行为，不影响「这条 old 在通改后正文里找不找得到」这个判断）。
    同 old 多 new 的冲突项不参与构造（取不到唯一形态，交给冲突项单独报）。
    """
    sys_map = defaultdict(set)
    for e in active:
        # 三处消费者的记录字段不全一致：check_ledger.load_entries 带 merge 键，
        # check_book.load_active_patches 默认只给核心键；一律用 .get 容错。
        if e.get("systematic") and e.get("old") and not e.get("merge"):
            sys_map[(e["old"], e.get("regex"))].add(e.get("new", ""))
    body = struct
    for (old, is_rx), news in sys_map.items():
        if len(news) != 1:
            continue
        new = next(iter(news))
        try:
            rx = re.compile(old) if is_rx else compile_linebreak(old)
            body = rx.sub((lambda m, n=new: m.expand(n)) if is_rx else new, body)
        except re.error:
            continue
    return body


def _idem_skip(body, s, e, old, new):
    """加字型通改幂等护栏（v1.34.3，任务E 后续）。

    当 new 是 old 的子串超集（头插 new=ins+old / 尾插 new=old+ins / 中间插 new=p+old+suf）
    时，new 内部本就含 old 子串；正文里**已是正确 new** 的位置（如「一个社会」之于
    old=个社会/new=一个社会）会被正则当成 old 命中并再替换一次，产出「一个一个社会」
    「《《唐会要》」「KKaraman」这类重复加字缺陷（2026-10-18 实测三本交付件因此被改坏）。

    本函数判定某次命中 [s,e] 是否已经处于正确 new 内部：new 中 old 的前导/后继恰为 ins，
    正文命中位置的前后也恰为 ins 时，说明该 old 已是正确 new 的一部分，施加只会重复加字，
    应跳过（幂等）。

    仅对字面型超串生效：正则型通改 new 含反向引用，判据不适用，调用方须传 not is_rx。
    删除型 new='' 或 old 非 new 子串（如「阗闾」→「闾」）一律返回 False（正常替换）。"""
    n, ln = len(old), len(new)
    if ln <= n:
        return False
    p = new.find(old)
    if p < 0:
        return False
    prefix, suffix = new[:p], new[p + n:]
    if prefix and (s < len(prefix) or body[s - len(prefix):s] != prefix):
        return False
    if suffix and (e + len(suffix) > len(body) or body[e:e + len(suffix)] != suffix):
        return False
    return True



def same_text(a, b):
    """两串在「仅去空白」意义下是否为同一段文字。

    用于识别"只归并 OCR 硬换行、不改变任何字"的补丁（如「伍\\n子胥」→「伍子胥」）。
    这类补丁**该施加**（被换行切断的词在 03 里连续可搜，03 是跨书检索保底层），
    但**不该插留痕**——留痕记的是「原书作 X」（§3.1），X 与 Y 逐字相同即为空壳
    （读数=改值），留在正文里只增噪声。（2026-09-22 实测 phys312 的「伍\\n子胥」三处）
    """
    return re.sub(r"[\s]+", "", a) == re.sub(r"[\s]+", "", b)


def miss_alarm(miss_count, threshold, log_rel="correction_miss_log.md"):
    """补丁未命中两级告警（B2，PDF/EPUB 共用）。

    返回 (warning_md, should_fail)：
    - miss_count > threshold 时，warning_md 是一段 ⚠️ 醒目块（插入 00 设闸审计报告、提示主控方必须处理）；
      should_fail=True（调用方应在写完所有交付件后 sys.exit(1)，除非 --no-fail 兜底）。
    - 否则返回空串 + False（静默通过）。

    设计：只做"软提示 + 非零退出"两件事，本身不写文件；落盘与退出由调用方统一负责，
    故 PDF 与 EPUB 两条路径行为一致、无漂移。
    """
    if miss_count > threshold:
        block = (
            f"\n> ⚠️ **补丁未命中 {miss_count} 处（>{threshold} 阈值），主控方必须处理！**\n"
            f"> 未命中的补丁未并入 03，引用前请先核对 `corrections/*.json` 与 `{log_rel}`；"
            f"修订补丁后重跑 assemble（幂等）即自动并入 03。\n"
        )
        return block, True
    return "", False


def classify_miss(miss_list):
    """P2 新-1：把 correction_miss_log 条目分四类，仅 hard 计入失败阈值（n_miss）。

    背景：旧 n_miss = 全部 miss 去掉「回退成功」，把良性类（无效 systematic 通改、
    冗余 per-phys、护栏拦截、重叠）一并计入失败阈值，导致本书 0 命中的无效通改 /
    已被通改代劳的冗余补丁也能把 assemble 顶到 rc=1，反而掩盖「全文未找到」这类真漏改。

    分类：
    - hard（真实内容风险 / 脏数据，应阻断）：'全文未找到' / 'phys N 不在全文中' /
      '脏值'(phys 脏值) / '正则非法'(systematic 正则坏) / '系统替换残留'(通改后仍命中=真残留)。
    - invalid_sys（无效 systematic 通改，本书 0 命中，建议清理 manifest，不阻断）：
      '系统替换未命中'。
    - redundant（冗余 per-phys，本书已正确，建议置 deleted，不阻断）：
      'old 全文未命中但 new 已存在'。
    - benign（护栏 / 重叠 / 回退成功，不计）：'systematic 通改被护栏拦截' /
      'old 过短' / '与更长补丁重叠' / '回退成功'。
    未知类别保守计 hard。
    """
    hard = redundant = invalid_sys = 0
    for m in miss_list:
        if "回退成功" in m:
            continue
        if "系统替换未命中" in m:
            invalid_sys += 1
        elif "old 全文未命中但 new 已存在" in m:
            redundant += 1
        elif ("全文未找到" in m or "不在全文中" in m or "脏值" in m
              or "正则非法" in m or "系统替换残留" in m):
            hard += 1
        elif ("old 过短" in m or "与更长补丁重叠" in m
              or "通改被护栏拦截" in m):
            continue
        else:
            hard += 1
    return hard, redundant, invalid_sys


# ============================================================
# B2 · clean_note（笔记清洗）—— 单一真相源
# ============================================================
# 2026-09-05 抽至此：此前 `clean_note` 在 pipeline_assemble.py 与 assemble_epub.py
# 各存一份**逐字相同**的副本（AST 比对相似度 1.000 / 19 行），属典型的双路径漂移源。
#
# 两份副本的差异（lite_assemble.py 的增强版，即"Bug10 修复"）已做成显式开关，
# 默认关闭 → PDF / EPUB 两条路径行为与抽取前**逐字节一致**（由基线对照单测锁死）：
#   strip_code_fences : 剥除 ```candidate``` / ```json``` 抽取块
#   strip_note_tails  : 剥除 `## 候选错处(candidate)` / `## 速查概念（…）` / 孤立 `summary:` 行
#

_CANDIDATE_FENCE_RE = re.compile(r"```(?:candidate|json)\s*\n.*?```", re.S)
_NOTE_TAIL_RES = (
    re.compile(r"\n?##\s*候选错处\s*\(?candidate\)?\s*\n+(?:\s*\n)*"),
    re.compile(r"\n?##\s*速查概念[^\n]*\n+[\s\S]*?(?=\n##|\Z)"),
    re.compile(r"^\s*summary:\s*.+\n?", re.M),
)


def clean_note(txt, fname=None, strip_code_fences=False, strip_note_tails=False):
    """笔记清洗：统一 `## N.` 标题层级，去首部体例说明与空行。

    strip_code_fences / strip_note_tails 见上方说明；默认全部关闭 = PDF/EPUB 既有行为。
    """
    if strip_code_fences:
        txt = _CANDIDATE_FENCE_RE.sub("", txt)
    if strip_note_tails:
        for _re in _NOTE_TAIL_RES:
            txt = _re.sub("", txt)
    lines = txt.splitlines()
    out, i = [], 0
    if lines and re.match(r"^#\s+\d+\.\s", lines[0]):
        num = re.match(r"^#\s+(\d+)\.", lines[0]).group(1)
        if any(re.match(r"^##\s+" + num + r"\.\s", l) for l in lines[1:]):
            i = 1
        else:
            lines[0] = "## " + lines[0][2:].strip(); i = 0
    elif lines and re.match(r"^#\s", lines[0]):
        i = 1
    while i < len(lines) and lines[i].lstrip().startswith(">"): i += 1
    while i < len(lines) and not lines[i].strip(): i += 1
    body = lines[i:]
    for l in body:
        m = re.match(r"^#\s+(\d+)\.\s", l)
        if m: l = "## " + l[2:].strip()
        out.append(l)
    return "\n".join(out)


# ============================================================
# B3 · strip_leaked_headers（漏剥页眉清理）—— 单一真相源
# ============================================================
# 2026-09-05 抽至此：此前 pipeline_assemble.py 与 assemble_epub.py 各存一份
# （相似度 0.906，仅差锚正则是否含 `book=`）。锚正则参数化后两路径共用一份。

_HDR_RE = re.compile(r"^\s*第[一二三四五六七八九十百千0-9]+[章节目编部卷篇]")

ANCHOR_RE_EPUB = re.compile(r"<<<PAGE phys=\d+ book=[^>]*>>>\n(.*?)(?=\n<<<PAGE|\Z)", re.S)


def strip_leaked_headers(fulltext, anchor_re=None):
    """对每页：若首行命中『第X章/节/编…』模式则整行剥除（运行书眉，非正文）。

    anchor_re 缺省用 PDF/EPUB 的 `phys=\\d+ book=...` 锚；调用方若用无 `book` 字段的
    裸 `phys=\\d+` 锚，显式传入。返回 (文本, 剥除数)。

    两条护栏（2026-09-08 R1 修复）：
      1. 锚块之间的文本与首锚前/末锚后的残余一律拼回——此前 finditer 只拼接锚块，
         首锚之前的内容、任何不被锚正则匹配的文本会被静默丢弃（数据丢失）。
      2. 频率判定：同一首行在全文锚块中出现 ≥2 次才剥——运行书眉逐页重复，
         章首真标题（如「第一章 绪论」）只出现一次，必须保留。
    """
    from collections import Counter
    rx = anchor_re or ANCHOR_RE_EPUB
    matches = list(rx.finditer(fulltext))
    first_cnt = Counter()
    for m in matches:
        lines = m.group(1).split("\n")
        if lines:
            first_cnt[lines[0]] += 1
    seen_first = set()
    out = []
    n = 0
    last_end = 0
    for m in matches:
        if m.start() > last_end:
            out.append(fulltext[last_end:m.start()])  # 锚间未匹配文本，不得丢弃
        head = m.group(0).split("\n", 1)[0]
        body = m.group(1)
        lines = body.split("\n")
        if lines and _HDR_RE.match(lines[0]) and first_cnt[lines[0]] >= 2:
            if lines[0] in seen_first:
                # 该首行已出现过且全文高频 → 运行书眉，剥除
                n += 1
                lines = lines[1:]
                body = "\n".join(lines)
            else:
                # 首次出现保留：章首真标题必先于其同文本书眉出现（宁留勿删）
                seen_first.add(lines[0])
        out.append(head + "\n" + body)
        last_end = m.end()
    if last_end < len(fulltext):
        out.append(fulltext[last_end:])  # 末锚之后的残余文本
    return "\n".join(out), n


# ============================================================
# R5 · apply_corrections 核心（补丁施加）—— 单一真相源（2026-09-08 第 3 批）
# ============================================================
# 此前 pipeline_assemble.py（PDF）与 assemble_epub.py（EPUB）各存一份 ~130 行近似重复
# 实现，仅在块结构（b[2] vs b[3]）与返回元组形状上有差——最核心、最易出 bug 的逻辑反而
# 没进单一真相源，违背本文件头「勿双路径漂移」的自家纪律（审查报告 R5）。
#
# 分工：
#   - 本核心：补丁加载（BOM/JSONL 容错 + 损坏即整体终止）、systematic 冲突检测与通改、
#     🟡10 单字通改护栏、逐页 per-phys 施加（C2 同页重叠消解 + 全局回退留痕）、跨页合并。
#     就地修改 blocks[i][3]（body）。
#   - 各脚本薄壳 apply_corrections：锚解析（正则不同：PDF book=任意串无 title、EPUB
#     PAGE/SEC 双锚 title 可选）+ 回写序列化 + 保持各自历史返回元组（黄金值契约）。

import json as _json
import os as _os
import sys as _sys

_TRACE_DEL = f"〔原书OCR衍\"{{old}}\"，删〕"      # R3 规范文案（删除型），f-string 用 .format 展开
# 替换型（2026-09-26 随 §3.1 改号）：记号由「原书OCR作"X"，据义应为"Y"」改为「原书作「X」」——
# 「原书」与「OCR」是两个不同的层（§3.1），留在正文的记号指向底本层，故不写「OCR」；
# 改后的字由正文承载，记号只记「原书作 X」，两者合起来即完整的改前/改后。
# 存量件仍是旧式记号，一切剥除/计数必须兼容两式（见 count_traces / assemble 的 TRACE_RE）。
_TRACE_SUB = f"〔原书作「{{old}}」〕"

# 留痕定界符转写表（2026-09-22 立）。留痕的定界符就是 `〔…〕`，而它引述的原文字串**本身可能
# 含 `〔`/`〕`**——古籍题注（`〔汉〕班固`、`〔晋〕常璩`）最常见。两者同形时，下游任何
# `〔[^〕]*〕` 式剥除（canon 比对 / C1 留痕计数 / 引文逐字率核验）会**匹配到内层、只剥内层、
# 留下外层残壳**。故生成留痕时把引述文本里的 `〔`/`〕` 转写为 `⟦`/`⟧`（Unicode 数学括号，
# 形近、不与本技能任何标记冲突），使留痕定界唯一、下游可正确剥除。
_TRACE_LB_TRANS = str.maketrans({"〔": "⟦", "〕": "⟧"})


def esc_trace_text(s):
    """转写留痕引述文本里的 `〔`/`〕` → `⟦`/`⟧`（防与留痕定界符同形，见上方说明）。"""
    return s.translate(_TRACE_LB_TRANS)


def trace_balance(fulltext):
    """留痕定界自检（软告警，不阻断）。返回 `(n_nested, n_unbalanced, samples)`。

    - **n_nested**：某处 `〔` 与其**最近** `〕` 之间还夹着另一个 `〔` —— 定界被内层括号破坏，
      即引述文本里的括号未转写（本应经 `esc_trace_text` 处理）。下游 `〔[^〕]*〕` 在此处必剥错。
    - **n_unbalanced**：全文 `〔` 与 `〕` 计数不等（留痕与正文夹注各自应成对；不等须查明来路）。
    - **samples**：前 5 处嵌套样例（截取 ±20 字，换行以 `⏎` 显示），供人工定位。

    正文夹注 `〔夹注〕` 成对出现、内层无 `〔`，不触发误报；古籍夹注本身嵌套（`〔甲〔乙〕〕`）
    极罕见，若出现按样例人工确认即可。
    """
    n_nested, samples = 0, []
    for m in re.finditer("〔", fulltext):
        s = m.start()
        e = fulltext.find("〕", s + 1)
        if e < 0:
            continue
        if "〔" in fulltext[s + 1:e]:
            n_nested += 1
            if len(samples) < 5:
                samples.append(fulltext[max(0, s - 20):e + 20].replace("\n", "⏎"))
    n_unbalanced = len(re.findall("〔", fulltext)) - len(re.findall("〕", fulltext))
    return n_nested, n_unbalanced, samples


def count_traces(fulltext):
    """C1 审计单一真相源：统计 03 全文中的留痕处数（P0 #1 / #24 横切收敛，2026-09-12）。

    三族留痕全部计入：替换型〔原书作…〕、删除型〔原书OCR衍…〕、跨页合并〔跨页合并…〕。
    **替换型兼容新旧两式记号**（2026-09-26 §3.1 改号）：现行写法是「原书作「X」」，
    存量交付件里仍是旧式「原书OCR作"X"，据义应为"Y"」；两式互不重叠（「原书OCR作」不含
    「原书作」），故分别计数相加——只认新式会让存量件上的留痕全部漏计，C1 误报静默改动。
    此前 pipeline_assemble.py:173 与 assemble_epub.py:197 各内联一份只数「原书OCR作 + 跨页合并」
    的公式，漏掉删除型一族——于是每处**合法的** OCR 衍字删除（SKILL.md §3 明文支持的做法）
    都会被 C1 误报「疑似未留痕的静默改动」（假阳）。抽到此处后，两条路径与 golden 共用同一口径。
    """
    return (fulltext.count("原书OCR作")
            + fulltext.count("原书作")
            + fulltext.count("原书OCR衍")
            + fulltext.count("〔跨页合并"))


# ---------- clean-03：剥纠错留痕（v1.14.0 单一真相源）----------
# 03 干净正文 / verifier 残留回放 / 05 台账 共用。只剥四类「纠错留痕」，绝不剥 legit 〔汉〕班固 / 〔注〕。
_TRACE_STRIP_RE = re.compile(r"〔原书(?:OCR)?作[^〕]*〕|〔原书OCR衍[^〕]*〕|〔跨页合并[^〕]*〕|〔存疑：[^〕]*〕")
_TONGGAI_LINE_RE = re.compile(r"^\s*(?:##\s*通改清单|>\s*\*\*通改清单)")


def _page_blocks(text):
    """按 <<<PAGE phys=N ...>>> 锚把正文切成 phys(int) -> 页块文本。无锚/锚异常返回空 dict。"""
    blocks = {}
    pat = re.compile(r"<<<PAGE\s+phys=(\d+)[^>]*>>>")
    ms = list(pat.finditer(text))
    for i, m in enumerate(ms):
        try:
            ph = int(m.group(1))
        except ValueError:
            continue
        start = m.end()
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        blocks[ph] = text[start:end]
    return blocks


def cn2int(s):
    """中文数字 → int，全库唯一实现。

    「三万」30000，「三万五千」35000，「两万余人」20000，「十余万」100000，「二十五」25。
    支持到「万/亿」分段；「一万五」这类口语省略式不支持（军史正文极少见，如遇按 10005 计）。

    为什么放在这里而不是各脚本各写一份：章号解析（`_argue.extract_claims`）与数值核查
    （`check_numbers`）都要它。此前两份实现分家，且 `_argue` 那份遇到「万」直接返回 0
    （万不在数字表里，被当作未知字跳过），属**静默错值**——不会报错，只会把「三万」算成 3。
    """
    if not s:
        return 0
    digits = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    mults = {"十": 10, "百": 100, "千": 1000}
    secs = {"万": 10000, "亿": 100000000}
    total = section = num = 0
    for ch in s:
        if ch in digits:
            num = digits[ch]
        elif ch in mults:
            section += (num or 1) * mults[ch]
            num = 0
        elif ch in secs:
            section = (section + num) * secs[ch]
            total += section
            section = num = 0
        # 余/多 等约数词直接跳过
    return total + section + num


def cn_num(n):
    """整数转中文数字（1–99），供交付件的节号使用。

    02 的节号此前两路径各写一套：PDF 用 `## 三、`（中文）、三轨部分又用 `## 3、`（阿拉伯），
    EPUB 用 `## 3.`（阿拉伯加点）。同一份交付件里三种体例，读者翻到「3、」会疑心少了一节。
    统一到「中文数字 + 顿号」，与「一、二、」一致。超过 99 节的书不存在，越界原样返回数字。
    """
    if not isinstance(n, int) or n < 1 or n > 99:
        return str(n)
    digits = "零一二三四五六七八九"
    if n < 10:
        return digits[n]
    tens, ones = divmod(n, 10)
    head = "" if tens == 1 else digits[tens]
    return head + "十" + (digits[ones] if ones else "")


def page_blocks_by_book(text):
    """按页锚切成「原书印页号(str) -> 页块文本」，无印页的书退回 phys。

    为什么另立一个（与 `_page_blocks` 并存，属有意分叉）：笔记的引用锚写的是
    `（原书页 M）`——即 book，不是 phys。论点—证据表要按笔记的锚回查原文，
    用 phys 作键会整列定位失败（offset≠0 的书全部落空）。
    两者解析的是**同一锚格式**：改锚写法必须两处同改（见 `_meta/SKILL_DEPENDENCY.md`
    的 ebook 契约表，`check_drift.py` 的 D 系列看守）。
    """
    blocks = {}
    pat = re.compile(r"<<<PAGE\s+phys=(\d+)(?:\s+book=(\d+))?[^>]*>>>")
    ms = list(pat.finditer(text))
    for i, m in enumerate(ms):
        key = m.group(2) or m.group(1)
        start = m.end()
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        blocks[key] = text[start:end]
    return blocks


# 形近字裸串集合（防纠错造错）：单字 old 落在此集且补丁无 context 字段 → 标注"无上下文形近互换"供人工复核。
# 两路径（OCR/EPUB）共用，单一真相源。
_FORM_NEAR_SET = set(
    "己已曰日刺剌人入末未木术瓜爪祗祇戊戌戍肓盲享亨叚假赢嬴拆折准淮崇祟瞻赡"
    "坼柝汨汩菅管刺剌孛悖"
)


_BODY_ANCHOR_RE = re.compile(r"<<<(?:PAGE\s+phys=\d+|SEC\s+idx=\d+)")


def _body_of(text):
    """取 03 正文区（首个真锚之后）。

    03 头部（书名/来源/作者/出版/类型/规模/页码体系/锚点/本文件性质 等说明行）是
    **技能脚手架**，用简体模板 + `book_meta` 字段值拼成，不是书的内容；正文才是底本转录。
    把头部纳入残留判定，繁体书的 systematic 简→繁通改必然把「模板本就用简体」逐条
    判成「书里还留着错字」（2026-10-21 实测：575 页繁体书假残留 28 处、正文 0 处）。

    边界必须用 `phys=(\\d+)` / `idx=(\\d+)` 定界，**不能写 `text.index('<<<PAGE')`**——
    头部「锚点」说明行本身就含 `<<<PAGE phys=N book=M>>>` 字样（N 不是数字，不匹配
    `\\d+`），用 index 会切在头部中间。

    无真锚（锚缺失、传入的是片段）时**回退全文**：宁可误报，不可 fail-open 成全判无残留。
    """
    m = _BODY_ANCHOR_RE.search(text)
    return text[m.start():] if m else text


def is_residual_full(clean_text, old, new=""):
    """N5（2026-10-04 审查）：残留判定的唯一权威口径（正文区）。

    增字型补丁先剔 new 再判 old；systematic/全局补丁（无具体 phys）也查全正文。
    emit_apply_report（apply 报告）与 check_book 闸B 共用，杜绝口径分叉
    （旧版 apply_report 只查"声明 phys 页块"，phys 错位时误判"已应用"，真残留被洗成通过）。

    2026-10-21（v2.1.3）：判定域由「全文」收窄为「正文区」（`_body_of`）。只排除 03
    头部脚手架，不影响 N5 要防的那类漏判——边界是**结构性锚点**，不依赖台账自述页号，
    故 phys 写错时补丁落在别处仍会被扫到。

    2026-10-24（v2.3.1）：**old == new 永不算残留**。这类记录不产生任何改动（典型：
    type=存疑「拿不准、只登记不改」），书里留着 old 是天经地义，没有「改而未净」
    可言。旧口径把 54 条存疑登记全判成正向残留、闸B 假阻断（《中国的历史脉动》
    实测 55 处阻断里 54 处是此类），apply_report 同口径误报「残留 54 处」。
    空转记录另由 check_ledger ⑤ 形态学报告（不阻断）提示「该不该删」，两处分工：
    那边问账目卫生，这边问「书里还有没有没改完的错」。"""
    body = _body_of(clean_text)
    if old == new:
        return False
    if new and old != new:
        return old in body.replace(new, "\x00")
    return old in body


def regex_subn(old, new, text):
    """正则型补丁的统一施加口径：返回 (施加结果, 命中数, 正则是否可编译)。

    `old` 是正则原文、`new` 可含 `\\1` 反向引用。应用报告、04 台账的命中计数与
    闸B 正向的残留判定共用此处，与施加器的 `re.sub` 同语义，避免各自分叉。
    正则不可编译时不静默跳过：命中数记 0、调用方按「底本 0 命中」显式列出。
    """
    try:
        out, n = re.subn(old, new, text)
        return out, n, True
    except re.error:
        return text, 0, False


def is_residual_regex(clean_text, old, new=""):
    """正则型补丁的残留判据：再施加一次是否还会改变正文区（幂等）。

    不能用「正文仍匹配 old」判残留——正则型通改的 `new` 常仍落在 `old` 的匹配集里
    （如 `[○〇](?=年)` → `〇`），改净后照样匹配。判定域与 is_residual_full 同为 `_body_of`。
    """
    body = _body_of(clean_text)
    after, _, ok = regex_subn(old, new, body)
    return ok and after != body


def emit_apply_report(work, out, meta_path, pending):
    """组装应用报告：遍历 active 补丁，分类 已应用 / 底本0命中 / 残留 / 空转登记，列 存疑待核，标注形近裸串。

    禁止静默跳过：未命中/残留/存疑均显式列出明细。写 work/apply_report.md，返回 (summary, bad, residual_n)。

    两路径统一（v1.18.1 改造13）：被 pipeline_assemble（OCR/PDF 路径）与 assemble_epub（EPUB 路径）
    共用，单一真相源。两条路径的 03 都以 `<<<PAGE phys=N ...>>>` 锚切页（EPUB 的 phys＝SEC idx），
    故 `_page_blocks` 页块定域对两路径都生效；增字型补丁先剔 new 再判 old（A+C 修正，与 check_book 闸B 同口径）
    亦两路径通用。先前 EPUB 版漏这两项修正，导致 EPUB 书整篇扫 old 易把目录页/重复短语合法同串
    误报残留——统一后消除，且日后两条路径不再漂移。

    active 记录一律取 `load_active_patches(work, include_raw=True)`：记录源是
    corrections/*.json，regex/systematic 等决定施加方式的字段只在那里；patch_manifest
    是派生件，只管 deleted 墓碑与稳定 id。正则型的命中用 `re.subn` 计、残留按
    幂等判据 `is_residual_regex`，与 check_book 闸B 正向及 04 §三 同口径。"""
    active = load_active_patches(work, include_raw=True)
    cands = sorted(glob.glob(os.path.join(out, "*03_*.md")))
    clean = read_text_cn(cands[0]) if cands else ""
    # v1.18.4（东晋门阀政治数据修复实测发现）：残留判定前剥纠错留痕——替换型〔原书作「old」〕/
    # 删除型〔原书OCR衍"old"〕记号内**合法保留 old**，不剥则台账已生效的补丁被误报残留
    # （check_book 闸B 早已剥留痕，apply_report 漏了这步 → "apply_report 报 4 残留 / 闸B PASS" 打架）。
    # 剥后判定与 check_book 闸B 完全同口径；struct（改前底本）本就无留痕，不剥。
    clean_check = strip_correction_traces(clean) if clean else clean
    struct_p = os.path.join(work, "fulltext_struct.txt")
    struct = read_text_cn(struct_p) if os.path.isfile(struct_p) else ""
    applied, zero_hit, residual, formnear, idle = [], [], [], [], []
    blocks = _page_blocks(clean_check)
    for p in active:
        old = p["old"]
        if not old:
            continue
        new = p.get("new", "")
        is_regex = bool(p.get("regex"))
        rx_ok = True
        # 命中按施加口径计：字面型数 old 在底本的出现，正则型用 re.subn 的命中数。
        # 正则原文当字面串数必然 0 命中，会把整本通改写成「疑似废补丁」。
        if is_regex:
            _, n_hit, rx_ok = regex_subn(old, new, struct)
            in_struct = rx_ok and n_hit > 0
        else:
            in_struct = struct.count(old) > 0
        if old == new:
            # v2.3.1：空转记录（old==new，不产生任何改动；典型 type=存疑「拿不准、
            # 只登记不改」）单列一档——不算「已应用」（old 仍在 03，标签名不符），
            # 不算「残留」（is_residual_full 同口径已赦），也不静默跳过。
            idle.append(f"{old}（来源 {p.get('source','')}，phys {p.get('phys','')}）")
            continue
        phys = p.get("phys")
        # 逐页补丁声明页块（仅诊断用）：phys 越界时回退全文避免 NoneType.replace 崩溃。
        scope = blocks.get(int(phys)) if (phys not in (None, "") and str(phys).isdigit()) else clean_check
        if scope is None:
            scope = clean_check  # phys 越界时回退全文，避免 NoneType.replace 崩溃
        # 权威残留扫整个正文区（不按声明页块定域，phys 错位时仍报得出来），与 check_book
        # 闸B 共用单一实现；判定基准是剥留痕后的 clean_check（留痕内 old 合法保留）。
        # 字面型走 is_residual_full（增字型先剔 new）；正则型走幂等判据 is_residual_regex——
        # 正则型 new 常含 \1，字面剔 new 与「正文是否仍匹配 old」都不成立。
        # res_page 仅诊断：同一判据落在声明页块内是否仍报，用来区分 phys 错位。
        if is_regex:
            res = is_residual_regex(clean_check, old, new)
            res_page = is_residual_regex(scope, old, new)
        else:
            res = is_residual_full(clean_check, old, new)
            if new and old != new:
                res_page = old in scope.replace(new, "\x00")
            else:
                res_page = old in scope
        if res:
            _qual = "【phys错位·全文仍见，真残留】" if not res_page else "【声明页内残留】"
            residual.append(f"{old}→{new}（来源 {p.get('source','')}，phys {p.get('phys','')}）{_qual}")
        elif in_struct:
            applied.append(f"{old}→{new}（phys {p.get('phys','')}）")
        else:
            why = "正则无法编译" if (is_regex and not rx_ok) else "底本0命中，疑似补丁/底本错位"
            zero_hit.append(f"{old}→{new}（来源 {p.get('source','')}，{why}）")
        if len(old.strip()) == 1 and old.strip() in _FORM_NEAR_SET and not p.get("context"):
            formnear.append(f"{old}→{p.get('new','')}（phys {p.get('phys','')}，无上下文形近互换，须人工复核）")
    L = ["# 组装应用报告（assemble apply-report · Stage 4「assemble 应用报告规范」）", "",
         f"> 书名：{read_json_cn(meta_path).get('book','') if os.path.isfile(meta_path) else ''}；assemble 后、交付前生成。", "",
         f"- 已应用（底本有命中且 03 干净正文已无残留）：{len(applied)} 处",
         f"- 底本 0 命中（底本无命中，疑似补丁/底本错位或正则无法编译）：{len(zero_hit)} 处",
         f"- ⚠️ 残留（03 干净正文按该补丁判仍有未改净处）：{len(residual)} 处",
         f"- 空转登记（old==new，不产生改动，多为存疑登记）：{len(idle)} 处",
         f"- 存疑待核（补丁冲突，同一原文多候选）：{len(pending)} 处",
         f"- 形近字裸串无上下文（须人工复核，防纠错造错）：{len(formnear)} 处", ""]
    if zero_hit:
        L += ["## 底本 0 命中明细（禁止静默跳过，须人工核实）"] + [f"- {x}" for x in zero_hit] + [""]
    if residual:
        L += ["## 残留明细（须补充纠错 + 重跑 assemble；由 check_book 闸B 判处置，不整本重算）"] + [f"- {x}" for x in residual] + [""]
    if idle:
        L += ["## 空转登记明细（old==new，不产生改动；type=存疑 的「只登记不改」属正常，"
              "其余由 check_ledger ⑤ 形态学提示是否该标 deleted）"] + [f"- {x}" for x in idle] + [""]
    if pending:
        L += ["## 存疑待核明细（补丁冲突，须人工选边）"] + [f"- 原文「{o}」候选：{c}" for o, c in pending] + [""]
    if formnear:
        L += ["## 形近字裸串无上下文明细（防纠错造错，须人工复核）"] + [f"- {x}" for x in formnear] + [""]
    safe_write(os.path.join(work, "apply_report.md"), "\n".join(L))
    summary = (f"已应用 {len(applied)} / 底本0命中 {len(zero_hit)} / 残留 {len(residual)}"
               f" / 空转 {len(idle)} / 存疑 {len(pending)} / 形近裸串 {len(formnear)}"
               f"（详见 work/apply_report.md）")
    return summary, (len(residual) > 0 or len(zero_hit) > 0), len(residual)


def strip_correction_traces(text, *, strip_tonggai_lines=False):
    """剥除 03 里的纠错留痕记号，得干净可引用正文（v1.14.0：03 不留〔〕留痕，改错记录见 04_改错留痕.md）。

    traces=True（默认）：剥四类纠错留痕（替换型〔原书作「X」〕/ 删除型〔原书OCR衍…〕/
    跨页合并〔跨页合并…〕/ 存疑〔存疑：…〕）。
    strip_tonggai_lines=True：额外剔除头部「通改清单」**整块**（标题行 + 所有 `> - 「X」→「Y」`
    内容行，兼容存量旧 03）。v1.14.0 P0-2 修复：原行级正则只删标题行、内容行中的 old 被
    verifier 误报为残留；改为块级删除——从标题行起连续删 `> ` 前缀行，遇非 `> ` 行或空行止。
    与 pre_delivery_verifier.clean_03_body 共用本函数，杜绝多处漂移。"""
    text = _TRACE_STRIP_RE.sub("", text)
    if strip_tonggai_lines:
        lines = text.split("\n")
        out = []
        in_block = False
        for line in lines:
            if _TONGGAI_LINE_RE.match(line):
                in_block = True
                continue  # 跳过通改清单标题行
            if in_block:
                stripped = line.lstrip()
                # 通改清单内容行以 > 开头（含 > - 「...」→... 和空的 > 行）；
                # 遇非 > 行或空行则块结束，该行保留。
                if stripped and not stripped.startswith(">"):
                    in_block = False
                    out.append(line)
                # 否则跳过（内容行 / 块内空行）
                continue
            out.append(line)
        text = "\n".join(out)
    return text


_BACKUP_ROOT = None


def set_backup_root(path):
    """设定备份根目录（两条 assemble 路径启动时设为该书的 work 目录）。

    备份落点必须与交付目录分离：交付目录只应含五件（00–04），`.bak` 与五件并列
    会让「五件齐出」无法一眼核验，且幂等重跑会持续堆积旧件。未设定时退化为
    目标同级的 `_bak/` 子目录——同样不与交付件并列。
    """
    global _BACKUP_ROOT
    _BACKUP_ROOT = path


def backup_target(path, suffix="bak"):
    """计算备份落点并按需建目录：优先 `_BACKUP_ROOT`，否则目标同级 `_bak/` 子目录。"""
    import time

    ts = time.strftime("%Y%m%d-%H%M%S")
    base = _os.path.basename(path)
    d = _BACKUP_ROOT if _BACKUP_ROOT else _os.path.join(_os.path.dirname(path) or ".", "_bak")
    _os.makedirs(d, exist_ok=True)
    cand = _os.path.join(d, "%s.%s.%s" % (base, ts, suffix))
    i = 1
    while _os.path.exists(cand):
        cand = _os.path.join(d, "%s.%s.%s.%d" % (base, ts, suffix, i))
        i += 1
    return cand


def backup_before_embed(md_path, suffix):
    """embed 脚本（06/06b/06c/07c）写 md 前的统一备份，返回备份路径。

    落点优先级：`EBOOK_BAK_DIR` 环境变量 > `<md 同级>/_bak`（末选会落在交付目录内，
    故显式告警并给出改法——交付目录只应含五件）。四家 embed 脚本共用此单一真相源，
    改备份策略只改此一处（2026-10-20 收敛：原为四份逐字重复的内联块）。
    """
    if os.environ.get("EBOOK_BAK_DIR"):
        set_backup_root(os.environ["EBOOK_BAK_DIR"])
    else:
        set_backup_root(os.path.join(os.path.dirname(os.path.abspath(md_path)), "_bak"))
        print("   ⚠️ 未设 EBOOK_BAK_DIR：备份将落 <md 同级>/_bak/（交付目录内）。"
              "建议先 export EBOOK_BAK_DIR=<work>/_bak，保持交付目录只含五件。")
    bak = backup_target(md_path, suffix=suffix)  # 每次 apply 前时间戳快照，避免覆盖旧备份
    shutil.copy2(md_path, bak)
    print("  备份 ->", bak)
    return bak


def make_staging_dir(work_dir):
    """交付暂存区落点（拒交付零残留用；PDF / EPUB 两路径的唯一真相源）。

    落**系统临时目录**而不用 `work/_out_staging`：work 常在 OneDrive / 同步盘内，暂存区
    每次 assemble 都要整体删除重建，同步客户端会瞬时锁定正在分发的文件，在 work 内清理
    会抛 `PermissionError` / `OSError` 而中断交付（2026-10-12 实测）。

    目录名 = `basename(work)` + work 绝对路径摘要：只用 basename 时，两本同名 work
    （不同父路径）会共用同一暂存区，并发跑或残留会互相混淆。
    """
    absdir = os.path.abspath(work_dir)
    digest = hashlib.md5(absdir.encode("utf-8")).hexdigest()[:10]
    return os.path.join(tempfile.gettempdir(),
                        "eps_out_staging_%s_%s" % (os.path.basename(absdir), digest))


def reset_staging_dir(work_dir, retries=10, wait=2):
    """清空并重建暂存区，返回其路径。

    同步盘释放文件句柄有延迟，故删除失败先重试（默认 10 次 × 2 秒）再放弃——直接
    `rmtree` 一次失败就会中断交付，而定稿前的半成品是可以整份丢弃的。
    """
    staging = make_staging_dir(work_dir)
    if os.path.isdir(staging):
        for _ in range(retries):
            try:
                shutil.rmtree(staging)
                break
            except (PermissionError, OSError):
                time.sleep(wait)
        else:
            raise RuntimeError("暂存区清理失败（疑似同步盘文件锁定）：%s" % staging)
    os.makedirs(staging, exist_ok=True)
    return staging


def safe_write(path, text, *, backup=True, encoding="utf-8"):
    """交付件落盘单一入口：覆盖保护 + 原子写。

    原写法 `open(path, "w", newline="\n").write(text)` 有两个问题：
      ① --out 写错或复用目录 → 五件套被**静默覆盖**，无确认、无备份（OneDrive 同步后双机扩散）；
      ② 非原子 —— 写一半崩溃或 OneDrive 抢同步会留下半截文件。
    现行为：
      - 目标已存在**且内容不同**才备份（幂等重跑内容相同 → 不产生垃圾备份）；
      - 备份落点由 `backup_target()` 决定，**绝不落在交付件同级目录**；
      - 先写同目录 .tmp 再 os.replace 原子替换。
    """
    d = _os.path.dirname(path)
    if d:
        _os.makedirs(d, exist_ok=True)
    if backup and _os.path.exists(path):
        try:
            with open(path, encoding=encoding) as f:
                old = f.read()
        except Exception:
            old = None
        if old is not None and old != text:
            import shutil as _shutil

            bak = backup_target(path)
            _shutil.move(path, bak)
            print("  [覆盖保护] %s 已存在且内容不同 → 旧件备份至 %s" % (_os.path.basename(path), bak))
    tmp = f"{path}.tmp"
    # newline="\n"：**禁止平台自动翻译**。Windows 下 newline=None 会把 \n 写成 \r\n，
    # 这是交付件 CRLF 的系统性来源。全库交付文本统一 LF。
    with open(tmp, "w", encoding=encoding, newline="\n") as f:
        f.write(text)
    _os.replace(tmp, path)


def read_text_cn(path, *, encoding="utf-8-sig"):
    """文本读取单一入口：统一 `utf-8-sig` 容错（#24 横切收敛，2026-09-13）。

    🟡8 的 `utf-8-sig` 当初只修了「两个 assemble 的 struct 读取 + _common 的 corrections」，
    漏掉 3 处：meta 读取、raw/page_index 读取、pipeline_split 的 struct 读取——
    用户用 Excel/记事本另存过的 meta 带 BOM 时，`json.load` 或锚解析照样炸。
    统一走本函数后，新增读取点不会再漏（纪律：本技能内读文本一律用它，不要裸 open）。
    """
    with open(path, encoding=encoding) as f:
        return f.read()


def read_json_cn(path, *, encoding="utf-8-sig"):
    """JSON 读取单一入口（#24 横切收敛）：与 read_text_cn 同一套 BOM 容错口径。"""
    import json as _j
    with open(path, encoding=encoding) as f:
        return _j.load(f)


def esc_cell(v):
    """表格单元格转义单一入口（#24 横切收敛，2026-09-13）。

    原 `_esc_cell` 只在 `pipeline_assemble.py:115` 存在，`assemble_epub` 的**全部
    00/02 表格裸插值**——章名/候选串里含 `|` 会直接撑破 Markdown 表格列为多列，
    含换行会把表格截断，且两条路径产物格式漂移（#24「部分铺开」实例之一）。
    相对原 `_esc_cell` 增加换行归整（换行同样是撑破表格的直接原因）。
    """
    return (str(v).replace("|", "\\|")
            .replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>"))


def check_anchors(struct, fulltext_clean, *, total_phys=None, exit_code=2):
    """R4 锚点硬闸单一入口（#24 横切收敛，2026-09-13）。

    原实现只在 `assemble_epub.py:189-194`（EPUB 侧）有，PDF 侧**完全缺失**——
    struct 为空 / 锚格式异常 / 误喂他路径产物时，PDF 路径照常产出空或半截的 03，
    且**无任何告警**（§6.1 列明的失败模式在 PDF 路径静默发生）。

    四条断言，前两条测「有没有丢」，后两条测「丢在哪」：
      A. 03 锚数为 0 —— struct 空 / 锚格式异常 / 喂错产物。
      B. 03 锚 < struct 锚 —— 不被 ANCHOR_RE 识别的锚，其页块正文根本不进 03（整页消失）。
      C. 03 页块数 < 03 锚数 —— 同一 phys 出现两次，`_page_blocks` 是 dict，后一块覆盖前一块，
         前一块正文静默消失。B 查不出来（锚数没少），只有按 phys 归一后才会暴露。
      D. 传入 total_phys 且 03 锚 != total_phys —— struct 自身就缺页。此时 anchor == struct_anchors，
         B 照样通过，只有与 meta 声明的总页数对账才能发现。
    C/D 是恒真性质：不依赖书型、无需人判、没有误报空间，故与 A/B 同为硬闸，
    不另开一道「形态闸」（新增要人裁决的闸会把注意力从书转到闸上，§6.1）。

    在写任何交付件之前调用；异常时 `SystemExit(exit_code)`，调用方无需再判。
    返回 `(struct_anchors, anchor)` 供调用方做统计与报告。
    """
    struct_anchors = len(re.findall(r"<<<(?:PAGE|SEC)", struct))
    anchor = fulltext_clean.count("<<<PAGE")
    if anchor == 0:
        print("❌ 致命：fulltext_clean 中锚点数为 0 —— fulltext_struct.txt 可能不含本脚本可识别的锚行"
              "（struct 为空？锚格式异常？误把其他路径产物喂给了本脚本？）。终止，不产出任何交付件。")
        raise SystemExit(exit_code)
    if anchor < struct_anchors:
        # 未被 ANCHOR_RE 识别的锚，其页块正文**根本不会拼进 03**——不是"补丁施不上"，
        # 而是整页内容静默消失，且下游无任何校验会发现（补丁回放只对台账、错字清单复扫只查已进 03 的文本）。
        # 语义上比错字残留更严重，故必须硬失败，不能只告警。
        print(f"❌ 锚点数不一致：struct 含锚 {struct_anchors} 个，03 仅解析出 {anchor} 个"
              f"——{struct_anchors - anchor} 个锚不被 ANCHOR_RE 识别（常见于缺 title= 字段或锚行被折行）。"
              f"这些页的正文不会进入 03（整页静默丢失），终止，不产出任何交付件。")
        print("   处理：检查 fulltext_struct.txt 的锚格式是否统一为 <<<PAGE phys=N book=M>>>（EPUB 含 title=）。")
        raise SystemExit(exit_code)
    n_blocks = len(_page_blocks(fulltext_clean))
    if n_blocks < anchor:
        print(f"❌ 页锚重复：03 有 {anchor} 个页锚，但按 phys 归并后只剩 {n_blocks} 个 —— "
              f"{anchor - n_blocks} 个 phys 重复出现。页块按 phys 存 dict，后一块覆盖前一块，"
              f"被覆盖那块的正文本不会进入 03（整页静默丢失），终止，不产出任何交付件。")
        print("   处理：核对 fulltext_struct.txt 的 phys 是否唯一（插页重排、分册合并后常见）。")
        raise SystemExit(exit_code)
    if isinstance(total_phys, int) and total_phys != anchor:
        print(f"❌ 页数不符：book_meta.total_phys={total_phys}，而 03 只有 {anchor} 个页锚 —— "
              f"struct 本身缺 {abs(total_phys - anchor)} 页（{'少' if anchor < total_phys else '多'}页）。"
              f"此时锚数与 struct 自洽，前两条断言查不出，只有与 meta 对账才暴露；终止，不产出任何交付件。")
        print("   处理：核对底本是否漏页/多页，或 book_meta.total_phys 是否过期（重排后未同步）。")
        raise SystemExit(exit_code)
    return struct_anchors, anchor


def expand_patch_data(data):
    """corrections 文件顶层形态归一——**加载口径单一真相源**。

    三种形态：① `{"patches":[...]}` 包裹层；② 顶层 list；③ 顶层单条 dict。
    各处**不得**再自行写 `data.get("patches", [])`：那会漏掉形态③，形成
    「施加侧真的改了 03，而 patch_manifest / 04_改错留痕 / apply_report
    三处整份丢弃」的假通过链——改了正文却无任何台账记录，账实核对链条断裂。
    """
    if isinstance(data, dict):
        if isinstance(data.get("patches"), list):
            return data["patches"]
        return [data]
    if isinstance(data, list):
        return data
    return []


def patch_stable_id(base, entry, occ=1):
    """补丁稳定 id（**单一真相源**，gen_patch_manifest 与 _load_corr_entries 共用）。

    内容键 = `源文件名#sha1(old|new|phys)[:10]`；同文件完全重复条目追加出现序后缀（#2/#3）。

    为什么换掉「文件名#下标」（2026-10-22《西周铜器断代》实测教训）：corrections
    文件重生成（如 gen_00z 从 ZFIX 列表整体重生 00z_fixup.json）或人工增删条目，
    都会使同文件后续条目**下标平移**；gen_patch_manifest 按 id 从旧 manifest 继承
    deleted 时，墓碑被误标到另一条 active 补丁上 → assemble 二级兜底跳过 → 补丁
    不施加 → 闸B 正向阻断（该书 8 处残留中 2 处即此所致；全库扫描另发现 4 本共
    1036 条 manifest 与 corrections 状态相左）。内容键不随下标变，误杀不可能发生；
    legacy（下标式）墓碑由 gen_patch_manifest 按 (source, old, phys) 内容匹配迁移，
    内容暂不在 corrections 的墓碑转入 orphan_tombstones，复现时自动重新生效。
    """
    key = "|".join([str(entry.get("old", "")), str(entry.get("new", "")),
                    str(entry.get("phys", ""))])
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    return f"{base}#{h}" if occ <= 1 else f"{base}#{h}#{occ}"


def check_prereq_files(work, files, exit_code=1):
    """前置文件存在性硬校验——**在写任何交付件之前**调用。

    放在落盘之后等于只报警不拦，退出时交付目录已躺着半成品（"不构成有效交付"
    只能靠一句话声明，下游无从判断）。缺前置即终止，不产出任何交付件。
    """
    miss = [f for f in files if not _os.path.isfile(_os.path.join(work, f))]
    if miss:
        print("❌ [前置缺失] work 目录缺少：" + "、".join(miss))
        print("   这些文件由前置脚本产出；前置不全不放行，本次不产出任何交付件。")
        print("   处理：补跑前置脚本生成后重跑 assemble。")
        raise SystemExit(exit_code)


def _load_corr_entries(corr_files, work_dir=None):
    """加载 corrections/*.json → 产出 (条目dict, 来源文件名)。
    若 work_dir 给出且 patch_manifest.json 存在，则过滤 status=deleted 的补丁（v1.14.0 P0-1）：
    deleted 补丁不物理删 corrections/*.json，但 assemble 不施加，verifier 只查 active。
    容忍 BOM（🟡8）；JSONL 回退带二次保护——损坏文件在写任何交付件前整体终止（设闸纪律）。"""
    deleted_ids = set()
    if work_dir:
        mp = _os.path.join(work_dir, "patch_manifest.json")
        if _os.path.isfile(mp):
            try:
                manifest = _json.load(open(mp, encoding="utf-8-sig"))
                for p in manifest.get("patches", []):
                    if p.get("status") == "deleted":
                        deleted_ids.add(p.get("id", ""))
            except Exception as e:
                # N4（2026-10-04 审查）：manifest 损坏不得静默退化——否则只在 manifest 里标
                # deleted 的补丁会被重新施加；verifier 无 manifest 时同样退化，兜不住。
                # 主删除机制（单条 status=deleted，见下）不依赖 manifest，故此处不硬退，
                # 仅强告警并继续（退化加载全部，但 deleted tombstone 仍由单条 status 过滤）。
                _sys.stderr.write(
                    f"⚠️ patch_manifest.json 解析失败（{mp}）：{e}\n"
                    f"   deleted 过滤将依赖单条 status=deleted（仍生效）；仅 manifest 级 deleted 失效、"
                    f"已核实删除的补丁可能被重新施加，请修复该文件或重跑 gen_patch_manifest.py。\n")
    for cf in corr_files:
        try:
            data = _json.load(open(cf, encoding="utf-8-sig"))
        except _json.JSONDecodeError:
            try:
                data = [_json.loads(l) for l in open(cf, encoding="utf-8-sig") if l.strip()]
            except Exception as e:
                _sys.exit(f"❌ 补丁文件解析失败：{cf}（既非合法 JSON 也非合法 JSONL）：{e}\n"
                          f"   请修复或移除该文件后重跑 assemble（幂等）。")
        # 统一走 expand_patch_data：包裹层 / 顶层 list / 单条 dict 三种形态同口径。
        # v2.2.0：id 改内容键（patch_stable_id），不再用展开后下标——下标会随条目
        # 增删/文件重生成平移，按 id 继承 manifest deleted 时误杀另一条 active
        # （详见 patch_stable_id docstring）；同文件重复内容按出现序加 #2/#3 后缀。
        data = expand_patch_data(data)
        base = _os.path.basename(cf)
        occ = {}
        for i, c in enumerate(data):
            if isinstance(c, dict):
                # P0 改造4（v1.17.0）：status=deleted 无条件过滤，脱离 manifest 依赖。
                # 原实现仅在「有 manifest 且 id 命中 deleted_ids」时跳过，无 manifest 时
                # 标记 deleted 的补丁会被当 active 施加（本轮中层 9 条问题补丁即此 bug）。
                # 现：单条 explicit deleted 一律不施加；manifest 的 deleted_ids 作为二级兜底。
                if c.get("status") == "deleted":
                    continue
                pid0 = patch_stable_id(base, c)
                n = occ.get(pid0, 0) + 1
                occ[pid0] = n
                pid = pid0 if n == 1 else f"{pid0}#{n}"
                if pid in deleted_ids:
                    continue  # v1.14.0：跳过已核实删除的补丁（不物理删 corrections，只不施加）
                yield c, base


def load_active_patches(work, include_raw=False):
    """active 补丁记录（全库单一口径，供闸B / 反向比对消费）。

    **记录源必须是 corrections/*.json，不能是 patch_manifest.json。**
    manifest 只落 9 个键（id/old/new/phys/type/reason/source/status），
    regex、systematic 这类**决定补丁怎么施加**的字段不在其中。以 manifest 为准会把
    正则系统性补丁当字面量施加——维民实测两条零字归一正则（`(?<=[一二三四五六七八十○〇])[〇O0]`）
    失配，闸B 反向假报 47 页「未登记差异」，全是同一类年份零字，信号被噪声淹没。
    manifest 仍保留两个不可替代的用途：① 人工只在其上标的 status:"deleted" 墓碑；
    ② 稳定 id（v2.2.0 起为内容键，见 patch_stable_id）由它定义。二者都已在
    _load_corr_entries 内实现。

    返回 [{old,new,phys,systematic,regex,source,tag}]，已排除 merge 与 deleted。
    include_raw=True 时保留 corrections 原条目的全部字段（reason/type/context/…），
    供 04 台账分类与应用报告的形近字诊断消费；默认返回值不变。
    """
    corr_files = sorted(glob.glob(_os.path.join(work, "corrections", "*.json")))
    out = []
    for c, base in _load_corr_entries(corr_files, work):
        if not isinstance(c, dict) or c.get("merge") or not c.get("old"):
            continue
        phys = c.get("phys", "")
        rec = dict(c) if include_raw else {}
        rec.update({
            "old": c["old"],
            "new": c.get("new", ""),
            "phys": phys,
            "systematic": bool(c.get("systematic")) or str(phys).upper() == "ALL",
            "regex": bool(c.get("regex")),
            "source": base,
            "tag": f"{base}「{c['old'][:24]}」",
        })
        out.append(rec)
    return out


def scan_confusion_dict(clean_text, book_type="", whitelist=None):
    """P0 改造1：OCR 混淆词典内容正确性扫描（独立基准，不依赖台账）。

    返回 content_residual 列表（格式见 ocr_confusion_dict.scan）。
    compound 直接 count（安全）；char_class 仅本书型命中、用 ctx 正则扫描（禁裸计数）。
    whitelist：专名/地名白名单（如 ["四盘磨"]），命中上下文含白名单词时跳过，避免地名/专名被误报。
    词典模块缺失时返回空（不阻断流程）。"""
    try:
        from ocr_confusion_dict import scan as _scan
        return _scan(clean_text, book_type, whitelist=whitelist)
    except Exception as e:
        # N10（2026-10-04 审查）：内容正确性扫描异常不得静默吞（返回 [] 会被调用方当"扫描通过"）。
        # 返回 None 以示"未执行"，调用方须据此判未通过，与"内容正确性无逃生口"一致。
        _sys.stderr.write(f"⚠️ 混淆词典内容扫描未执行（{e}）——内容正确性本次缺失，不得据此判 PASS。\n")
        return None


def scan_general_items(book_type=""):
    """通用混淆条目（供交付级复扫使用）：[(key, pattern, right), ...]。

    与 scan_confusion_dict 同源（ocr_confusion_dict.GENERAL）。词典模块缺失时返回空表——
    此时复扫退化为「只扫本书台账」，不阻断，但调用方应在 00 审计报告里如实标注覆盖面。
    """
    try:
        from ocr_confusion_dict import general_items as _gi
        return _gi(book_type)
    except Exception:
        return []


def sha256_file(path):
    """文件 sha256（交付指纹用，v1.34.0）。分块读，大文件不占内存。"""
    import hashlib as _hl

    h = _hl.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_systematic_olds(work_dir):
    """P1 改造7：收集本书 active 的 systematic 补丁 old 集合（含 manifest 记 type="systematic"）。

    用于错字清单裸单字告警：判断 error_forms.txt 里的裸单字条目是否被台账 systematic 补丁覆盖
    （覆盖则安全，未覆盖则错字清单复扫不查裸单字、补丁回放仅查台账补丁，存在漏检风险）。
    加载口径与 _load_corr_entries 一致（manifest 优先；deleted 过滤）。"""
    olds = set()
    mp = _os.path.join(work_dir, "patch_manifest.json")
    if _os.path.isfile(mp):
        try:
            for p in read_json_cn(mp).get("patches", []):
                if p.get("status") == "active" and p.get("old"):
                    if bool(p.get("systematic")) or p.get("type") == "systematic":
                        olds.add(p["old"])
        except Exception:
            pass
    for cf in sorted(glob.glob(_os.path.join(work_dir, "corrections", "*.json"))):
        try:
            data = read_json_cn(cf)
        except Exception:
            continue
        if isinstance(data, dict):
            data = data.get("patches", []) if isinstance(data.get("patches"), list) else [data]
        if not isinstance(data, list):
            continue
        for c in data:
            if isinstance(c, dict) and c.get("old") and not c.get("merge"):
                if c.get("status") == "deleted":
                    continue
                if bool(c.get("systematic")) or str(c.get("phys", "")).upper() == "ALL":
                    olds.add(c["old"])
    return olds


def derive_phys_ends(meta, quiet=False):
    """补全 `book_meta.chapters[].phys_end`（就地改写 meta），返回 (derived, conflicts)。

    **为什么由脚本推导而不是让人填**：篇的结束位置＝「下一章 phys_start − 1」，末章＝
    `total_phys`，是纯派生值。手填有两个问题——
      ① 必错：锚号一变（NCX 细化、删空锚、任何重排）手填值即静默过期，而读到它的
         `phys_range` 照旧写进 group_plan.json，没人校验；
      ② 必漂：同一信息在 book_meta 存一份、在 chapters/_chapters.json 再存一份，
         两处不同步就成了「章范围与实际锚号不符」的隐性错。
    故 `phys_end` 在 schema 中标注为**可省略**，由本函数统一推导。

    参数
      meta     : book_meta 字典（就地补写 phys_end）
      quiet    : True 时不打印冲突告警（脚本批量调用时可静音）

    返回
      derived   : 本次补出的条数
      conflicts : [(no, name, 填写值, 推导值)] 显式值与推导值不符——**保留填写值、只报不改**，
                  因为显式值可能是人工按实情修正过的（如某篇跨页边界特殊），不经确认不动。
    """
    chs = meta.get("chapters") or []
    total = meta.get("total_phys")
    # 按 phys_start 排序求相邻；phys_start 缺失或无章节表的书直接返回
    order = [i for i, c in enumerate(chs) if isinstance(c.get("phys_start"), int)]
    order.sort(key=lambda i: chs[i]["phys_start"])
    derived, conflicts = 0, []
    for pos, i in enumerate(order):
        c = chs[i]
        if pos + 1 < len(order):
            exp = chs[order[pos + 1]]["phys_start"] - 1
        elif isinstance(total, int):
            exp = total
        else:
            exp = None  # 末章且无 total_phys：推不出，留空由调用方处理
        cur = c.get("phys_end")
        if isinstance(cur, int):
            if exp is not None and cur != exp:
                conflicts.append((c.get("no"), c.get("name", ""), cur, exp))
            continue
        if exp is not None:
            c["phys_end"] = exp
            derived += 1
    if conflicts and not quiet:
        for no, name, cur, exp in conflicts:
            print(f"⚠ 第{no}章 {name}：phys_end 填 {cur}，但按相邻篇推导应为 {exp}"
                  f"（保留填写值；若手工修正过可忽略，否则请改 book_meta）", file=sys.stderr)
    return derived, conflicts


# ---- book_meta 键集校验与派工 brief 公共段落（v2.3.0） ----
# 背景：两个派工件生成器（gen_brief / gen_dispatch_brief）曾各自渲染同一批内容，
# 且各自读不同的键名（title/book_type/total_pages vs book/type/total_phys）——读方用
# `.get(k, 默认值)`，键名写错永不报错，只在交付件里露出「（待填书名）」。故此处收口：
# ① 键集校验（缺必需键、残留同义旧键都告警，不静默）；② 公共段落单一渲染。

BOOK_META_REQUIRED = ("book", "type", "chapters")
# 同义旧键 → 权威键（只用于告警，不做别名兼容：全库实证无「只有旧键」的 meta）
BOOK_META_LEGACY = {"title": "book", "book_type": "type", "total_pages": "total_phys"}


def check_meta_keys(meta, quiet=False):
    """校验 book_meta 键集，返回 (missing, legacy)。

    宽进严出里的「严出」轻量版：**只告警不阻断不抛异常**——派工件生成不该因元数据瑕疵中断，
    但也不能静默降级（旧写法 `meta.get("title", "（待填书名）")` 会把键名写错伪装成"内容待填"）。

    判据
      missing : 缺 schema 必需键（book / type / chapters）
      legacy  : 残留同义旧键（title→book / book_type→type / total_pages→total_phys），
                是数据卫生问题，不是兼容需求（读方已只认权威键）
    """
    missing = [k for k in BOOK_META_REQUIRED if k not in meta]
    legacy = [k for k in BOOK_META_LEGACY if k in meta]
    if not quiet:
        if missing:
            print(f"⚠ book_meta 缺必需键 {missing}——交付件里会显示占位符；补齐后再派工（键集见 SKILL §3E）",
                  file=sys.stderr)
        if legacy:
            pairs = "、".join(f"{k}→{BOOK_META_LEGACY[k]}" for k in legacy)
            print(f"⚠ book_meta 残留同义旧键（{pairs}）——读方已只认权威键，这几键当前不生效，"
                  f"请删除以免旁人再读错", file=sys.stderr)
        # 章级类型（可选键）两档提示：写法不合法 / 与书级不同（后者是提醒，不是错）
        _bad = chapter_type_problems(meta.get("chapters") or [])
        if _bad:
            _d = "、".join(f"ch{no:02d}「{raw}」" for no, _nm, raw in _bad[:6])
            print(f"⚠ book_meta.chapters[].type 写法不可识别：{_d}"
                  f"——须以类号 ①–⑪ 开头（如 `④ 制度/沿革型`），否则该章按书级类型处理",
                  file=sys.stderr)
        _ov = chapter_type_overrides(meta.get("chapters") or [], meta.get("type") or "")
        if _ov:
            _d = "、".join(f"ch{no:02d}→{t[:1]}" for no, _nm, t in _ov[:8])
            print(f"ℹ 章级类型覆写 {len(_ov)} 章：{_d}——这些章按各自类型写笔记与卡片",
                  file=sys.stderr)
    return missing, legacy


def load_simplify_leak(work=None, path=None):
    """读 `simplify_leak_report.md`，抽「通改候选/简形独占/混用占比/建议」四档结论；无文件返回 None。

    `path` 显式给定时优先（`--simplify-leak` 可指向 work 之外的报告），否则取 `work/simplify_leak_report.md`。
    """
    p = path or (os.path.join(work, "simplify_leak_report.md") if work else "")
    if not p or not os.path.isfile(p):
        return None
    try:
        text = read_text_cn(p)
    except Exception:
        return None
    result = {"raw": text[:2000]}
    for key in ("通改候选", "简形独占", "混用占比", "建议"):
        m = re.search(rf"{key}[：:]\s*(.+)", text)
        if m:
            result[key] = m.group(1).strip()[:200]
    return result


def load_error_candidates(work, limit=20):
    """读 `error_forms.candidates.txt`，取前 limit 条 `错形|正形` 候选；无文件返回 []。"""
    p = os.path.join(work, "error_forms.candidates.txt")
    if not os.path.isfile(p):
        return []
    cands = []
    try:
        text = read_text_cn(p)
    except Exception:
        return []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "|" not in s:
            continue
        parts = s.split("|")
        if len(parts) >= 2 and parts[0].strip() and parts[1].strip():
            cands.append((parts[0].strip(), parts[1].strip()))
        if len(cands) >= limit:
            break
    return cands


# 八条静态漏校模式（来自八卷精读实战；软提示，不强制）
BRIEF_MISS_PATTERNS = [
    "**专名多变体**：同一专名可能有多种OCR错形（如「奕訢」→奕诉/奕忻、「吴大澂」→吴大澄/吴大徵），线性阅读易漏，建议对高频专名做全书grep",
    "**曰/日混用**：OCR常把「曰」识别为「日」（如「李鸿章电总理衙门日」应为「曰」），高频者列入通改清单",
    "**书名号缺失**：古籍/文献名常缺《》，须补全书名号（但原书无书名号的底本层错误不臆补）",
    "**形近字成族**：「轇轕」常误为「缪轼/缪辑/轸稿/纠葛」，「蹂躏」常误为「蹂躙」，成族错形建议合并通改",
    "**数字脱漏**：年份/编号中的「〇」常脱漏（如「一九〇五年」→「一九五年」），须核对",
    "**衍字删除**：OCR常多出字（如「了」「的」「一」），删除型补丁new为空，须确认非原书所有",
    "**跨页断词**：old跨页边界时全书0命中，须缩短old到单页内子串（05b_calibrate_phys会提示跨页断裂）",
    "**phys误用印页**：补丁phys字段须填物理页序（phys=N），非原书印页（book=M），offset≠0时易混淆",
]

# 执行铁律（六条，所有组共同遵守）
BRIEF_IRON_RULES = [
    "逐字阅读与纠错同步进行，不得先纠错后补笔记、不得跳过阅读",
    "阅读进度记 reading_progress.md（行范围+发现错误数），覆盖率须100%",
    "03正文一律不留记号（〔〕留痕不写入正文）",
    "绝不无声改字、绝不臆改年代数字（疑则标不猜）",
    "高频系统噪声列通改清单，正文直接写修正后字",
    "古籍集注本务必保留夹注，不可当噪声删",
]

BRIEF_CORRECTIONS_SPEC = [
    "JSON数组，每条补丁字段：",
    "```json",
    '{"phys": 123, "old": "上下文≥6字的错误原文", "new": "修正后文字", "reason": "判据说明", "type": "ocr转录层/底本层/存疑", "source": "形近可证/语境可证/版本学可证"}',
    "```",
    "- 转录层错误（OCR误读）必须加 `\"ocr\": true`",
    "- old 带≥6字上下文防偏页；per-phys 补丁 old 写 body0 形态（先施 systematic 通改后）",
    "- 拿不准的标 type=存疑，不臆改",
]

BRIEF_NOTES_SPEC = [
    "- 忠实原文，数字/人名/年代/术语不臆造",
    "- 每条带原书页码锚点（原书页 M 或 SEC idx=N）",
    "- 正文叙述段严守铁律：转述、禁整段原文搬运、金句每节≤2句、占原篇幅≤40%",
    "- 引文红线：单条原文直引 ≤100 字（超则断引或转述）；全书引文合计 ≤ 原书总字数的 5%",
]


def brief_sections(meta, *, chapters=None, simplify_leak=None, candidates=None,
                   proper_names=None, keys=None, work=None):
    """渲染派工 brief 的**公共段落**，返回 [(key, heading, lines)]。

    单一渲染入口（v2.3.0）：`gen_brief.py`（全书级单文件）与 `gen_dispatch_brief.py`
    （分组级）都调本函数，杜绝两处各写一套导致的段落丢失与键名漂移。
    新增段落只在此处加，调用方按 key 取用。

    keys 缺省＝全部段落，按下列固定顺序：
      book_info / chapters / outputs / candidates / proper_names / simplify / patterns / rules
    `work` 为 None 时，candidates 与 simplify 视为无数据（调用方可自行读文件后传入）。
    """
    if chapters is None:
        chapters = meta.get("chapters") or []
    if candidates is None and work:
        candidates = load_error_candidates(work)
    if simplify_leak is None and work:
        simplify_leak = load_simplify_leak(work)
    if proper_names is None:
        proper_names = []

    # ── 书籍信息：只读 schema 权威键；缺键给显式占位（并已在 check_meta_keys 告过警）
    title = meta.get("book") or "（book 缺）"
    author = meta.get("author") or "（未填）"
    publisher = meta.get("publisher") or "（未填）"
    book_type = meta.get("type") or "（type 缺）"
    total_phys = meta.get("total_phys") or ""
    offset = meta.get("offset") or ""
    book_info = [
        f"- 书名：《{title}》",
        f"- 作者：{author}",
        f"- 出版社：{publisher}",
        f"- 书类型：{book_type}",
        f"- 底本：{'繁体' if meta.get('is_traditional') else '简体/待确认'}，OCR/提取产出",
    ]
    if total_phys:
        book_info.append(f"- 总篇幅：{total_phys}页")
    if offset:
        book_info.append(f"- 页码锚：`<<<PAGE phys=N book=M>>>`，phys=物理页序，"
                         f"book=原书印页(book=phys-{offset})")

    # ── 章节切分（全书表；分组级调用方通常不取本段）
    # 章级类型覆写：书级类型管全书，管不了跨类型的章（如地理书里夹一章制度沿革）。
    # 覆写章必须在派工时就标出来——否则 Agent 照书级模板写，字段对不上本章内容，
    # 且这种错**四道闸全查不出**（格式合规、语义错）。
    chap_lines = []
    if chapters:
        _ov = {no: t for no, _nm, t in chapter_type_overrides(chapters, book_type)}
        for ch in chapters:
            no = ch.get("no", 0)
            name = ch.get("name", "")
            ps, pe = ch.get("phys_start", ""), ch.get("phys_end", "")
            extra = ""
            if isinstance(ch.get("chars"), int):
                extra = f"，{ch['chars']}字"
            _mark = ""
            if no in _ov:
                _mark = (f"　**◀ 本章类型：{_ov[no]}（覆写书级 {book_type[:1]}）**"
                         f"——按该型模板写本节卡片字段，不要套书级模板")
            elif chapter_type(ch, book_type):
                _mark = ""  # 与书级同型，不啰嗦
            chap_lines.append(f"- ch{no:02d} {name}：phys{ps}-{pe}{extra}{_mark}")
        if _ov:
            chap_lines.insert(0, f"- ⚠ 本书有 {len(_ov)} 章类型与书级不同（上方标 ◀ 者）："
                                 f"这些章的卡片字段按**本章类型**取，其余章按书级 {book_type[:1]}。")
    else:
        chap_lines.append("- （chapters/_chapters.json 不存在，请先跑 pipeline_split.py）")

    outputs = ["### 产出一：纠错补丁 corrections/NN_corrections.json", ""] + BRIEF_CORRECTIONS_SPEC
    outputs += ["", "### 产出二：分析笔记 notes/NN.md"] + BRIEF_NOTES_SPEC

    cand_lines = []
    if candidates:
        cand_lines.append("请确认是否升级为 systematic 全局通改：")
        cand_lines += [f"- `{w}` → `{r}`" for w, r in candidates]

    pn_lines = []
    if proper_names:
        pn_lines.append("> 以下专名标准来自已完成卷的跨卷验证，OCR常见误读形态已标注。纠错时请参考，但须结合本书语境确认，不臆改。")
        for pn in proper_names:
            wrongs = "、".join(f"「{w}」" for w in pn.get("wrong_forms", []))
            note = f"（{pn['note']}）" if pn.get("note") else ""
            pn_lines.append(f"- **{pn['name']}**：常见误读 {wrongs}{note}")

    simp_lines = []
    if simplify_leak:
        for key in ("通改候选", "简形独占", "混用占比", "建议"):
            if key in simplify_leak:
                simp_lines.append(f"- {key}：{simplify_leak[key]}")

    # ── OCR 低分页：把「该先看哪几页」直接送到精读组手上
    # 页级置信度由 01a_ocr.py 落盘（ocr_lowscore_pages.md）。没有这份文件＝非 OCR 路径
    # （EPUB 提取）或 OCR 未记录分数，不是错误，给一行说明即可。
    ocr_lines = []
    _ocrp = os.path.join(work, "ocr_lowscore_pages.md") if work else ""
    if _ocrp and os.path.isfile(_ocrp):
        try:
            _raw = read_text_cn(_ocrp).splitlines()
            ocr_lines = [ln for ln in _raw
                         if ln.strip() and not ln.startswith(("# ", ">"))]
            ocr_lines.insert(0, "> 以下页 OCR 引擎自评置信度偏低，**错字密度显著高于全书平均**。"
                                "请优先回看原图核对这几页，不必对全书平均用力；"
                                "均分低不等于必错，但漏校多出于此。")
        except Exception:
            ocr_lines = []
    if not ocr_lines:
        ocr_lines = ["（无 ocr_lowscore_pages.md：底本走 EPUB 提取，或 OCR 未记录页级置信度）"]

    # ── 各章须覆盖的核心对象：防漏清单（probe_coverage.py --checklist 生成）
    cov_lines = []
    _covp = os.path.join(work, "coverage_checklist.md") if work else ""
    if _covp and os.path.isfile(_covp):
        try:
            _raw = read_text_cn(_covp).splitlines()
            cov_lines = [ln for ln in _raw
                         if ln.strip() and not ln.startswith(("# ", ">"))]
            cov_lines.insert(0, "> 以下为各章**绕不过去的对象与量级**（底本里跨页反复出现的专名、"
                                "该章最大数量）。写笔记时逐项自问「写到了吗」——"
                                "写少了读者就答不出这一章。不是判分表，含少量通用词，按需取用。")
        except Exception:
            cov_lines = []
    if not cov_lines:
        cov_lines = ["（无 coverage_checklist.md：跑 `probe_coverage.py --checklist` 生成）"]

    patt_lines = ["> 以下为多卷精读中反复出现的漏校模式，纠错时请特别留意，但须结合本书语境确认，不臆改。"]
    patt_lines += [f"{i}. {t}" for i, t in enumerate(BRIEF_MISS_PATTERNS, 1)]

    rule_lines = [f"{i}. {t}" for i, t in enumerate(BRIEF_IRON_RULES, 1)]

    # 全书论证骨架（Q9-甲）：模板要等笔记写完全部章才生成得出来（底数来自笔记），
    # 故此处只给要求与入口，不塞数据。未填的后果是 02 第 2 节显式标「未填」——
    # 既不会静默缺失，也不假装完成。
    skeleton_lines = [
        "> 本节不是一次性任务：**笔记全部写完后跑一次 assemble**，会按章生成 "
        "`work/argument_skeleton.md`（每章附前 3 条已抽主张作参照），再回来填它。",
        "",
        "必填三件（骨架要回答「作者要证明什么、由哪几章承担、在跟谁争论」）：",
        "1. **核心命题**一句话——作者全书要证明的判断，不是内容概述；",
        "2. 每条**分论点**写明**承担章节**与**证据类型**（原始档案／考古实物／前人研究／统计推断／文本细读）；",
        "3. **与谁争论**写具体人名与著作；书中确有没点名论敌的，写「未见明确论敌」，**不要编**。",
        "",
        "改完重跑 assemble，02 第 2 节自动替换为正文。**这一步脚本替不了**："
        "Q6 的跨章线索只能给出「都提到同一个词」，给不出论证层级——硬做会产出看着成套、实则无意义的表。",
    ]

    all_sections = [
        ("book_info", "书籍信息", book_info),
        ("chapters", "章节切分", chap_lines),
        ("outputs", "双产出要求", outputs),
        ("candidates", "高频通改候选", cand_lines),
        ("proper_names", "跨卷专名标准（已确认·仅供参考·不自动改字）", pn_lines),
        ("ocr_quality", "OCR 低分页（优先核对原图）", ocr_lines),
        ("coverage_hint", "各章须覆盖的核心对象（防漏清单·写笔记时逐项自问）", cov_lines),
        ("skeleton", "全书论证骨架（写完全部笔记后必填·脚本给不了）", skeleton_lines),
        ("simplify", "简繁码位抖动结论", simp_lines),
        ("patterns", "常见漏校模式提示（来自多卷精读实战·软提示·不强制）", patt_lines),
        ("rules", "执行铁律", rule_lines),
    ]
    if keys is None:
        return all_sections
    wanted = set(keys)
    return [s for s in all_sections if s[0] in wanted]


def build_retrieval_terms(meta, struct, book_type=""):
    """P1 改造8：构造检索词（章名片段 + book_meta.proper_names + 词典正确形态）。

    返回去重后的检索词 list（章名抽 ≥4 字片段；proper_names 原样；词典正确形态仅取在
    struct（底本）中出现过的，避免把本书未涉实体强加为可达性断言）。
    检索可达性为非阻断告警项；本函数仅把检索面扩展到「专名/词典」层，弥补 N4「章名错即假 PASS」。"""
    import re as _re
    terms, seen = [], set()
    # ① 章名 ≥4 字片段
    for ch in meta.get("chapters", []):
        name = ch.get("name", "")
        name = _re.sub(r"[〈〉《》「」『』“”\"'（）()\[\]【】]", " ", name)
        # v2.3.1：破折号（— U+2014 / – U+2013）入切分集。章名「所谓东林派人士的思想
        # ——前近代时期中国思想的展开」整串作检索词时，书中标题若以空格/换行排印
        # （《中国的历史脉动》phys 15 篇首即此形），整串逐字命不中 → 假 miss；
        # 破折号两侧片段（各 ≥4 字）才是可检索单元。切分只会使命中面变宽，不会漏。
        for seg in _re.split(r"[、，。；：\s／/—–]+", name):
            seg = seg.strip()
            if len(seg) >= 4 and seg not in seen:
                seen.add(seg); terms.append(seg)
    # ② book_meta.proper_names（作者显式给的专名白名单）
    for pn in meta.get("proper_names", []) or []:
        pn = (pn or "").strip()
        if pn and pn not in seen:
            seen.add(pn); terms.append(pn)
    # ③ 词典正确形态（compound right）仅取在 struct 中出现的——该书确实涉及该实体，
    #    才断言其在 03 可达；否则属无关实体，强加会制造假 miss。
    if struct:
        try:
            from ocr_confusion_dict import COMPOUND
            for wrong, right in COMPOUND.items():
                if right and right in struct and right not in seen:
                    seen.add(right); terms.append(right)
        except Exception:
            pass
    return terms


# ---- 脚注号形态归一：以 corrections 种子条目存在，施加器内不内置任何形态改写 ----
# 为什么必须在台账里：归一是**对正文的改动**，动手就得可核、可撤、可复算。进了台账，
#   命中数进 04 §一，闸B 反向能由账复现改动，闸B 正向按幂等判据判残留——三处同时成立。
#   写在施加器里则三处全部失效（不在 corrections、不进 04），而且照改西文书目年（`[1795]`）
#   与页码（`[136]`），既制造错字，又让闸B 反向报「真未登记」假警报。
# 为什么只匹配非标准形态：`〔N〕` 本身不匹配。否则全书每条脚注都算一次命中，04 的命中数
#   虚高一倍以上，而实际一个字节都没动。
# 为什么位数限 1–3：中文书的脚注号位数远少于 4 位（抽样核过，1–3 位覆盖实况，4 位以上为 0）；
#   西文书里 4 位以上几乎都是年份/书目。确有 4 位脚注号的书，由 agent 显式改宽本条正则
#   并写明依据——这是显式决定，不是自动猜测。
FOOTNOTE_FORM_RX = (r"(?:[\[［](\d{1,3})[\]〕］}\)）])"
                    r"|(?:〔(\d{1,3})[\]］}\)）])")
FOOTNOTE_FORM_NEW = r"〔\1\2〕"
FOOTNOTE_SEED_FILE = "00z_footnote_form.json"
FOOTNOTE_SEED_REASON = ("脚注号形态归一：OCR 半角/混用括号 → 全角〔N〕"
                        "（1–3 位；4 位以上按年份/书目对待，不归一）")
# CJK 占比判文书语言：中文书常在半数以上，西文书近乎为零，10% 阈值两侧都留足余量。
_WESTERN_CJK_RATIO = 0.10


def footnote_form_stats(text):
    """底本脚注号形态清点：标准〔N〕 / 非标准待归一 / 4 位以上（按年份对待，不归一）。"""
    return {
        "std": len(re.findall(r"〔\d{1,3}〕", text)),
        "nonstd": len(re.findall(FOOTNOTE_FORM_RX, text)),
        "big": len(re.findall(r"[\[〔［]\d{4,}[\]〕］}\)）]", text)),
    }


def cjk_ratio(text):
    """CJK 字符占比（判文书语言用；空文本返回 0）。"""
    if not text:
        return 0.0
    return len(re.findall(r"[\u3400-\u9fff]", text)) / len(text)


def seed_footnote_form(work, quiet=False):
    """按底本实况生成脚注号形态归一种子 `corrections/00z_footnote_form.json`。

    决策全部可判、无一处猜测：
      · 无 `fulltext_struct.txt`     → 不生成（no_struct）
      · CJK 占比 < 10%（西文书）     → 不生成（western_skip）：`[N]` 是西文脚注的正规形态，
                                      `[1795]` 更是书目年，归一即改写语义
      · 非标准形态 0 处              → 不生成（clean）：全书已是〔N〕，无形态不一致可纠
      · 种子已存在 / 已标 deleted    → 不动（exists / tombstoned）：可能已被 agent 改宽，
                                      也可能已明确撤销；覆盖它等于制造静默改动
      · 其余                         → 写入（seeded）

    返回 dict（status / std / nonstd / big / cjk_ratio / path），调用方按 status 打印即可。
    """
    struct_path = os.path.join(work, "fulltext_struct.txt")
    info = {"status": "no_struct", "std": 0, "nonstd": 0, "big": 0, "cjk_ratio": 0.0,
            "path": os.path.join(work, "corrections", FOOTNOTE_SEED_FILE)}
    if not os.path.isfile(struct_path):
        return info
    text = read_text_cn(struct_path)
    info.update(footnote_form_stats(text))
    info["cjk_ratio"] = round(cjk_ratio(text), 4)

    seed_path = info["path"]
    if os.path.isfile(seed_path):
        try:
            dead = any(isinstance(c, dict) and c.get("status") == "deleted"
                       for c in expand_patch_data(read_json_cn(seed_path)))
        except Exception:
            dead = False
        info["status"] = "tombstoned" if dead else "exists"
    elif info["cjk_ratio"] < _WESTERN_CJK_RATIO:
        info["status"] = "western_skip"
    elif info["nonstd"] == 0:
        info["status"] = "clean"
    else:
        os.makedirs(os.path.dirname(seed_path), exist_ok=True)
        payload = {
            "_note": "脚注号形态归一种子（seed_footnote_form 按底本实况生成）。"
                     "要停用请把本条 status 改为 deleted，不要删文件。",
            "patches": [{
                "old": FOOTNOTE_FORM_RX, "new": FOOTNOTE_FORM_NEW, "phys": "ALL",
                "systematic": True, "regex": True, "type": "ocr_typo",
                "reason": FOOTNOTE_SEED_REASON,
            }],
        }
        safe_write(seed_path, _json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        info["status"] = "seeded"

    if not quiet:
        print(f"[脚注号形态] 标准〔N〕{info['std']} / 待归一 {info['nonstd']} / "
              f"4 位以上 {info['big']}（不归一）｜CJK {info['cjk_ratio'] * 100:.1f}% → {info['status']}")
        if info["status"] == "western_skip":
            print("  西文书：`[N]` 是西文脚注正规形态，书目年（[1795]）更不可改，故不生成归一种子。")
        elif info["status"] == "seeded":
            print(f"  已写 {seed_path}；命中数进 04 §一，闸B 反向可复现该改动。")
        elif info["status"] == "tombstoned":
            print("  种子已标 deleted（人工撤销），尊重现状，不重建。")
    return info


# ---- corrections 台账缺失的显式感知（2026-10-08 五裁定·分析①）----
CORRECTIONS_EMPTY_NOTE = ("N/A：无 corrections 台账（0 份）——本次未施加任何纠错，03 等于未纠错的 struct；"
                          "如本书确有纠错，请先由分章 Agent 产出 corrections/*.json 后重跑 assemble")


def report_corrections_ledger(corr_files):
    """corrections 台账为空的统一显式感知（PDF / EPUB 两路径同源，2026-10-08 分析①）。

    不阻断（首轮成书尚无纠错记录属正常态），但必须**显式**：打印强告警，并返回 N/A 说明
    供 audit_report 的「补丁施用」字段落痕——否则「真漏台账」与「首轮无台账」在报告里
    不可区分（旧版 PDF 仅一句 WARNING、EPUB 连告警都没有，两路径还不一致）。

    返回 ""（台账非空）或 CORRECTIONS_EMPTY_NOTE（为空，已打印告警）。
    """
    if corr_files:
        return ""
    _sys.stderr.write(
        "⚠️ 无 corrections 台账（corrections/*.json = 0 份）：本次未施加任何纠错，03 将等于未纠错的\n"
        "   结构清洗稿、04_改错留痕 为空。若本书确有纠错，请先由分章 Agent 产出纠错补丁后重跑 assemble。\n")
    return CORRECTIONS_EMPTY_NOTE


def final_error_form_scan(out_dir, ef_items, *, targets=("00", "01", "02", "03"), general_items=None):
    """交付级全件错形复扫（2026-10-05 P0）——五件落盘后扫，残留 >0 即拒交付。

    为什么另设这一道：错字清单复扫原只扫 03 干净正文。01/02 由 notes 编译、00 由章名与统计
    汇总生成，三者都不在扫描空间里；一旦它们保留了已判定的错形，就形成「错形孤岛」——
    02 的名句在 03 里检索 0 命中，「可检索 / 可回溯」契约在派生件上断裂，而全闸无感。

    扫描范围故意**不含 04**：04 改错留痕按定义要逐条列出 old 错形，扫它必然全量误报。
    03 须先剥留痕与头部通改清单（清单本身记录错形），与错字清单复扫同口径，否则恒报残留。

    general_items（2026-10-17 增）：`ocr_confusion_dict.general_items()` 的通用混淆条目
    [(key, pattern, right), ...]，用正则扫描、与 ef_items（裸串）并集。它让本道复扫不只
    依赖本书台账——台账漏列的已知错形也能在派生件上被抓住。

    返回 (hit, skipped)：
      hit     = {文件名: [(wrong, right, cnt), ...]}（只含 cnt>0 的项）
      skipped = [(文件名, 原因), ...]——**读不进去的目标件**（IO / 编码异常）。
    调用方须在 skipped 非空时**拒交付**（扫描覆盖不可证，静默跳过等于漏检）；
    ef_items 与 general_items 皆为空时本函数无从扫描，调用方应在此之前按强制项缺失处理（错字清单复扫之责）。
    """
    import glob as _g
    hit, skipped = {}, []
    _gi = list(general_items or [])
    if not ef_items and not _gi:
        return hit, skipped
    for t in targets:
        # [!0-9] 前缀防书名含数字（如 1700）时 04 文件被 *00_* 误扫
        fs = [f for f in sorted(_g.glob(_os.path.join(out_dir, "*[!0-9]" + t + "_*.md")))
              if _os.path.isfile(f)]
        for f in fs:
            try:
                txt = read_text_cn(f)
            except Exception as e:
                skipped.append((_os.path.basename(f), f"{type(e).__name__}: {e}"))
                continue
            if t == "03":
                txt = strip_correction_traces(txt, strip_tonggai_lines=True)
            elif t == "00":
                # 🟡00 审计节反扫死锁（2026-10-11）：00 会**原样记录错字清单方向校验告警**，告警
                #   文本里带 error_forms 的错形原文（实测「【5354]…」随告警写入 00）→ 本函数扫到
                #   自身告警、恒报残留而**无法交付**（即使台账已修好也死锁）。00 的正文/目录/索引
                #   本身不含错形，故整节剥离设闸审计报告（00 的最后一项），与 03 剥留痕同口径。
                _cut = txt.find("## 五、设闸审计报告")
                if _cut >= 0:
                    txt = txt[:_cut]
            bad = []
            for wrong, right in ef_items:
                if wrong and wrong != right and wrong in txt:
                    bad.append((wrong, right, txt.count(wrong)))
            for key, pat, right in _gi:
                try:
                    n = len(re.findall(pat, txt))
                except re.error:
                    continue
                if n > 0:
                    bad.append((key, right, n))
            if bad:
                hit[_os.path.basename(f)] = bad
    return hit, skipped


# ---- 设闸审计报告统一构建（2026-10-08）----
# 背景：PDF 路径（pipeline_assemble）与 EPUB 路径（assemble_epub）的 work/audit_report.md
# 字段集与写法长期不统一（一为 16 字段、一为 7 字段，仅 4 项同名），主控方跨路径读报告
# 需两套解析逻辑。现抽公共 builder：两路径的「00 第五节」与「audit_report.md」共用本函数，
# 字段集与顺序完全一致；某字段本路径无数据时传 None → 渲染 N/A 并注明原因，不留缺口。
AUDIT_FIELD_ORDER = (
    ("reading_coverage",    "精读覆盖率（逐行）"),
    ("anchor_stats",        "页码锚点统计"),
    ("retrieval_reach",     "检索可达性"),
    ("error_form_residual", "错字清单复扫"),
    ("error_form_direction","错字清单方向校验"),
    ("error_form_bare",     "错字清单裸单字覆盖"),
    ("confusion_dict",      "混淆词典扫描"),
    ("patch_replay",        "补丁回放（记录→正文）"),
    ("chapter_completeness","章节完整性"),
    ("citation_verbatim",   "引文逐字率"),
    ("trace_ledger",        "纠错留痕"),
    ("pending_conflict",    "存疑待核（补丁冲突）"),
    ("patch_apply",         "补丁施用"),
    ("silent_delete",       "静默删除（结构性噪音）"),
    ("zero_fabrication",    "零虚构"),
)


def build_audit_report(kind, book, script_name, fields, *, heading=True, b2_warn="",
                       na_note="N/A"):
    """设闸审计报告统一构建（PDF/EPUB 两路径同构，2026-10-08 适配性整改）。

    kind:        'PDF·phys 体系' / 'EPUB·SEC 体系'
    fields:      {字段键: 内容字符串（不含「- 标题：」前缀与换行）| None}；键取自 AUDIT_FIELD_ORDER
    heading:     True  → 输出 `# 设闸审计报告（kind）` + 书名引言（用于 work/audit_report.md）
                 False → 只输出字段行（用于 00 的「## 五、设闸审计报告」之下，外层已有标题）
    b2_warn:     B2 未命中告警块原文（可空），置于字段之后
    na_note:     字段缺数据时的说明；调用方若已把说明写进内容可传空串
    返回：可直接写入的完整字符串（LF 结尾）。

    【如实报告】抬头声明（2026-10-18 立）：本报告的价值在于让人知道**实情**，包括没做的事。
    历史教训：交付级复扫曾无条件打印「全部清零 → PASS」，覆盖率从不进报告，读者只能看到
    一份漂亮的通过表。故抬头固定写明「未执行/无样本 ≠ 通过」，字段值也须遵守同一口径。
    """
    out = []
    if heading:
        out.append(f"# 设闸审计报告（{kind}）")
        out.append("")
        out.append(f"> 书名：《{book}》；生成于 {script_name}（与 00_梳理总览与目录对照 第五节同源）。")
        out.append("> 本报告只记录**已执行**的检查。凡标「未执行 / 无法判定 / 无样本 / 跳过」的项，")
        out.append("> **均不代表通过**——请按字面读作「这件事没有做」，不要读成「做了且没问题」。")
        out.append("")
    for key, title in AUDIT_FIELD_ORDER:
        v = fields.get(key)
        out.append(f"- {title}：{v}" if v is not None else f"- {title}：{na_note}")
    if b2_warn:
        out.append(b2_warn.rstrip("\n"))
    return "\n".join(out) + "\n"


def reading_coverage_summary(work_dir):
    """精读覆盖率的**如实**结论（供审计报告一行字段）。

    为什么必须显式报告（2026-10-18 实测）：覆盖率原先不在任何自动生成的报告里。
    删掉 reading_progress 后装配照常 RC=0，audit_report 与 gate_report 搜
    「覆盖率 / 未读 / reading_progress / 已读页」命中 0 次——「没读完」在交付时完全不可见，
    而且会被闸B 的「正向残留 0 处」伪装成健康：没读的页→错字不进台账→闸B 查不到
    （闸B 查的是「记过的字还在不在」，不查「记齐了没有」）。

    故此处写成三态，缺失时明写「未执行」，不静默留空、不渲染成通过：
      100%              → ✅ 具体行数
      有缺口 / 无记录   → ⚠️ 未通过 / — 未执行（均不代表通过）
      底本缺失          → — 无法判定（未执行）
    check_reading.py 的完整输出落 work/reading_check.log，缺口具体在哪可追。
    """
    sd = os.path.dirname(os.path.abspath(__file__))
    log_path = os.path.join(work_dir, "reading_check.log")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"   # Windows 管道下避免 GBK 把中文打成乱码
    try:
        p = subprocess.run([sys.executable, os.path.join(sd, "check_reading.py"),
                            "--work", work_dir],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
    except Exception as e:
        return f"— 无法判定：check_reading.py 调用失败（{e}）；**本项未执行，不代表通过**"
    out = (p.stdout or "") + (p.stderr or "")
    try:
        with open(log_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(out)
    except Exception:
        pass
    if p.returncode == 0:
        m = re.search(r"覆盖：(\d+)/(\d+)\s*行（([\d.]+)%）", out)
        if m:
            return f"✅ 100%：{m.group(1)}/{m.group(2)} 行逐行覆盖（{m.group(3)}%）"
        return "✅ 100%：逐章核对通过（章内行口径；明细见 work/reading_check.log）"
    if p.returncode == 2:
        return "— 无法判定：底本 fulltext_struct.txt 缺失，本项未执行（不代表通过）"
    if "无法证明" in out:
        return ("— **未执行**：无 reading_progress 记录，无法证明全量覆盖。**本项不代表通过**——"
                "漏读页的错误不会进台账，闸B 也查不到（闸B 查的是「记过的字还在不在」，"
                "不查「记齐了没有」）")
    probs = [ln.strip().lstrip("·").strip() for ln in out.splitlines()
             if ln.strip().startswith("·")]
    head = "；".join(probs[:3]) if probs else "覆盖率不足 100%"
    tail = (f"（共 {len(probs)} 处，详见 work/reading_check.log）" if len(probs) > 3
            else "（详见 work/reading_check.log）")
    return f"⚠️ **未通过**：{head}{tail}"


# ==================== 引文逐字率（C 口径：只核「关键原句摘录」）====================

# 笔记模板（§4）固定小节名。加粗与否、冒号与否都容。
_CITE_SECTION_RE = re.compile(r"^\s*(?:\*\*)?\s*关键原句摘录\s*(?:\*\*)?\s*[:：]?\s*$")

# 引文行末尾的出处锚。笔记里至少四种写法：
#   （原书页码 2）／（原书页 2）／（phys 6）／（phys 1、phys 3）／（SEC idx=12）／
#   （前言，book=None／phys=4）／（2）
# 判据：括号里含物理页/篇序关键词，或纯数字。循环剥，兼容「（phys 1、phys 3）」后再跟句号。
_CITE_ANCHOR_RE = re.compile(
    r"[（(][^（）()]{0,60}(?:phys|SEC|原书|页码|页|book)[^（）()]{0,60}[）)]\s*[。.]?\s*$")
_CITE_ANCHOR_NUM_RE = re.compile(r"[（(]\s*\d{1,5}\s*[）)]\s*[。.]?\s*$")

_QUOTE_PAIRS = (("\u201c", "\u201d"), ('"', '"'), ("\u300c", "\u300d"), ("\u300e", "\u300f"))


def _strip_citation_anchor(s):
    """剥掉引文条目的出处锚（可多次：先关键词型，再纯数字型）。"""
    s = s.strip()
    for _ in range(3):
        t = _CITE_ANCHOR_RE.sub("", s).strip()
        if t == s:
            t = _CITE_ANCHOR_NUM_RE.sub("", s).strip()
        if t == s:
            break
        s = t
    return s


def _strip_citation_quotes(s):
    """剥外层引号；带说话人前缀（孔子说：\"…\"）时取最后一个引号对的内文。"""
    s = s.strip()
    for a, b in _QUOTE_PAIRS:
        if len(s) >= 2 and s.startswith(a) and s.endswith(b):
            return s[len(a):-1].strip()
    m = re.search(r"[\u201c\"\u300c\u300e](.+)[\u201d\"\u300d\u300f]\s*$", s, re.S)
    if m:
        return m.group(1).strip()
    return s


def normalize_citation_text(s):
    """引文归一：去锚块 / 去〔〕元数据 / 去分节号 / 去一切标点与空白，只留汉字与字母数字。

    **〔…〕 一律剥**（不限留痕族）：技能 §3.1 把 〔〕 定为元数据专用括号——留痕
    〔原书作「X」〕、〔跨页合并…〕、〔存疑：…〕，以及精读者在引文里写的
    〔校记：疑「蚁」当为「鱼」〕。这些都不是书的正文，留着会把合法引文切断成假未命中
    （维民 50.md 两条即此：引文本身对，只因带校记被判「均无」）。
    圆括号内的说明不在此剥除——它可能是原书文字（「（高祖七年）」），也可能是笔记加注，
    由调用方在未命中时二次判定，避免为了好看而放松标准。
    """
    s = re.sub(r"<<<(?:PAGE|SEC)[^>]*>>>", "", s)
    # 夹注剥除只认「同一行内、且不再遇 〔」的 〔…〕 配对（2026-11-08 修）：
    # 原 〔[^〕]*〕 遇原书以半角 ] 收尾的校勘夹注（〔团]、〔宇文] 等）时，
    # 会从该 〔 一路吞到下一个 〕，实测《府兵制与北朝隋唐国家政治生态研究》
    # 5 个区间共吞 53710 字（占干净底本 18.7%），把 10 条逐字合法引文误判
    # 为「均无」。不跨行、不跨越下一个 〔 即可挡住，单行夹注照常剥除。
    # 依据：work/citation_verbatim_report.md、04_dispositions.md（八）。
    s = re.sub(r"〔(?:(?!〔)[^〕\n])*〕", "", s)
    s = re.sub(r"[\[［]\d+[\]］]", "", s)
    return re.sub(r"[^\u4e00-\u9fff0-9a-zA-Z]", "", s)


# ---- 异体字差归因（v2.7.3，Moon 第09册实测的 6 对）----
# 用途边界：本表**只**用于 C 口径报告的归因复比，**不参与逐字命中判定**、不写回
# 03 正文、不生成替换型补丁、不计入逐字率。逐字率必须继续按底本原形判——把它做成
# 第三档匹配会让「逐字」这个指标失去先验有效性（用户级工作规范「指标先验有效性」）。
# 可扩展：遇到新的异体族在此追加一对即可；未普查的字族不要凭经验补，
# 补之前须有实测引文样本，并在 MAINTENANCE_LOG 记依据。
CITATION_VARIANT_MAP = {
    "爲": "為", "旣": "既", "衆": "眾", "鎭": "鎮", "内": "內", "説": "說",
}


def normalize_citation_variants(s):
    """把已归一化的引文文本折合异体字 → (折合后文本, 引文侧出现的「异体/标准」字对)。
    输入应为 normalize_citation_text() 的输出。只用于归因，不用于判定。"""
    pairs, out = [], []
    for ch in s:
        std = CITATION_VARIANT_MAP.get(ch)
        if std and std != ch:
            out.append(std)
            p = f"{ch}/{std}"
            if p not in pairs:
                pairs.append(p)
        else:
            out.append(ch)
    return "".join(out), pairs


def extract_quote_section(text):
    """抽取笔记「**关键原句摘录**：」小节下的引用块条目 → [(行号, 原始行)]。

    **为什么只认这一小节（C 口径，2026-10-19 定）**：
      旧口径扫全篇引号句。引号在正文里还有大量别的用途——标题、术语、反讽、译者按、
      以及精读者自造的框架名。实测（两本真书）：全篇引号口径 68% / 74.8%，其中
      「03 逐字」只覆盖 C 口径的 29%，未命中项大量是标题与框架名，人被一堆假问题淹没；
      而笔记里唯一**声称是原书原话**的地方就是这一小节。据 C 口径实测 92.9% / 91.8%，
      未命中项可逐条归因（改写 / 加注 / 03 残留 / 笔记错字）。
    小节结束判据：标题行（#）、另一个加粗小节名（**…**）、分隔线（---）。
    """
    out, on = [], False
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if _CITE_SECTION_RE.match(s):
            on = True
            continue
        if not on:
            continue
        if s.startswith("#") or s.startswith("---") or \
                re.match(r"^\*\*[^*]{1,30}\*\*\s*[:：]?\s*$", s):
            on = False
            continue
        if s.startswith(">"):
            out.append((i, s))
    return out


def _best_alignment(frag, hay, max_hits=30):
    """在 hay 中找与 frag 最接近的等长片段 → (相似度, 该片段原文, 差异描述)。

    取 frag 上若干长 8 字的锚子串（最多 7 个），各自在 hay 中定位，以命中点为窗口起点
    反推 frag 在 hay 中的落位，再算 SequenceMatcher 相似度。这样 1–3 字之差的
    「笔记对、书里有残留」能被抓住，而改写/加注/编造自然落到低相似度。
    纯 difflib 全文比对在 50 万字底本上不可行（每次重建索引），故先锚定再局部比。
    """
    import difflib
    n = len(frag)
    if n < 6 or not hay:
        return 0.0, "", "", 999
    # 锚长随引文长度自适应：短引文若拿整句当锚，整句一旦差一个字就必然 0 候选 → 不可判。
    # n<12 时降到半长（≥4 字）锚，才能定位到「只差一个字」的那个窗口。
    L = 8 if n >= 12 else max(4, n // 2)
    step = max(1, n // 6)
    best_r, best_w = 0.0, ""
    seen = set()
    for i in range(0, n - L + 1, step):
        sub = frag[i:i + L]
        pos = hay.find(sub)
        cnt = 0
        while pos >= 0 and cnt < max_hits:
            st = pos - i
            if st >= 0 and st not in seen:
                seen.add(st)
                win = hay[st:st + n]
                if len(win) >= max(6, n - 3):
                    r = difflib.SequenceMatcher(None, frag, win).ratio()
                    if r > best_r:
                        best_r, best_w = r, win
            cnt += 1
            pos = hay.find(sub, pos + 1)
    if not best_w:
        return best_r, best_w, "", 999
    ops, net = [], 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, frag, best_w).get_opcodes():
        if tag == "equal":
            continue
        a, b = frag[i1:i2], best_w[j1:j2]
        net += max(len(a), len(b))
        if len(ops) < 3:
            ops.append(f"笔记「{a or '∅'}」/ 03「{b or '∅'}」")
    return best_r, best_w, "；".join(ops), net


def citation_verbatim_scan(work, notes, clean_text=None, raw_text=None):
    """核「关键原句摘录」能否在 03 中找到（C 口径），四类判定。

    返回 dict：{state, total, notes_files, ok, raw_only, suspected, none, variant,
               items, clean_src, raw_src}
      state = "ok"（有小节样本） | "no_section"（无对象可查）
      variant = 异体归一后逐字命中的未命中条数（**归因专用，不计入四类与逐字率**）
      items 每条：{file, line, quote, status, ratio, detail, variant, variant_pairs}
        ✅ ok        —— 全片段在 03 干净正文逐字命中
        ⚠️ raw_only  —— 03 不命中、原始底本（fulltext_raw.txt）命中：笔记引的是纠错前形态，
                        03 已改。须核该处改动是否在 04 登记，并把笔记同步为更正后的字。
        ⚠️ suspected —— 两源都不命中，但 03 有高相似片段（≥ SUSPECT_RATIO）：疑似 03 残留错字，
                        或笔记抄错一字。给出 03 原文供人核，**不自动定罪**。
        ❌ none      —— 均无且相似度低：改写 / 加注 / 编造，须人核。
    四类都不是「自动判定书错」：本项只报告，不阻断。
    """
    SUSPECT_RATIO = 0.88
    if clean_text is None:
        p = os.path.join(work, "fulltext_clean.txt")
        clean_text = read_text_cn(p) if os.path.isfile(p) else ""
    if raw_text is None:
        p = os.path.join(work, "fulltext_raw.txt")
        raw_text = read_text_cn(p) if os.path.isfile(p) else ""
    n_clean = normalize_citation_text(clean_text)
    n_raw = normalize_citation_text(raw_text)
    # 数字容错：03 带页码全文里，页末页码/脚注号常被卷入句内（「并封 340 为忠王」），
    # 把一句完整引文切成两半。**只在「底本一侧多出数字」时容忍**：笔记不含数字、
    # 而去数字后能在 03 中逐字命中 → 记为命中并注明「03 夹入数字」。
    # 反向不容忍——笔记自己的年份/数目与底本不一致时照旧判未命中，那是实质差异。
    n_clean_nd = re.sub(r"\d+", "", n_clean)
    n_raw_nd = re.sub(r"\d+", "", n_raw)
    # 注本补充口径（2026-10-28）：注本的 fulltext_clean.txt 仍保留 〖注〗/〖校〗 内联，
    # 摘录一旦跨过「注插入处」就被切成两段，从而被误判为「疑似残留 / 均无」（实测《资治通鉴》
    # 一书的 ❌ 栏里绝大多数皆此因：03 侧显示「注被皮义翻注」夹在句中）。
    # 故另建「净正文池」（剥注剥校）作**补充命中源**：只增命中、不减命中，不改判定次序，
    # 也不改 n_clean / raw 的任何比较语义。无注校标记时置空，_hit 自然恒不命中。
    _body_src = re.sub(r"〖注〗.*?〖/注〗", "", clean_text, flags=re.S)
    _body_src = re.sub(r"〖校〗.*?〖/校〗", "", _body_src, flags=re.S)
    n_body = normalize_citation_text(_body_src) if _body_src != clean_text else ""
    n_body_nd = re.sub(r"\d+", "", n_body)

    def _hit(f, hay, hay_nd):
        if f in hay:
            return True
        return bool(f) and not re.search(r"\d", f) and f in hay_nd

    def _hit_any(f):
        """03 干净正文 或 净正文（剥注剥校）任一命中即算命中。"""
        return _hit(f, n_clean, n_clean_nd) or _hit(f, n_body, n_body_nd)

    # 异体字差归因池（v2.7.3）：折合后的正文只供未命中项二次复比，
    # 不改 _hit_any、不改 status、不改四类计数、不计入逐字率。
    n_clean_v, _ = normalize_citation_variants(n_clean)
    n_raw_v, _ = normalize_citation_variants(n_raw)
    n_body_v, _ = normalize_citation_variants(n_body)
    n_clean_v_nd = re.sub(r"\d+", "", n_clean_v)
    n_raw_v_nd = re.sub(r"\d+", "", n_raw_v)
    n_body_v_nd = re.sub(r"\d+", "", n_body_v)

    def _variant_attribution(frags_all):
        """→ (异体归一后是否逐字命中, 笔记侧出现的「异体/标准」字对串)。"""
        pairs, folded = [], []
        for f in frags_all:
            vf, ps = normalize_citation_variants(f)
            folded.append(vf)
            for p in ps:
                if p not in pairs:
                    pairs.append(p)
        if not pairs:
            return False, ""
        hit = all(_hit(f, n_clean_v, n_clean_v_nd)
                  or _hit(f, n_body_v, n_body_v_nd)
                  or (bool(n_raw_v) and _hit(f, n_raw_v, n_raw_v_nd))
                  for f in folded)
        return hit, "、".join(pairs)

    ell = re.compile(r"……|\.\.\.|…")
    items = []
    q_files = 0
    for nf in notes:
        try:
            t = read_text_cn(nf)
        except Exception:
            continue
        rows = extract_quote_section(t)
        if rows:
            q_files += 1
        for ln, raw_line in rows:
            q = _strip_citation_quotes(_strip_citation_anchor(raw_line.lstrip(">").strip()))
            if not q:
                continue
            frags = [normalize_citation_text(x) for x in ell.split(q)]
            frags = [f for f in frags if len(f) >= 4]
            if not frags:
                continue
            miss_clean = [f for f in frags if not _hit_any(f)]
            if not miss_clean:
                strict = all(f in n_clean or f in n_body for f in frags)
                items.append({"file": os.path.basename(nf), "line": ln, "quote": q,
                              "status": "ok", "ratio": 1.0,
                              "detail": "" if strict else "03 该处夹入数字（疑页码/脚注混入正文），已按逐字核过"})
                continue
            v_hit, v_pairs = _variant_attribution(frags)
            if n_raw and all(_hit(f, n_raw, n_raw_nd) for f in frags):
                # 方向未知：raw 有而 03 无，可能是①03 已按台账把这处改对了（笔记该同步），
                # 也可能是②03 把这处改坏了（台账错 / 兜底回退误伤）。故必须把 03 实际
                # 长什么样摆出来——东方主义「吉林人民出版社」在 03 成了「吉林版社人民出」，
                # 若只写「笔记引的是纠错前形态」，人就永远看不见 03 的乱序。
                rd, rdesc, rnet = 0.0, "", 999
                for f in frags:
                    r2, _w2, d2, n2 = _best_alignment(f, n_clean_nd)
                    if r2 > rd:
                        rd, rdesc, rnet = r2, d2, n2
                det = ("03 未命中、原始底本命中。03 与底本此处不同，方向须对照 04 登记判断："
                       "①台账已纠正→同步笔记；②03 改坏→修 03")
                if rdesc:
                    det += f"（{rdesc}）"
                items.append({"file": os.path.basename(nf), "line": ln, "quote": q,
                              "status": "raw_only", "ratio": rd, "detail": det,
                              "variant": v_hit, "variant_pairs": v_pairs})
                continue
            worst_r, worst_desc, worst_net, worst_len = 1.0, "", 999, 1
            for f in miss_clean:
                # 对齐走「去数字」版：03 句内夹的页码会把窗口整体挤偏，用原版对齐
                # 会把「只差一个衍字」误判成低相似（62.md 实况：夹入 340 后 0.88→0.96）。
                r, _w, d, net = _best_alignment(f, n_clean_nd)
                if r < worst_r:
                    worst_r, worst_desc, worst_net, worst_len = r, d, net, len(f)
            # 「笔记加注」二次判定：剥掉圆括号内说明后若能逐字命中，说明差的不是书，是注。
            # 单列出来是为了让 ❌ 那一栏里的人一眼分清「改写/编造」与「只是加了句注」。
            deanno = [normalize_citation_text(re.sub(r"[（(][^（）()]*[）)]", "", x))
                      for x in ell.split(q)]
            deanno = [x for x in deanno if len(x) >= 4]
            anno = ("；剥圆括号注后逐字命中（属笔记加注，非编造）"
                    if deanno and all(_hit_any(x) for x in deanno) else "")
            # 双判据：相似度高 **且** 净差异 ≤3 字才算「疑似残留」。
            # 只看相似度会让长句改写（改了几处但整体比例仍高）混进残留栏；
            # 净差异字数才是「像不像同一句只差几个字」的直接度量。
            # 双判据：净差异 ≤3 字 **且**（相似度高 或 差异占比 ≤1/7）。
            # 只看相似度会对短引文不公：8 字句差 1 字 ratio 只有 0.875，落在阈值外，
            # 而它恰恰是最典型的「一个错字」；长句改写即使改 4 处比例仍高，须靠净差字数挡住。
            if worst_net <= 3 and (worst_r >= SUSPECT_RATIO or worst_net * 7 <= worst_len):
                items.append({"file": os.path.basename(nf), "line": ln, "quote": q,
                              "status": "suspected", "ratio": worst_r,
                              "detail": worst_desc,
                              "variant": v_hit, "variant_pairs": v_pairs})
            else:
                items.append({"file": os.path.basename(nf), "line": ln, "quote": q,
                              "status": "none", "ratio": worst_r,
                              "detail": (worst_desc + anno).strip("；") or "无可对齐片段（改写或过短），须人核",
                              "variant": v_hit, "variant_pairs": v_pairs})

    def cnt(s):
        return sum(1 for x in items if x["status"] == s)

    return {
        "state": "ok" if items else "no_section",
        "total": len(items), "notes_files": len(notes), "quote_files": q_files,
        "ok": cnt("ok"), "raw_only": cnt("raw_only"),
        "suspected": cnt("suspected"), "none": cnt("none"),
        "variant": sum(1 for x in items if x.get("variant")),
        "items": items,
        "clean_src": "fulltext_clean.txt" if clean_text else "(缺)",
        "raw_src": "fulltext_raw.txt" if raw_text else "(缺)",
    }


def citation_verbatim_report(scan, work, path=None):
    """把四类明细写成 markdown 报告（默认 work/citation_verbatim_report.md），供人逐条核。"""
    L = ["# 引文逐字率（C 口径：关键原句摘录）", "",
         f"- 扫描笔记 {scan['notes_files']} 份，其中含「关键原句摘录」小节 {scan['quote_files']} 份",
         f"- 待核条目 **{scan['total']}** 条；比对源：{scan['clean_src']} ∪ {scan['raw_src']}",
         f"- ✅ 03 逐字 **{scan['ok']}**｜⚠️ 仅 raw **{scan['raw_only']}**"
         f"｜⚠️ 03 疑似残留 **{scan['suspected']}**｜❌ 均无 **{scan['none']}**", "",
         f"- 异体字差归因 **{scan.get('variant', 0)}** 条（见第五节；**不计入逐字率**，"
         f"仅助人核分辨「要改笔记」与「底本原形、不用管」）", "",
         "> 四类都不是对书的自动判决：本项只报告，不阻断。判定口径见 SKILL §6.1。",
         "> 异体归一复比**不参与**逐字命中判定；底本原形一律保留，不自动改字。", ""]
    titles = [("suspected", "一、⚠️ 03 疑似残留（笔记与 03 高度相似但差几字，须人核）"),
              ("raw_only", "二、⚠️ 仅原始底本命中（03 已改，笔记仍是旧形态）"),
              ("none", "三、❌ 两源均无（改写 / 加注 / 编造，须人核）"),
              ("ok", "四、✅ 03 逐字命中")]
    for st, title in titles:
        rows = [x for x in scan["items"] if x["status"] == st]
        L += [f"## {title}", ""]
        if not rows:
            L += ["（无）", ""]
            continue
        L += ["| # | 出处 | 笔记原文 | 相似度 | 03 / 底本对照 |", "|---|---|---|---|---|"]
        for i, x in enumerate(rows, 1):
            det = (x["detail"] or "").replace("|", "\\|")
            if x.get("variant"):
                det = f"〔异体字差·见第五节〕{det}"
            q = x["quote"][:80].replace("|", "\\|")
            rr = f"{x['ratio']:.2f}" if st != "ok" else "—"
            L.append(f"| {i} | `{x['file']}:{x['line']}` | 「{q}」 | {rr} | {det} |")
        L.append("")
    # 第五节（v2.7.3）：四类分栏之外的归因节。只列异体归一后逐字命中的未命中项，
    # 不改任一 status、不改四类计数、不改逐字率——它是人核分类栏，不是第五档匹配。
    v_rows = [x for x in scan.get("items", []) if x.get("variant")]
    L += ["## 五、异体字差归因（非抄错，不计入逐字率）", ""]
    if not v_rows:
        L += ["（无）", ""]
    else:
        L += ["| # | 出处 | 笔记原文 | 笔记侧异体字对 | 原判定 | 归一后 |",
              "|---|---|---|---|---|---|"]
        for i, x in enumerate(v_rows, 1):
            q = x["quote"][:80].replace("|", "\\|")
            L.append(f"| {i} | `{x['file']}:{x['line']}` | 「{q}」 | "
                     f"{x.get('variant_pairs', '')} | {x['status']} | 逐字命中 |")
        L.append("")
        L += ["> 上列条目按底本原形判定为未逐字命中，但把异体字折合后可在 03／底本逐字找到。"
              "属**字形差不是抄错**：底本原形保留、不做替换型补丁；是否把笔记改成底本字形由人核决定。", ""]
    path = path or os.path.join(work, "citation_verbatim_report.md")
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(L) + "\n")
    except Exception:
        pass
    return path


def citation_verbatim_summary(work, notes, clean_text=None, raw_text=None):
    """引文逐字率的**如实**一行结论（供审计报告「引文逐字率」字段）。

    三态，与 reading_coverage_summary 同风格：没有「关键原句摘录」小节时明写
    「未执行」，**绝不写 0%**——0% 会被读成「有对象且全错」，而实情是「没对象可查」。
    """
    try:
        scan = citation_verbatim_scan(work, notes, clean_text, raw_text)
    except Exception as e:
        return f"— 无法判定：引文核查失败（{e}）；**本项未执行，不代表通过**"
    if scan["state"] == "no_section":
        return (f"— **未执行**：{scan['notes_files']} 份笔记均无「关键原句摘录」小节，"
                f"本项无对象可查（不代表通过）")
    citation_verbatim_report(scan, work)
    pct = scan["ok"] / scan["total"] * 100 if scan["total"] else 0.0
    seg = [f"✅ 03 逐字 {scan['ok']}（{pct:.1f}%）"]
    if scan["raw_only"]:
        seg.append(f"⚠️ 仅 raw {scan['raw_only']}")
    if scan["suspected"]:
        seg.append(f"⚠️ 03 疑似残留 {scan['suspected']}")
    if scan["none"]:
        seg.append(f"❌ 均无 {scan['none']}")
    v_note = (f"；另异体字差 {scan['variant']} 条仅作归因、不计入上列四类与逐字率"
              if scan.get("variant") else "")
    return (f"{scan['total']} 条：" + "｜".join(seg)
            + "（明细见 work/citation_verbatim_report.md；四类均不阻断，须人核"
            + v_note + "）")


def note_anchor_range_report(compiled_notes, chapters, kind="SEC"):
    """各章笔记锚点是否落在对应篇区间——**按实算渲染**，不再无条件断言。

    01 头部原写死「各章笔记锚点均落入对应篇 SEC 区间」，实测这句从未被计算：
    笔记跨篇引用（第 3 章引第 1 章的 SEC）时结论仍写"均落入"，并与 00 的
    「零虚构：引文逐字 + 原书页锚」并列——把未核实的话写进权威交付件，比不写更坏。

    kind="SEC"（EPUB，锚写作（SEC idx=N））/ "PHYS"（PDF，锚写作 原书页N）。
    返回 (ok, offenders, display)；offenders = [(章号, 篇名, [越界锚...])]。
    """
    rx = re.compile(r"（SEC idx=(\d+)）" if kind == "SEC" else r"原书页[码]?\s*(\d+)")
    chap_rx = re.compile(r"^##\s*(\d+)[.、]", re.M)
    bounds = []
    def _as_int(v):
        try:
            return int(str(v).strip())
        except (TypeError, ValueError):
            return None

    for i, cc in enumerate(chapters):
        # 🟡锚点区间口径：笔记锚写作「原书页 N」（印页），故区间须取**印页区间**
        #   book_start/book_end，不能拿 phys_start 直接比——凡印页 = phys − k（k≠0）的书
        #   （前辅文占位导致偏移，如 phys 11 = 印页 1）会整章误报越界。
        #   缺印页区间（如 EPUB 无印页）时回退 phys，行为与旧版一致。
        # 🟡v2.3.1 多套印页体系：次章 book_start ≤ 本章 book_start 时（代译序印页 1–12
        #   之后正文从印页 1 重起这类双序列书），`next-1` 会算出退化区间（1−1=0），
        #   把本章全部合法引用锚逐条误报越界——《中国的历史脉动》第1章 9 个锚全遭
        #   误报即此型。此时改用本章自己的 book_end（由 phys_end 经 pagemap 推得）。
        bs = _as_int(cc.get("book_start"))
        if bs is not None:
            st = bs
            nx = _as_int(chapters[i + 1].get("book_start")) if i + 1 < len(chapters) else None
            en = (nx - 1) if (nx is not None and nx > st) else _as_int(cc.get("book_end"))
        else:
            st = cc.get("phys_start")
            nx = chapters[i + 1].get("phys_start") if i + 1 < len(chapters) else None
            en = (nx - 1) if isinstance(nx, int) else None
        bounds.append((cc.get("no"), cc.get("name", ""), st, en))
    cited = {}      # 章号 -> [(锚值, 锚点后 40 字上下文)]
    for txt in compiled_notes:
        marks = [(m.start(), int(m.group(1))) for m in chap_rx.finditer(txt)]
        for j, (pos, no) in enumerate(marks):
            end = marks[j + 1][0] if j + 1 < len(marks) else len(txt)
            for am in rx.finditer(txt[pos:end]):
                cited.setdefault(no, []).append(
                    (int(am.group(1)), txt[pos + am.start(): pos + am.end() + 40]))
    # 🟡跨篇声明豁免（2026-10-11）：笔记对越出本章篇区间的引用会**写明来源章**
    #   （如「（原书页 33，属第二章，此处为机构职官主题的跨章归纳）」）。此类锚点已如实
    #   标注，正合本项「跨篇引用须在笔记里写明」之要求；若仍计为 offender，则该要求
    #   永远无法满足（工具只报不认）。故锚点上下文含「属/见/详/参见/引自 + 第N章」者豁免。
    decl_rx = re.compile(r"(属|见|详|参见|引自)\s*第[一二三四五六七八九十百零〇\d]+章")
    offenders, checked, exempted = [], 0, 0
    for no, name, st, en in bounds:
        if st is None:
            continue
        items = cited.get(no)
        if not items:
            continue
        checked += 1
        hard = set()
        for v, ctx in items:
            if v < st or (en is not None and v > en):
                if decl_rx.search(ctx):
                    exempted += 1
                else:
                    hard.add(v)
        if hard:
            offenders.append((no, name, sorted(hard)))
    tail = f"；其中 {exempted} 处越界锚已在笔记中写明来源章、已豁免" if exempted else ""
    # 单位按体系取词：EPUB 分「篇」，PDF 分「章」。原版统一写「篇」，PDF 路径的结论读着别扭，
    # 且这段文字会原样进 01 头部与 00 第五节（对外交付件），措辞须与实际结构一致。
    unit = "篇" if kind == "SEC" else "章"
    if not checked:
        return True, [], "各章笔记未解析出区间锚点，本项未核验（须人工复核笔记锚点）"
    if not offenders:
        return True, [], f"已核验 {checked} 章：各章笔记锚点均落入对应{unit}区间{tail}"
    return False, offenders, (
        f"已核验 {checked} 章，**{len(offenders)} 章锚点越出本{unit}区间**（"
        + "；".join(f"第{no}章 {name} 越界锚 {bad}" for no, name, bad in offenders[:5])
        + f"）：跨{unit}引用须在笔记里写明（「属第N章」等），不得笼统称「均落入」{tail}")


# ── 图表与征引文献清单（Q14，2026-11-29）──────────────────────────────
#
# 为什么单列：03 里表格上万行、图引用上万处，全埋在正文里。写讲稿要查「某战役的
# 兵力表在哪一页」「这本书引了哪些一手史料」，翻正文找不动；而这两样恰恰是
# 精读产物里**最像检索工具**的东西——读者要的不是又一次叙述，是索引。
#
# 边界：只做抽取与索引，不做判定。表重建得好不好、书目条目齐不齐，归人核。
# 抽取全部用形态判据（表＝连续管道行；书目＝独立标题行 + 条目形态行），不猜语义——
# 猜错的清单比没有清单更坏，因为它会被当成书的内容引用。
#
# 时序：清单一律从**交付目录的 03** 抽（那是权威底本），不从 work/fulltext_struct 抽；
# 抽完把 03 的 sha256 记进 json，assemble 渲染时复核——03 改过而清单没重跑，
# 页号就是旧页号，必须当场报出来，不能静默沿用。

INV_JSON = "inventory.json"
INV_MD = "inventory.md"
INV_SCRIPT = "10_inventory.py"

_INV_ANCHOR_RE = re.compile(
    r"<<<(?:PAGE\s+phys=(\d+)(?:\s+book=(\d+|None))?|SEC\s+idx=(\d+))[^>]*>>>")
_PIPE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_PIPE_SEP_RE = re.compile(r"^\s*\|(?:\s*:?-{2,}:?\s*\|)+\s*$")
_HTML_TABLE_RE = re.compile(r"<table\b[^>]*>.*?</table>", re.S | re.I)
_IMG_RE = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"'][^>]*>|!\[([^\]]*)\]\(([^)\s]+)")
_CAP_TABLE_RE = re.compile(r"^(?:\*\*)?\s*表\s*[0-9０-９一二三四五六七八九十百]+"
                           r"(?:\s*[-－—.．·]\s*[0-9０-９一二三四五六七八九十百]+)?")
_CAP_FIG_RE = re.compile(r"图\s*[0-9０-９一二三四五六七八九十百]+"
                         r"(?:\s*[-－—.．·]\s*[0-9０-９一二三四五六七八九十百]+)?")

# 书目节标题：只认**整行等于**这些词（可带 # 前缀或加粗）。正文里「参见参考文献」不匹配。
# 「书目」放最后：交替式按顺序匹配，长词在前才不会只吃掉后缀。
_BIB_TITLE_RE = re.compile(
    r"^(?:#{1,6}\s*)?(?:\*\*)?\s*(主要参考文献|参考文献|征引书目|引用书目|主要参考书目|参考书目|"
    r"征引文献|引用文献|selected\s+bibliography|bibliography|references|works\s+cited|书目)"
    r"\s*(?:\*\*)?\s*[:：]?\s*$", re.I)
# 中文条目：可选列表符/序号 + 《书名》
# 中文条目两种常见起法：`《书名》，作者，出版` 与 `作者：《书名》，出版`（后者见《孙子兵法》
# 的「李零：《兵以诈立》，中华书局2006年版」）。前置的作者串限 20 字且不含句读——上限只为挡住
# 明显是句子的前缀（「本书第三章所述内容见」），真正拦正文靠下面的**引用证据**判据。
_BIB_CN_RE = re.compile(
    r"^(?:[-*]\s*)?(?:[（(]?\d{1,3}[）).、]?\s*|[①-⑳]\s*)?"
    r"(?:([^，。；：、]{1,20})[：:]\s*)?(《[^》]{1,80}》)(.*)$")
# 年份：不能用 `\b`——汉字也是 word 字符，「商务印书馆2001年版」里数字与汉字之间没有边界，
# `\b2001\b` 一个都匹配不到（初版实测 year 全空）。改用「前后不是数字」断言，中英通用。
_BIB_EN_YEAR_RE = re.compile(r"(?<!\d)(1[5-9]\d{2}|20\d{2})(?!\d)")
_BIB_AUTHOR_RE = re.compile(r"(?:著|编著|主编|编|译|校|校注|整理|注|撰)$")
_BIB_PUB_RE = re.compile(r"出版社|书局|印书馆|出版公司|大学出版社|文献出版社|古籍出版社|"
                         r"人民出版社|三联|书店|书社|Press|Publishing|Publisher", re.I)
# 页码字段也算引用证据：`第110页`、`pp.226-259`。脚注体例的书目条目常常只有作者+书名+页码，
# 没有出版项也没有年份，若不认页码，`13.李济：《东北史纲》,…pp.226-259。` 会被当成正文误杀。
_BIB_PAGE_RE = re.compile(r"第\s*[0-9一二三四五六七八九十百]+\s*[-－—~～]?\s*[0-9一二三四五六七八九十百]*\s*页"
                          r"|pp?\.\s*\d+", re.I)
# 英文条目：`姓氏, 名` 起头（`Betancourt, Philip.` / `Barrett, John C., and …`）。
# **只认这个形态**——初版判据是「大写起头 + 含年份 + 有逗号」，实测把正文段落一并吞进来：
# 《Oxford Handbook of the Bronze Age Aegean》的 BIBLIOGRAPHY 节抽到 2,516 条，
# 其中大半是夹着 `(Betancourt 1985)` 这类夹注的叙述句。
_BIB_EN_HEAD_RE = re.compile(
    r"^(?:[-*]\s*)?(?:\[\d+\]\s*)?[A-Z][\w'’\-\.]*(?:[ \-][A-Z][\w'’\-\.]*)?,\s*(?:[A-Z]\.|[A-Z][a-z])")


def _inv_line_starts(text):
    """每行起点偏移（与 text.split("\\n") 的行一一对应）。"""
    return [0] + [m.end() for m in re.finditer("\n", text)]


def inv_anchor_index(text):
    """页锚索引 [(pos, 标签)]；标签 PDF 写「phys/原书页」，EPUB 写「SEC N」。"""
    out = []
    for m in _INV_ANCHOR_RE.finditer(text):
        phys, book, sec = m.group(1), m.group(2), m.group(3)
        if sec is not None:
            lab = f"SEC {sec}"
        elif book and book != "None":
            lab = f"{phys}/{book}"
        else:
            lab = f"{phys}/—"
        out.append((m.start(), lab))
    return out


def _inv_where(anchor_pos, anchor_labs, pos):
    """位置 → 所属页标签（取不超过该位置的最后一个锚）。"""
    i = bisect.bisect_right(anchor_pos, pos) - 1
    return anchor_labs[i] if i >= 0 else "—"


def _is_bib_group_heading(s):
    """书目节内的**分组小标题**：单字母（A/B/C…）或很短的类目名（中文著作/外文文献…）。

    为什么要单独认：中文书的书目常按拼音首字母分组（`## B`、`## C`），这些标题与
    「引用书目」同级，若按「同级标题即结束」划区间，第一节之后的条目全部丢失——
    实测《东晋南朝侨州郡县与侨流人口研究》即此型，它的 128 条书目分布在 20 多个字母组里。
    """
    t = s.lstrip("#").strip().strip("*").strip()
    if not t or len(t) > 16 or t.startswith("《"):
        return False
    if re.fullmatch(r"[A-Za-zΑ-Ωα-ω]", t):
        return True
    return bool(re.match(r"^(?:中文|外文|英文|日文|西文|专著|论文|史料|文献|报刊|档案|资料|著作|论文类|图书)", t))


def _parse_bib_item(s):
    """单行书目条目 → (form, {title, author, pub, year, raw})；不认形态返回 (None, None)。

    **解析失败不猜**：认不出作者/出版就留空，整行原文照录（raw）——书目条目的价值
    首先在「这本书引了什么」，拆字段是加分项，拆错会让人按错的作者去查。
    """
    m = _BIB_CN_RE.match(s)
    if m:
        lead, title, rest = (m.group(1) or "").strip(), m.group(2), m.group(3)
        parts = [p.strip(" ．。;；") for p in re.split(r"[，,]", rest) if p.strip(" ．。;；")]
        author = next((p for p in parts if _BIB_AUTHOR_RE.search(p)), "") or lead
        pub = next((p for p in parts if _BIB_PUB_RE.search(p)), "")
        ym = _BIB_EN_YEAR_RE.search(rest)
        year = ym.group(1) if ym else ""
        if not pub and year:                     # 有些条目只写「中华书局1980年版」，已含 pub 词
            pub = next((p for p in parts if year in p), "")
        # 挡正文误入：无引用证据（出版项/年份/页码/著编译校）+ 长句（>55 字）+ 句末标点，三者同时成立才拒。
        # 为什么这么窄：古籍书目本就只写「（唐）姚思廉：《陈书》」，没有出版项也没有年份，
        # 若只按「有无证据」一刀切，实测 393 本里误杀 374 行、其中大半是真条目
        # （《中国历史地貌与古地图研究》整个引用书目都是「（朝代）作者：《书名》」形态）。
        # 只拒长到不可能是条目的句子。
        if not (pub or year or _BIB_AUTHOR_RE.search(author or "") or _BIB_PAGE_RE.search(rest)):
            if len(s) > 55 and re.search(r"[。！？]\s*$", s):
                return None, None
        return "cn", {"title": title, "author": author, "pub": pub, "year": year, "raw": s}
    # 英文条目：`姓氏, 名` 起头，年份须在前 90 字符（正文夹注的年份常在中后段）
    if len(s) >= 20 and _BIB_EN_HEAD_RE.match(s):
        ym = _BIB_EN_YEAR_RE.search(s[:90])
        if ym:
            return "en", {"title": "", "author": "", "pub": "", "year": ym.group(1), "raw": s}
    return None, None


def build_inventory(text, md_name="", md_sha256=""):
    """从 03 正文抽取表 / 图 / 征引书目 → dict（含 03 指纹，供 assemble 复核时效）。"""
    lines = text.split("\n")
    n = len(lines)
    starts = _inv_line_starts(text)
    anchors = inv_anchor_index(text)
    apos = [a[0] for a in anchors]
    alabs = [a[1] for a in anchors]

    def _where_line(idx):
        return _inv_where(apos, alabs, starts[idx] if idx < len(starts) else len(text))

    # ---- 表 ----
    tables, i = [], 0
    while i < n:
        if not _PIPE_ROW_RE.match(lines[i]):
            i += 1
            continue
        j = i
        while j < n and _PIPE_ROW_RE.match(lines[j]):
            j += 1
        block = lines[i:j]
        if len(block) >= 2:                     # 单行管道串不成表
            has_sep = bool(_PIPE_SEP_RE.match(block[1]))
            header = block[0]
            data = block[2:] if has_sep else block[1:]
            # 单元格按「未转义的竖线」切：00b 重建的表会用 `\|` 表示单元格内的竖线，
            # 裸 split("|") 会把一个单元格切成两列，列数整列虚高。
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", header.strip().strip("|"))]
            cap = ""
            for k in range(i - 1, max(-1, i - 4), -1):   # 只查最近的非空行
                s = lines[k].strip().strip("*").strip()
                if not s:
                    continue
                if _CAP_TABLE_RE.match(s):
                    cap = s[:60]
                break
            tables.append({"kind": "pipe", "line": i + 1, "where": _where_line(i),
                           "rows": len(data), "cols": len(cells),
                           "hmax": max((len(c) for c in cells), default=0),
                           "header": " / ".join(c for c in cells if c)[:70],
                           "caption": cap, "has_sep": has_sep})
        i = j
    # HTML 表（路径三 book_ocr 产出、06 图版页）
    for m in _HTML_TABLE_RE.finditer(text):
        seg = m.group(0)
        first_row = seg.split("</tr>")[0] if "</tr>" in seg else seg
        head_cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", first_row, re.S | re.I)
        head_txt = " / ".join(re.sub(r"<[^>]+>", "", c).strip() for c in head_cells if c.strip())[:70]
        tables.append({"kind": "html", "line": text.count("\n", 0, m.start()) + 1,
                       "where": _inv_where(apos, alabs, m.start()),
                       "rows": max(0, len(re.findall(r"<tr\b", seg, re.I)) - 1),
                       "cols": len(head_cells),
                       "hmax": max((len(re.sub(r"<[^>]+>", "", c)) for c in head_cells), default=0),
                       "header": head_txt or "（HTML 表，无表头单元格）",
                       "caption": "", "has_sep": True})
    tables.sort(key=lambda t: t["line"])

    # ---- 图 ----
    figures = []
    for m in _IMG_RE.finditer(text):
        if m.group(1):
            path, alt = m.group(1), ""
            am = re.search(r"alt\s*=\s*[\"']([^\"']*)[\"']", m.group(0), re.I)
            if am:
                alt = am.group(1).strip()
        else:
            path, alt = m.group(3), (m.group(2) or "").strip()
        ln = bisect.bisect_right(starts, m.start())     # 1 起的行号
        cap = ""
        # 题注只在**上一行 / 下一行**找：本行是图本身（`![]()` 或 `<img>`），
        # 拿本行当题注会把 markdown 源码整段抄进清单（实测输出 `![图 2-1 …](fig/…png)`）。
        for k in (ln - 2, ln):
            if 0 <= k < n:
                cm = _CAP_FIG_RE.search(lines[k])
                if cm:
                    cap = lines[k].strip()[cm.start():][:60]
                    break
        # 邻近文本：图题多半在图上一行或下一行，但 book_ocr 常只给 alt="Image"。
        # 抽上一行非空、非图、非 anchor 的文字，给读者一个「这幅图在讲什么」的把手。
        near = ""
        for k in range(ln - 2, max(-1, ln - 6), -1):
            s = lines[k].strip()
            # 短残片（「…品院局」这类 OCR 碎片）当上下文只会添噪声，宁缺
            if len(s) < 8 or s.startswith("<") or s.startswith("<<<") or _IMG_RE.search(s):
                continue
            near = s[:40]
            break
        figures.append({"line": ln, "where": _inv_where(apos, alabs, m.start()),
                        "path": path, "alt": alt, "caption": cap, "near": near})

    # ---- 征引书目 ----
    # 划区间的两个坑：① 内部分组小标题（`## B`、`## 中文著作`）与书目节同级，
    # 一刀切「同级标题即结束」会让《东晋南朝侨州郡县》这类按拼音字母分组的书一条都抽不到；
    # ② 无 `#` 前缀的书目节（裸行标题）没有结束标记，会一路扫到文件末。
    # 故：分组小标题放行，非分组标题截断，另以「连续 40 行无条目」兜底收尾。
    bib, i = [], 0
    while i < n:
        s0 = lines[i].strip()
        if not _BIB_TITLE_RE.match(s0):
            i += 1
            continue
        level = len(s0) - len(s0.lstrip("#")) if s0.startswith("#") else 0
        j, miss = i + 1, 0
        while j < n:
            s = lines[j].strip()
            if level and s.startswith("#") and (len(s) - len(s.lstrip("#"))) <= level:
                if _is_bib_group_heading(s):
                    j += 1
                    continue
                break
            if not s:
                j += 1
                continue
            if _is_bib_group_heading(s):
                j += 1
                continue
            form, _ = _parse_bib_item(s)
            if form:
                miss = 0
            else:
                miss += 1
                if miss > 40:
                    break
            j += 1
        items = []
        for k in range(i + 1, j):
            s = lines[k].strip()
            if not s or s.startswith(">") or s.startswith("<"):
                continue
            form, item = _parse_bib_item(s)
            if form:
                items.append(dict(item, form=form, line=k + 1))
        if items:                                   # 空节（只有标题没条目）不收
            bib.append({"title": s0.lstrip("#").strip().strip("*").strip(),
                        "line": i + 1, "where": _where_line(i),
                        "items": items})
        i = j

    n_cn = sum(1 for b in bib for it in b["items"] if it["form"] == "cn")
    n_pub = sum(1 for b in bib for it in b["items"] if it["pub"])
    return {
        "md": md_name, "md_sha256": md_sha256, "chars": len(text), "lines": n,
        "tables": tables, "figures": figures, "bib": bib,
        "stats": {"tables": len(tables),
                  "figures": len(figures),
                  "tbl_html": sum(1 for t in tables if t.get("kind") == "html"),
                  "bib_sections": len(bib),
                  "bib_items": sum(len(b["items"]) for b in bib),
                  "bib_cn": n_cn, "bib_parsed_pub": n_pub},
    }


def inventory_section_md(inv, *, max_tables=120, max_figures=80, max_bib=600):
    """把清单渲染成 00 的第七节（两路径共用）。"""
    st = inv.get("stats", {})
    out = ["## 七、图表与征引文献清单", ""]
    out.append(f"> 表 {st.get('tables', 0)} 个（其中 HTML 表 {st.get('tbl_html', 0)} 个）· "
               f"图 {st.get('figures', 0)} 幅 · 征引文献 {st.get('bib_items', 0)} 条"
               f"（分 {st.get('bib_sections', 0)} 节，其中 {st.get('bib_parsed_pub', 0)} 条解析出出版项）。")
    out.append("> 本清单是**位置索引**，不是内容摘要：表的内容在 03 对应页，书目条目按原文照录。")
    out.append("")

    # 7.1 表
    out.append("### 7.1 表格")
    out.append("")
    if inv["tables"]:
        out.append("| # | 页（phys/原书页） | 行×列 | 表头 | 表题 |")
        out.append("|---|---|---|---|---|")
        for k, t in enumerate(inv["tables"][:max_tables], 1):
            # 「疑似错列」是**形态事实的判断**：列多（≥8）、行少（≤4）、且表头单元格超长（>40 字），
            # 三样同时成立，几乎只能是原书合并单元格/竖排被 OCR 拉平成管道表（实测《东晋南朝
            # 侨州郡县》第 17–21 表即此型，表头写满整段地名）。标出来是为了提醒：这些表不能
            # 直接引用，须回原图看。不改 03，也不判「书错」。
            bad = (t["cols"] >= 8 and t["rows"] <= 4 and t.get("hmax", 0) > 40)
            flag = "" if t["has_sep"] else " ⚠️无表头线"
            if bad:
                flag += " ⚠️疑似错列"
            out.append(f"| {k} | {t['where']} | {t['rows']}×{t['cols']}{flag} | "
                       f"{esc_cell(t['header'])} | {esc_cell(t['caption'] or '—')} |")
        if len(inv["tables"]) > max_tables:
            out.append(f"| … | | | | 另 {len(inv['tables']) - max_tables} 个，见 `{INV_MD}` |")
        if any((not t["has_sep"]) or (t["cols"] >= 8 and t["rows"] <= 4 and t.get("hmax", 0) > 40)
               for t in inv["tables"]):
            out.append("")
            out.append("> 标记含义：「⚠️无表头线」= 缺 `|---|` 分隔行，可能不是表而是竖排文本被拉平；"
                       "「⚠️疑似错列」= 列多、行少且表头单元格超长，多半是原书合并单元格／竖排被 OCR "
                       "拉平成管道表，**引用前须回原图核对**。两者都只报形态事实，不判书错。")
    else:
        out.append("未识别到表格（本书正文无管道表/HTML 表；若书里确有表，多半 OCR 成图，见 7.2）。")
    out.append("")

    # 7.2 图
    out.append("### 7.2 图")
    out.append("")
    if inv["figures"]:
        shown = inv["figures"][:max_figures]
        out.append("| # | 页（phys/原书页） | 文件 | 题注 / 邻近文本 |")
        out.append("|---|---|---|---|")
        for k, f in enumerate(shown, 1):
            # 题注 > 有信息的 alt > 邻近文本。`alt="Image"` / `原表影像` 是 book_ocr 的默认值，
            # 当题注用等于没写（实测《中国通史》49 幅图题注列全是「Image」）。
            alt = f["alt"] if f["alt"] and f["alt"].lower() not in ("image", "img", "picture", "图片") else ""
            note = f["caption"] or (alt and f"〔{alt}〕") or (f.get("near") and f"…{f['near']}") or "—"
            out.append(f"| {k} | {f['where']} | `{esc_cell(f['path'])}` | {esc_cell(note)} |")
        if len(inv["figures"]) > max_figures:
            rest = inv["figures"][max_figures:]
            by_page = defaultdict(int)
            for f in rest:
                by_page[f["where"]] += 1
            dist = "、".join(f"{p}:{c}" for p, c in list(by_page.items())[:40])
            out.append(f"| … | | | 另 {len(rest)} 幅（按页：{dist}{' …' if len(by_page) > 40 else ''}）|")
        out.append("")
        out.append("> 图文件是相对 03 所在目录的路径，核断链与补图见 §6.4 与 `check_book.py` 的图引用检查。")
    else:
        out.append("未识别到图引用（本书为纯文本交付，或图未嵌入 03）。")
    out.append("")

    # 7.3 征引文献
    out.append("### 7.3 征引文献（作者引用的史料与论著）")
    out.append("")
    if inv["bib"]:
        left = max_bib
        for s in inv["bib"]:
            out.append(f"**{esc_cell(s['title'])}**（{s['where']}，{len(s['items'])} 条）")
            out.append("")
            out.append("| # | 条目 | 作者 | 出版 |")
            out.append("|---|---|---|---|")
            for k, it in enumerate(s["items"][:max(0, left)], 1):
                name = it["title"] or it["raw"][:70]
                out.append(f"| {k} | {esc_cell(name)} | {esc_cell(it['author'] or '—')} | "
                           f"{esc_cell(it['pub'] or it['year'] or '—')} |")
            left -= len(s["items"])
            if left <= 0:
                out.append(f"| … | 其余条目超出本节显示上限（{max_bib} 条），见 `{INV_MD}` | | |")
                break
            out.append("")
        out.append("")
        out.append("> 书目条目按书末原文照录；作者/出版列解析自条目内的标点切分，"
                   "解析不出即写「—」并保留原文——**空列不代表原书缺项**。")
    else:
        out.append("未识别到征引书目节（本书无此类章节，或标题未被 OCR 保留；"
                   "书目本身可能是叙述式夹注，见 01 的脚注与引文）。")
    out.append("")
    return "\n".join(out) + "\n"


def inventory_section(work, out_dir, prefix="", *, text=None):
    """00 第七节的唯一入口。返回 (markdown, 是否需提示)。

    两种用法，**优先现算**：
      · `text` 给定（两路径 assemble 传刚生成的 03 正文）→ 现场抽取并落 `work/inventory.json`，
        清单与本次 03 恒同步，不存在过期问题。这是默认路径——否则「先 assemble 才有 03、
        先有 03 才能抽清单」会变成一个要跑两遍的死循环。
      · `text` 未给（单独渲染/补跑前预览）→ 读已有 json，并核 03 指纹时效。

    三态如实：① 既无 text 也无 json → 写明未抽取且给补跑命令（**不写「本书无图表」**）；
             ② 有清单但 03 已改（指纹不符）→ 照常渲染并加时效告警（页号可能失准）；
             ③ 正常 → 只渲染。
    """
    if text:
        md_name = f"{prefix}03_带页码全文.md" if prefix else ""
        sha = sha256_delivery03(out_dir, prefix) if os.path.isdir(out_dir) else ""
        inv = build_inventory(text, md_name=md_name, md_sha256=sha)
        try:
            import json as _j                      # 与包内既有写法一致：局部导入，不进顶层
            safe_write(os.path.join(work, INV_JSON),
                       _j.dumps(inv, ensure_ascii=False, indent=1) + "\n")
        except Exception as e:                  # noqa: BLE001 —— 落盘失败只影响补跑，不影响本节
            print(f"  ⚠️ 清单 json 落盘失败（{e}）；00 第七节照常生成，但 10_inventory.py 补跑时需重抽。")
        return inventory_section_md(inv), False

    p = os.path.join(work, INV_JSON)
    if not os.path.isfile(p):
        return ("## 七、图表与征引文献清单\n\n"
                f"本节未抽取：本次未运行 `{INV_SCRIPT}`（**不代表本书没有图表与征引书目**）。\n\n"
                f"补跑：`python scripts/{INV_SCRIPT} --work <work> --out <交付目录>`，再重跑 assemble。\n"), True
    try:
        inv = read_json_cn(p)
    except Exception as e:                      # noqa: BLE001 —— 坏文件只降级本节，不阻断交付
        return (f"## 七、图表与征引文献清单\n\n清单文件读取失败（{e}），本节未生成；"
                f"重跑 `{INV_SCRIPT}` 即可。\n"), True
    body = inventory_section_md(inv)
    warn = ""
    cur = sha256_delivery03(out_dir, prefix) if os.path.isdir(out_dir) else ""
    if cur and inv.get("md_sha256") and cur != inv["md_sha256"]:
        warn = (f"\n> ⚠️ 本清单抽取自旧版 03（sha256 不符）：03 已改动，页号可能失准。"
                f"重跑 `python scripts/{INV_SCRIPT} --work <work> --out <dir>` 后再 assemble。\n")
    return body + warn, bool(warn)


def sync_text_with_corrections(text, corr_files, *, work_dir=None):
    """把**已裁定的纠错台账**同步施加到派生文本（notes 编译后的 01/02 正文）。

    为什么必须有这一步（2026-10-05 审查 P0）：notes 由分章 Agent 在台账定稿前写成，
    援引的是**未修正**原文；03 经 apply_corrections 后已是干净正文。二者不同步就形成
    「错形孤岛」——01/02 里仍留着已被判定的错形（如「磨宋」「待臣」），拿 02 的名句
    去 03 grep 命中 0，「可检索 / 可回溯」契约在 01/02 上断裂；而错字清单复扫 / 补丁回放只扫 03，
    引文逐字率以 raw ∪ clean 为底本又能命中 raw，各检查对此无感（实测假通过）。

    故：用**同一份已裁定台账**把派生文本同步到与 03 一致的形态。这不是放宽标准，
    是把「03 是权威改正底本」这条既有契约真正贯彻到全部交付件。

    不参与同步的条目（保留原样，宁可留到错字清单复扫报警也不猜）：
      - silent:true（结构性删除：错乱表格 / 图版文字碎片）——对象是版式产物不是正文；
      - 存疑项（同一 old 多个 new 未定稿）与正则型通改——形态未定 / 上下文依赖强；
      - 单字 systematic——误标即全书静默改字，一律不同步（本函数无放行开关；assemble 侧 --force-systematic 只放行 03 施加，不惠及同步）；
      - old/new 含换行（页界护栏，2026-10-11 P0）——此类补丁语义依附**页界／段界**
        （行首、行尾、段间空行），而 notes 无页界概念；find_span 容忍层会剥去首尾 \n
        后退化为裸子串而误伤（实测「\n63\n」命中「原书页 163—164」中的 63）。含 \n / \r
        者一律不同步。
    改动**逐条返回**并由调用方记入 04 改错留痕（派生件同步节），零静默。

    返回 (new_text, changes)；changes = [(old, new, count, src), ...]
    """
    if not text or not corr_files:
        return text, []
    sys_map = {}          # old -> set(new)
    per_olds = []         # [(old, new, src)] 逐页定点补丁（notes 无页界，按文本命中）
    for c, src in _load_corr_entries(corr_files, work_dir=work_dir):
        if "old" not in c or "new" not in c:
            continue
        if c.get("silent") or c.get("merge") is not None or "merge" in c:
            continue                                  # 结构性删除 / 跨页合并：不同步
        old, new = c["old"], c["new"]
        if not old or old == new:
            continue
        # 🟡页界护栏（2026-10-11 P0）：old/new 含换行者，其语义依附**页界／段界**
        # （行首、行尾、段间空行），而 notes 无页界概念——find_span 的容忍层会把
        # 首尾 \n 剥离后按「各字间可有可无 \n」匹配，退化为裸子串。实测：
        # 16_corrections.json 的「\n63\n → \n」（删 phys73 页首孤立页码行「63」）
        # 在 notes 里命中「原书页 163—164」中的 63，把锚点改写成「1\n—164」，
        # 「161—163」「162—163」同遭误删（派生件同步 6 条规则、8 处；03 侧因分页
        # 施加、页内 63 唯一而未中招）。故含换行一律不同步。
        if "\n" in old or "\r" in old or "\n" in new or "\r" in new:
            continue
        if str(c.get("phys", "")).upper() == "ALL" or c.get("systematic"):
            if c.get("regex") or len(old) == 1:
                continue                              # 正则型 / 单字护栏：不同步
            sys_map.setdefault(old, set()).add(new)
        else:
            per_olds.append((old, new, src))
    # 冲突（同一 old 多个 new）= 未定稿，整条跳过，交由错字清单复扫报警
    sys_clean = [(o, next(iter(n))) for o, n in sys_map.items() if len(n) == 1]
    # 长 old 优先，避免短错形（「磨宋」）先替换掉长错形（「磨宋之役」）的命中
    todo = sorted(sys_clean + [(o, n, s) for o, n, s in per_olds],
                  key=lambda t: -len(t[0]))
    changes = []
    for old, new, *rest in todo:
        src = rest[0] if rest else "systematic"
        spans = iter_spans(text, old)
        if not spans:
            continue
        for s0, e0 in reversed(spans):                # 反向施加，坐标不移位
            text = text[:s0] + new + text[e0:]
        changes.append((old, new, len(spans), src))
    return text, changes


def apply_corrections_core(blocks, corr_files, *, merge_label="物理页", force_systematic=False, work_dir=None):
    """补丁施加核心。blocks = [[phys, book, title, body], ...]（PDF 薄壳 title 恒空串）。

    merge_label：跨页合并留痕标签（PDF="物理页" → 〔跨页合并 物理页5–6：…〕；EPUB="SEC"）。
    force_systematic：🟡10 护栏——单字 systematic 通改（如「二」→「于」）误标即全书静默
      损坏，且 C1 留痕审计对 str.replace 型通改天然失明；默认拦截（不施加、记 miss 并提示
      放行方式），确认无误后由调用方显式放行。
    work_dir：v1.14.0 P0-1——若给出且 patch_manifest.json 存在，过滤 status=deleted 的补丁
      （deleted 不物理删 corrections/*.json，但 assemble 不施加）。
    返回 (miss, pending, applied_trace, tongai, applied_silent, applied_ocr)。
    """
    by_phys = {b[0]: b for b in blocks}
    systematic = {}   # old -> list of (new, reason, src_file)
    sys_regex = set()  # 🟡NEW(v1.10.6)：声明为正则型通改的 old 字面串集合（不进逐字转义通道）
    per_phys = {}     # phys -> list of corr
    merges = []       # (phys, note)
    miss = []         # 未命中 / 被拦截的补丁
    pending = []      # (old, cands_str) 冲突存疑项
    applied_trace = 0 # 已施用的"留痕型"补丁数（per-phys 逐处纠错 + 跨页合并），C1 审计用
    applied_silent = 0 # 已施用的"静默型"补丁数（silent:true，结构性删除不留痕，C1 单独显示）
    applied_ocr = 0   # 已施用的"转录层"补丁数（ocr:true，§3.1 判为 OCR 误：修正照常施加进正文、但不留〔〕记号以免冤枉古籍，2026-10-01）
    # 留痕/存疑**延后插入**（2026-09-22）：这些是元数据，一旦就地插入就会打断后续扫描依赖的
    #   原文邻接关系——实测 phys30：逐页补丁的留痕插在「”」与「,」之间，通改规则「”,」→「”，」
    #   再也匹配不到，全角逗号被留在半角；另一页则出现留痕套留痕。故插入只登记坐标（在"不含
    #   延后项"的可见文本坐标系里），全部扫描结束后再按位置倒序一次性插入。
    pending_ins = {}  # phys -> [(pos, text), ...]

    def _pend(phys, pos, text):
        pending_ins.setdefault(phys, []).append((pos, text))

    def _shift(phys, s, e, delta):
        """某次替换把 [s,e) 换成 delta 长度差后，平移本块已登记的插入点。"""
        lst = pending_ins.get(phys)
        if not lst:
            return
        out = []
        for (pos, text) in lst:
            if pos >= e:
                out.append((pos + delta, text))
            elif pos > s:
                out.append((s + max(delta, 0), text))   # 落在被替换区内：随文前移
            else:
                out.append((pos, text))
        pending_ins[phys] = out

    def _replace(phys, body, s, e, new, trace):
        """把 body[s:e] 换成 new，并把 trace 登记为延后插入；返回新 body。"""
        _shift(phys, s, e, len(new) - (e - s))
        if trace:
            _pend(phys, s + len(new), trace)
        return body[:s] + new + body[e:]

    def _trace_for(old, new, silent=False, ocr=False):
        """生成留痕；silent=true（结构性删除）、ocr=true（转录层，§3.1：修正照常施加进正文、不留〔〕记号）或
        「只归并空白」的补丁返回空串（不留痕）。

        引述文本经 `esc_trace_text` 转写 `〔`/`〕` → `⟦`/`⟧`：留痕本身以 `〔…〕` 定界，
        引述的原文字串若自带 `〔〕`（古籍题注）会同形冲突、令下游剥不干净（详见该函数说明）。
        silent 仅限结构性错误产物（错乱表格HTML、图谱碎片小图、表/图文字层碎片），普通文字纠错严禁使用。
        ocr 仅限 §3.1 判层为转录层的纠错（错在我方 OCR，非原书排印）——修正照常施加，
        正文不留「原书作」记号（否则冤枉古籍），台账即 corrections/ 条目本身（2026-10-01）。
        """
        if silent or ocr or same_text(old, new):
            return ""
        # 2026-10-01（《商代战争与军制》实测）：old 含换行时留痕文本继承换行，
        # 「〔原书作「…」〕」被折成跨行/孤行（闭〕落次行首），破坏段落且视觉断裂。
        # 留痕引述一律压成单行：内部连续空白/换行折为 ⏎，掐头去尾。
        eo = re.sub(r"[\n\r\t ]+", "⏎", esc_trace_text(old)).strip("⏎")
        en = esc_trace_text(new)
        return _TRACE_DEL.format(old=eo) if new == "" else _TRACE_SUB.format(old=eo)

    for c, src in _load_corr_entries(corr_files, work_dir=work_dir):
        # 跳过 _meta / section 等非校订标记（无 old/phys/merge）
        if "old" not in c and "merge" not in c and "phys" not in c:
            continue
        # 🟡7 防崩（2026-09-08 剩余批）：Agent 写了脏 phys（"12a"/null/缺失）时旧实现
        # int() 裸转换会崩掉整个 assemble 且交付件半成品；现记 miss 丢弃该条，流程继续。
        if c.get("merge"):
            try:
                merges.append((int(c["phys"]), c.get("note", "")))
            except (TypeError, ValueError):
                miss.append(f"merge 补丁 phys 脏值 {c.get('phys')!r}（{src}），补丁丢弃")
            continue
        if str(c.get("phys", "")).upper() == "ALL" or c.get("systematic"):
            old = c["old"]
            # 🟡NEW（v1.10.6）：正则型通改——old 写作正则原文（条目带 "regex": true），
            #   用于"一类形态"无法逐条枚举的场合（如"汉字数字串内任意位置的 ○"）。
            #   安全性由作者写的正则自负：正则自带上下文约束，故**不套单字护栏**——
            #   那种"纯单字符 old"的护栏正是为拦住无上下文的常用字通改而设。
            #   编译期即校验：非法正则当场丢弃并报警，不让它在逐页扫描时才炸。
            if c.get("regex"):
                try:
                    re.compile(old)
                except re.error as e:
                    miss.append(f"systematic 正则非法：old「{old}」（{e}；{src}），补丁丢弃")
                    continue
                sys_regex.add(old)
            # 🟡10 护栏（2026-09-08 第 3 批）：单字 systematic = 常用字全书通改，
            # SKILL §3.5 明令严禁常用字双向形近混淆设 systematic；此处是唯一能兜住的位置。
            elif len(old) == 1 and not force_systematic:
                miss.append(f"systematic 通改被护栏拦截：单字「{old}」→「{c['new']}」（{c.get('reason', '')}，{src}）"
                            f"——单字通改误标即全书静默损坏。确认无误后加 --force-systematic 放行，或改为逐页补丁。")
                continue
            systematic.setdefault(old, []).append((c["new"], c.get("reason", ""), src))
        else:
            try:
                per_phys.setdefault(int(c["phys"]), []).append(c)
            except (TypeError, ValueError):
                miss.append(f"per-phys 补丁 phys 脏值 {c.get('phys')!r}：old「{str(c.get('old', ''))[:16]}…」（{src}），补丁丢弃")

    # 系统噪声：先做冲突检测——同一 old 出现多个不同 new 时不自动应用，原地标存疑待核
    clean_sys = []  # (old, new, reason) 无冲突，可全局替换
    for old, lst in systematic.items():
        if len({n for n, _, _ in lst}) > 1:
            uniq_news = list(dict.fromkeys(n for n, _, _ in lst))  # 保序去重
            cands = " / ".join(f"“{n}”" for n in uniq_news)
            pending.append((old, cands))
            mark = f"〔存疑：原文“{esc_trace_text(old)}”，候选{cands}，需手动核实〕"
            for b in blocks:
                for (s, e) in iter_spans(b[3], old):   # 容忍匹配：跨行错形同样标存疑，不漏标
                    _pend(b[0], e, mark)               # 延后插入，不打断后续扫描的原文邻接
        else:
            clean_sys.append((old, lst[0][0], lst[0][1]))

    # ⚠️ 施加顺序（2026-09-22 定）：存疑标记 → 通改（对逐页补丁让位）→ 逐页定点补丁。
    #   通改在先：补丁集里大量 old 抄的是"通改已改过"的文本（实测 phys8：原文「与宋良公谋图翁业」，
    #   补丁 old 写「…谋图霸业」），通改后行会让这类补丁全部失配。
    #   但通改必须**对逐页补丁声明的区间让位**：补丁按原文写的长锚（phys185「…又使得齐框」）里若
    #   含通改错形，通改先改掉它就会让长锚失配、补丁 new 里其余错字静默留下（该处「鄫国」退回
    #   「邮国」）。故先按原文收集逐页补丁的"声明区间"（claim），通改遇到与 claim 重叠的命中即让位，
    #   交由该补丁整体改写；万一补丁后来也没施上，通改残留自检会把该错形报出来（不失为可见）。

    # 零散错字（per-phys）：本页精确 → 全局回退（≥4字）→ 逐处留痕
    # C2 (2026-09-05)：同页多补丁须基于【本页当轮 body0】批量收集 span 后整体重叠消解 + 反向施加，
    #   杜绝渐进式逐条写回导致的嵌套留痕（旧实现后条会命中前条 trace 内子串，如「3章」⊂「63章」）。
    #   全局回退（落他页）立即施加；仅同页重叠场景走批量消解。
    def _run_per_phys(todo):
        """就地施加 todo（phys -> [corr]）；未施用的补丁按未命中记账（口径见下）。"""
        nonlocal applied_trace, applied_silent, applied_ocr
        for phys, lst in todo.items():
            if phys not in by_phys:
                miss.append(f"phys {phys} 不在全文中（补丁丢弃）")
                continue
            body0 = by_phys[phys][3]      # 本页当轮 body（原文经通改；留痕已延后，不在其中）
            collected = []                # (s, e, new, old, corr_idx) 基于 body0 收集，防嵌套留痕
            for ci, c in enumerate(lst):
                # P0 #4 / 🟡（2026-09-12）：原为 c["old"]/c["new"] 硬取，缺字段即 KeyError 崩掉
                # 整个 assemble（且此时交付件已写一半，留半成品）。改为记 miss 丢弃该条、流程继续，
                # 与 🟡7「脏 phys」口径一致——脏数据不致命，崩才致命。预检侧已在 check_patch 拦下。
                if "old" not in c or "new" not in c:
                    miss.append(f"phys {phys} 补丁缺 old/new 字段（脏数据，已丢弃）：{str(c)[:80]}")
                    continue
                old, new = c["old"], c["new"]
                sl, oc = c.get("silent", False), c.get("ocr", False)  # silent=结构性；ocr=转录层纠错：修正照常施加进正文、不留〔〕记号（§3.1，2026-10-01）
                # 1) 先在本页 body0 上定位全部 old 出现（多命中一并收集）
                spans = iter_spans(body0, old)
                if spans:
                    for (s, e) in spans:
                        # v1.34.3 幂等护栏：已是正确 new 的命中跳过（见 systematic 主循环同款判定）
                        if _idem_skip(body0, s, e, old, new):
                            continue
                        collected.append((s, e, new, old, ci, sl, oc))
                    continue
                # 2) 本页未命中 → 全局回退（仅 old≥4 字），落他页立即施加（保持原行为，跨页不在此防嵌套范围）
                if len(old) >= 4:
                    fb = None
                    for b in blocks:
                        if find_span(b[3], old):
                            fb = b
                            break
                    if fb is not None:
                        # 🟡6 修复（2026-09-08）：回退施用成功 ≠ 未命中——仍落 miss 日志备查，
                        # 但带「回退成功」标记，主流程统计/告警/退出判定剔除该类条目（main 中 n_miss）。
                        miss.append(f"phys {phys} 本页未命中，回退成功至 phys {fb[0]}：{old[:16]}…（已施用，回退成功不计未命中）")
                        fb_body = fb[3]
                        fspans = iter_spans(fb_body, old)
                        if fspans:
                            trace = _trace_for(old, new, sl, oc)
                            for (s, e) in reversed(fspans):
                                # v1.34.3 幂等护栏：已是正确 new 的命中跳过
                                if _idem_skip(fb_body, s, e, old, new):
                                    continue
                                fb_body = _replace(fb[0], fb_body, s, e, new, trace)
                            fb[3] = fb_body
                            if trace:       # 空壳留痕（只归并空白）不计入 C1 审计
                                applied_trace += 1
                            elif sl:
                                applied_silent += 1
                            elif oc:
                                applied_ocr += 1
                        continue
                else:
                    # 短 old 不做全局回退（跨页误改风险高）。但若原文有此 old、通改后的本页已出现
                    # 它的 new，说明该处已由 systematic 通改按同一修正处理（见上"代劳复核"②），
                    # 不记 miss，免得同一处修正在通改与逐页补丁两路重复报账。
                    if new and find_span(pre_original.get(phys, ""), old) and find_span(body0, new):
                        continue
                    miss.append(f"phys {phys} 本页未命中且 old 过短（{len(old)} 字），禁止全局回退：{old[:16]}…")
                # 3) 全文未命中判定
                # ⚠️ 删除型补丁 new=="" 时「new in body」恒真会整条静默吞掉 → 必须排除（OOS-A 同源）：
                #    空串 new 不能走「已覆盖」捷径，未命中即记 miss 丢弃。
                # 修正 B（2026-10-03，v1.15.2）：old 全文未命中时，不得因 new 在别处出现而静默吞掉
                # 整条补丁——这会掩盖漏标 / phys 标错导致的未纠正处（本轮 11 处即此被吞）。改为记
                # miss 报警，由人工核实是否漏标 / phys 错，绝不静默跳过。
                if new and any(new in b[3] for b in blocks):
                    miss.append(f"phys {phys} old 全文未命中但 new 已存在（疑似漏标/phys 错，未施加）：{old[:16]}…")
                    continue
                miss.append(f"phys {phys} 全文未找到「{old[:16]}…」")

            # 同页重叠消解（长 old 优先；短 old 作为子串被覆盖时丢弃，防嵌套留痕）+ 反向整体施加
            collected.sort(key=lambda x: (x[0], -(x[1] - x[0])))
            kept = []
            last_end = -1
            for (s, e, new, old, ci, sl, oc) in collected:
                if s < last_end:
                    miss.append(f"phys {phys} 「{old[:16]}…」与更长补丁重叠，已跳过（防嵌套留痕）")
                    continue
                kept.append((s, e, new, old, sl, oc)); last_end = e
            if kept:
                new_body = body0
                n_trace = 0
                n_silent = 0
                n_ocr = 0
                for (s, e, new, old, sl, oc) in sorted(kept, key=lambda x: -x[0]):
                    trace = _trace_for(old, new, sl, oc)
                    if trace:
                        n_trace += 1
                    elif sl:
                        n_silent += 1
                    elif oc:
                        n_ocr += 1
                    new_body = _replace(phys, new_body, s, e, new, trace)
                by_phys[phys][3] = new_body
                # P0 #1（2026-09-12）：按**实际插入的留痕数**累加。原用 len(kept_ci)——那是去重后的
                # 补丁序号集合，一条补丁同页命中 3 处时 kept=3 而 kept_ci=1，少计 2，使 C1 的
                # 「留痕数 ≥ 已施用数」形同虚设（假阴）。kept 已是重叠消解后真正写入的条目；
                # n_trace 再排除"只归并空白"的空壳（_trace_for 对其返回空串、正文不插留痕），
                # 使该计数与正文里实际的〔…〕条数一致。
                applied_trace += n_trace
                applied_silent += n_silent
                applied_ocr += n_ocr

    # 逐页补丁的"声明区间"（claim）：按**原文**定位每条补丁 old 的落点，供通改让位使用。
    #   与 _run_per_phys 的定位口径一致（同页优先、否则落首个命中的他页），但只取区间、不改文本。
    #   记录 (s, e, old, new)：前两项判重叠，old/new 供"让位复核"实测该补丁是否真会失配。
    def _claim_spans(body, old):
        """old 在 body 中可锚定的全部区间。

        整体匹配优先；整体不中时**退化取前 6 字**定位——补丁 old 可能**混用**「通改前」与
        「通改后」两种形态，在原文里整体找不到，但其前半段仍能圈出通改可能触及的位置。
        实测第3卷 phys403：old 为 `今本《鹃冠子》是先秦古籍《鹖冠子》和《庞媛》的合集`，
        原文作 `今本《鹃冠\\n子》是先秦古籍《鸮冠子》和《庞媛》的合集`——前一处「鹃冠子」是
        通改前原样，后一处 old 已写成通改后的「鹖冠子」。整体在原文失配；若据此放弃 claim，
        通改（容忍换行后能命中跨行的「鹃冠子」）就会把补丁锚吃掉，补丁失配、其 new 里的
        「庞煖」静默留下。退化前缀定位即可圈出该区间，让让位复核接手判定。
        """
        sp = iter_spans(body, old)
        if sp:
            return sp
        if len(old) > 6:
            return iter_spans(body, old[:6])
        return []

    claims = {}                  # phys -> [(s, e, old, new), ...]
    for phys, lst in per_phys.items():
        for c in lst:
            old = c.get("old")
            if not old:
                continue
            tgt = None
            sp = []
            if phys in by_phys:
                sp = _claim_spans(by_phys[phys][3], old)
                if sp:
                    tgt = by_phys[phys]
            if tgt is None and len(old) >= 4:
                for b in blocks:
                    sp = _claim_spans(b[3], old)
                    if sp:
                        tgt = b
                        break
            if tgt is not None and sp:
                for (s, e) in sp:
                    claims.setdefault(tgt[0], []).append((s, e, old, c.get("new", "")))

    # 通改前的原文快照（str 不可变，值语义安全）：供两处"代劳复核"判断——
    #   ① 通改规则零命中时，若其错形在原文里确有，说明它已被更长/更早的规则吃掉（实测
    #      「伍子膏」先于「子膏」施用），结果正确，不记 miss；
    #   ② 逐页短 old 补丁未命中时，若原文有此 old、通改后的本页又出现了它的 new，说明同一
    #      修正已由通改完成（通改的容忍换行正则能命中被 OCR 硬换行切断的短错形，如「惰\n况」），
    #      属"代劳"，不记 miss——否则同一处修正在通改与逐页补丁两路重复报账。
    pre_original = {b[0]: b[3] for b in blocks}

    # ---- 系统噪声（通改）单遍批量施加（2026-09-22 重写）----
    # 旧实现是 `b[3].count/replace` 裸替换：OCR 硬换行把错形词切断时（「阗\n闾」「普\n文公」
    # 「齐框\n公」）既不命中、也不报警——345 条通改实测静默漏 18 处（2026-09-22 在
    # 中国军事通史·第2卷上定量复现）。现改为：
    #   ① 每条规则预编译「仅容忍换行」正则（compile_linebreak）；
    #   ② 逐页、按补丁登记顺序**逐条**施加（与旧行为的顺序语义一致）——不用"一次收齐再消解重叠"，
    #      因为那会把仅共用一个边界字的相邻规则误判为重叠丢弃（实测 phys391：「(同上)」与
    #      「),」共享一个「)」，后者的全角逗号升级被整条丢掉）；
    #   ③ 整段替换命中 span：词内的硬换行一并归并，使修正后的词在 03 里连续可搜
    #      （03 是跨书检索保底层，词被换行切断即搜不到）；
    #   ④ 扫描的是"本页当轮文本"（原文；留痕/存疑已延后，不在其中）：通改既改不到留痕内部，
    #      也不会被延后插入物打断邻接关系；
    #   ⑤ 让位复核（按**效果**判定）：把该规则命中试施加到本页副本后，若某条逐页补丁的锚被吃掉、
    #      且它 new 又没被通改代劳（该补丁的修正确实会丢），才让这些命中退出给补丁。
    #      phys30 的「”,」→「”，」只是逗号转全角、补丁锚「…相望”」仍完好 → 不让位；
    #      phys185 的「齐框\n公」→「齐桓公」会吃掉补丁锚「…齐框」而补丁 new 尚未出现 → 让位。
    # 命中口径：施用数 + 让位数 > 0 即视为已处理；两者皆 0 才记未命中。
    # 🟡v1.10.6：sys_rules 元素末位 is_regex —— 正则型用原样 re.compile，字面型用 compile_linebreak
    # （逐字 escape + 字间容忍换行）。替换时正则型走 Match.expand(new) 以支持 \1 反向引用。
    sys_rules = [(old, new, reason,
                  (re.compile(old) if old in sys_regex else compile_linebreak(old)),
                  old in sys_regex)
                 for old, new, reason in clean_sys]
    sys_hit = {old: [0, 0] for old, _, _, _, _ in sys_rules}   # old -> [施用数, 让位数]

    if sys_rules:
        for b in blocks:
            page_claims = claims.get(b[0], ())
            for old, new, reason, rx, is_rx in sys_rules:
                hits = [(m.start(), m.end(), m) for m in rx.finditer(b[3])]
                if not hits:
                    continue
                body = b[3]
                if page_claims:      # 让位复核：只保留不会吃掉"补丁锚且补丁修正确会丢"的命中
                    while hits:
                        scratch = body
                        for (s, e, m) in sorted(hits, key=lambda x: -x[0]):
                            scratch = scratch[:s] + (m.expand(new) if is_rx else new) + scratch[e:]
                        shielded = []
                        for (cs, ce, cold, cnew) in page_claims:
                            if not any(s < ce and cs < e for (s, e, _m) in hits):
                                continue
                            if find_span(scratch, cold) or (cnew and cnew in scratch):
                                continue    # 锚仍在 / 通改已代为修正 → 无需让位
                            shielded.append((cs, ce))
                        if not shielded:
                            break
                        remain = [h for h in hits if not any(h[0] < ce and cs < h[1] for (cs, ce) in shielded)]
                        if len(remain) == len(hits):
                            break               # 无命中可让 → 跳出（防死循环）
                        sys_hit[old][1] += len(hits) - len(remain)
                        hits = remain
                for (s, e, m) in sorted(hits, key=lambda x: -x[0]):
                    # v1.34.3 幂等护栏：已是正确 new（头/尾/中间插串恰为 ins）的命中跳过，
                    # 避免重复加字（如「一个社会」里的「个社会」再被替换成「一个一个社会」）。
                    # 正则型通改 new 含反向引用，判据不适用，不启用。
                    if not is_rx and _idem_skip(body, s, e, old, new):
                        continue
                    body = body[:s] + (m.expand(new) if is_rx else new) + body[e:]
                    sys_hit[old][0] += 1
                b[3] = body
        for old, new, reason, rx, is_rx in sys_rules:
            if sum(sys_hit[old]) == 0:
                # 原文确有该错形却零施用、零让位 → 已被更长/更早的规则代劳（结果正确），不报。
                if any(rx.search(t) for t in pre_original.values()):
                    continue
                miss.append(f"系统替换未命中: {old}->{new}")

    # 脚注号形态归一**不在此处做**：它一律走 corrections 种子条目（FOOTNOTE_FORM_RX，phys=ALL、
    # regex+systematic）。施加器内改形态，改动就落在账外——04 查不到、闸B 反向报假「未登记」、
    # 闸B 正向也无从验残留。种子的时机与此前一致（通改通道内，逐页补丁之前）。

    # 逐页定点补丁统一在通改之后施加（唯一一轮，两类补丁同轮处理）：
    #   ① old 抄"通改前原文形态"的（长锚含错形/跨行），因通改已对其声明区间让位而原样留存 → 此处命中；
    #   ② old 抄"通改后形态"的（如「与宋良公谋图霸业」），恰在通改后的文本上命中。
    #   单轮即可覆盖两形态；拆成两轮会让第 1 轮把第 2 轮的锚吃掉（实测 108 页差异），故不拆。
    _run_per_phys(per_phys)

    # 通改残留自检：**全部施加完成之后**按同一判据复查，仍能命中即说明该错形真有残留
    #   （例如两条通改链式相接、正确形又含错形），落 miss 引人处理——把"静默漏改"变"可见告警"。
    #   位置必须在逐页补丁之后：通改会对逐页补丁的声明区间让位（phys185「齐框\n公」等），让位处
    #   的错形正由该补丁清掉；若在补丁之前自检，会把"留给补丁处理"误报成残留（实测 3 条）。
    #   还须叠加"原文确有"：逐页补丁的 new 可能**补出**与通改错形同形的串（实测 phys306 把
    #   原文「普向伍子」补成「曾向伍子胥」，新造的「向伍子胥」不该由通改「向伍子胥→问伍子胥」
    #   去动——该处「向」是介词、本就用对），原文没有的命中不在通改管辖内，不报。
    #   自我包含型规则（old 是 new 的子串，如补字型 `X`→`X息`）施用后必然仍能命中，跳过。
    for old, new, reason, rx, is_rx in sys_rules:
        if old in new:
            continue
        for b in blocks:
            if rx.search(b[3]) and rx.search(pre_original.get(b[0], "")):
                miss.append(f"系统替换残留: {old}->{new}（施用后正文仍能命中该错形，请确认是否需补逐页补丁）")
                break

    # 全部扫描结束：把延后登记的留痕/存疑按位置倒序插入（此后不再有匹配，插入不再干扰判定）
    for phys, lst in pending_ins.items():
        if phys not in by_phys or not lst:
            continue
        body = by_phys[phys][3]
        for (pos, text) in sorted(lst, key=lambda x: -x[0]):
            body = body[:pos] + text + body[pos:]
        by_phys[phys][3] = body

    # 跨页合并标记
    for phys, note in merges:
        if phys in by_phys:
            by_phys[phys][3] = by_phys[phys][3].rstrip() + f"\n〔跨页合并 {merge_label}{phys}–{phys+1}：{note}〕\n"
            applied_trace += 1  # 跨页合并留痕（C1 审计）

    tongai = "\n".join(
        f"- 「{old}」→「{new}」（{reason}）" + ("〔正则型〕" if old in sys_regex else "")
        for old, new, reason in clean_sys) if clean_sys else ""
    return miss, pending, applied_trace, tongai, applied_silent, applied_ocr


# ---------- 交付件前缀推导（v1.15.1：源头规范，五件统一）----------
_PREFIX_STRIP_RE = re.compile(r"[_\-－—\s]*(OCR|ocr|文字版|OCR版|扫描版|电子版|精校版|校对版)[_\-－—\s]*$", re.IGNORECASE)

def derive_prefix(out_dir: str) -> str:
    """交付件前缀 = 交付目录名（去掉 _OCR / _文字版 等加工标注）。

    书籍库源头已规范命名（书名_作者），直接取目录名即可，
    不再做分段/保留/删除/白名单等复杂加工。五件统一前缀。
    """
    folder = os.path.basename(os.path.normpath(out_dir))
    return _PREFIX_STRIP_RE.sub("", folder)


# ============================================================================
# 2026-10-04 审查（P0-2 / P1-4 / P2-14 / P2-15）收敛的共享常量与函数
# —— 原在多处脚本内联重复定义，现统一为单一真相源，避免「改一处漏一处」漂移。
# ============================================================================

# P0-2：纯锚正则（phys + 可选 book，book 可为 None/数字/任意串）。
# 宽松到 book=([^>\s]+)，兼容 PDF 侧 01b 写出的 book=None 与 EPUB 的 book=N，以及
#   负数印页（book=-108，前辅文 book=phys-OFFSET 可为负）、罗马数字（book=iii）、图版号（book=plate1）。
# v1.31.1（2026-10-20）：补 title 字段。EPUB 路径（01b_extract_epub / 02_ncx_split_epub）写出的锚
#   形如 `<<<PAGE phys=4 book=4 title="序曲 …">>>`，旧正则到 book 即止、遇 title 整条失配——
#   下游按锚切块/计数的脚本（06c 图版嵌入等）会静默认不到任何锚。《文明的崩塌》实测踩中。
# v1.34.4（2026-10-20）：title 改为 `([^>]*?)`，并容许 juan=/vol= 尾随字段。实测全库 222 套
#   107,688 个锚，旧写法失配 13,142 个（41 套），三类根因：
#     ① title= 空值（`title=>>>`）——6,658 个 / 13 套：The Gunpowder Age + 建国以来重要文献选编 1–12 册；
#        旧 `[^\s>]+` 要求至少 1 字符。
#     ② 无引号 title 含空格（`title=第一章 兵学萌芽：…`）——814 个 / 27 套：旧 `[^\s>]+` 遇空格即止。
#     ③ juan=/vol= 尾随字段（`<<<PAGE phys=2829 juan=105 vol=7>>>`）——5,670 个 / 1 套：通典。
#   改后失配 0。注意 group 语义不变：group(1)=phys、group(2)=book（含 -108/iii/plate1 原样字符串）、
#   group(3)=title（无该字段为 None、字段为空为 ''）；下游只用 1、2 组，不受影响。
# ⚠️ 注意：assemble_epub 的 ANCHOR_RE（锚+正文抽取，捕获 body 第3组、含 SEC idx 分支）
#   与 04_check_citations 的 ANCHOR_RE（锚+正文，re.S）语义不同，二者不在此收敛，仍本地。
ANCHOR_RE = re.compile(
    r"<<<PAGE\s+phys=(\d+)(?:\s+book=([^>\s]+))?(?:\s+title=([^>]*?))?(?:\s+(?:juan|vol)=\d+)*>>>", re.I)

# P0-2（2026-10-04 审查）：含正文的锚块正则（phys + 可选 book + 捕获 body 第三组，re.S）。
# 供 04_check_citations 引用，替代其本地定义；与 ANCHOR_RE（纯锚）语义不同，不混用。
ANCHOR_BLOCK_RE = re.compile(r"<<<PAGE phys=(\d+)(?: book=(\d+|None))?>>>\n(.*?)(?=\n<<<PAGE|\Z)", re.S)

# P2-14：描述性短语特征（Agent 把解释误写进 old 字段时的启发式提示）。
DESC_RE = re.compile(r"原文|此处|错字|应为|据义|上下文|误作|改作|缺字|漏字|当为|当作|应作|写错|认错|窜改|讹作")

# P1-4：叙事型书前缀 + 判定（决定 02 速查卡形态）。
# ⑪ 大事记/编年史型（2026-10-19 补入）：02 走「大事年表+关键人物+关键文献」三轨，
# 与 SKILL.md:535/539、references/book-type-output-templates.md:121 三处一致。
# 缺省按叙事型处理（兼容旧 book_meta，type 为空时返回 True）——与 PDF 路径契约一致。
NARRATIVE_TYPE_PREFIX = ["①", "③", "④", "⑤", "⑥", "⑧", "⑩", "⑪"]


def is_narrative(btype):
    """判断 book_meta.json 的 type 字段是否为叙事型（决定 02 速查卡形态）。"""
    if not btype:
        return True  # 缺省按叙事型处理（兼容旧 book_meta）
    return any(btype.strip().startswith(p) for p in NARRATIVE_TYPE_PREFIX)


# ============================================================================
# 章级类型覆写（book_meta.chapters[].type，可选）
# ----------------------------------------------------------------------------
# 为什么需要：书级类型管全书，管不了跨类型的章。实测《三国军事地理与攻防战略》
# 第 2 章是官制/军府制度的沿革（④ 制度型），却被书级类型 ⑤ 地理型强制填
# 「地形·关隘·要地」，把成都、公安、汉中当成关隘列——**格式合规、语义错，
# 四道闸全查不出**（闸A 测可读性、闸B 测账目、闸C 测主张有据、覆盖率测有无漏）。
#
# 生效层级（三层，先看上层）：
#   ① `chapters[].type`（本章类型）→ ② `book_meta.type`（书级类型）→ ③ 缺省
#   缺省值随用途不同：02 形态判叙事型（is_narrative 缺省 True）、模板取 ⑥ 通史型。
# ============================================================================

# 11 类类号与名称（与 SKILL.md §4 类型索引表、references/book-type-output-templates.md 一致）
TYPE_NAMES = {
    "①": "事件/战役型", "②": "思想/理论型", "③": "人物/生平型", "④": "制度/沿革型",
    "⑤": "地理/空间型", "⑥": "通史/断代型", "⑦": "方法论/史学型", "⑧": "编年/纪事型",
    "⑨": "带注古籍型", "⑩": "文献选编/文集型", "⑪": "大事记/编年史型",
}
TYPE_CODES = list(TYPE_NAMES)


def norm_book_type(v):
    """把 `type` 值规范成「类号 + 空格 + 名称」；不可识别返回空串。

    认三种写法：`④`（仅类号）、`④ 制度/沿革型`（法定写法）、`④制度/沿革型`（漏空格）。
    名称不校验——允许 `④ 官制/军府型` 这类自定义副名，类号才是判据。
    """
    s = (v or "").strip()
    if not s:
        return ""
    code = s[0]
    if code not in TYPE_NAMES:
        return ""
    rest = s[1:].strip()
    return f"{code} {rest}" if rest else f"{code} {TYPE_NAMES[code]}"


def chapter_type(ch, book_type=""):
    """取某章实际生效的类型：章级 `type` 优先，否则回退书级。返回规范串（可能为空）。"""
    t = norm_book_type(ch.get("type") if isinstance(ch, dict) else "")
    return t or norm_book_type(book_type)


def chapter_type_overrides(chapters, book_type=""):
    """列出**章级类型与书级不同**的章：[(no, name, 章级type)]。

    「不同」按类号比，不比名称——名称为自定义副名时不算覆写，免得把
    `⑤ 地理/空间型` 与 `⑤ 军事地理型` 当成两种类型分别派工。
    """
    base = norm_book_type(book_type)[:1]
    out = []
    for ch in chapters or []:
        t = norm_book_type(ch.get("type") if isinstance(ch, dict) else "")
        if t and t[:1] != base:
            out.append((ch.get("no", 0), ch.get("name", ""), t))
    return out


def chapter_type_problems(chapters):
    """校验章级 type 写法，返回 [(no, name, 原值)]。供 check_meta_keys 告警，不阻断。

    只认类号开头；写「制度型」「④制度型」的后者可救（norm 能认），前者不能认——返回告警。
    """
    bad = []
    for ch in chapters or []:
        raw = (ch.get("type") or "").strip() if isinstance(ch, dict) else ""
        if raw and not norm_book_type(raw):
            bad.append((ch.get("no", 0), ch.get("name", ""), raw))
    return bad


# ============================================================================
# 跨册专名标准库（单一真相源，v1.28.0 收口）
# ----------------------------------------------------------------------------
# 历史漂移：同一份库曾同时存在于 references/（names 数组 schema）与 resources/
# （proper_names dict + compound_words schema），两份内容各自演化、互不相通，
# gen_brief 读前者、gen_dispatch_brief 读后者。v1.28.0 合并为下列唯一真相源，
# 两脚本一律经本函数加载，禁止各自拼路径。
# ============================================================================

# 真相源候选（按序优先）：references/ 为权威，resources/ 仅作历史遗留回退。
PROPER_NAMES_LIB_CANDIDATES = [
    ("..", "references", "proper_names_cross_book.json"),
    ("..", "resources", "proper_names_cross_book.json"),
]


def proper_names_lib_path():
    """返回跨册专名标准库的绝对路径；找不到返回 None。"""
    here = _os.path.dirname(_os.path.abspath(__file__))
    for parts in PROPER_NAMES_LIB_CANDIDATES:
        p = _os.path.normpath(_os.path.join(here, *parts))
        if _os.path.isfile(p):
            return p
    return None


def load_proper_names_lib(confirmed_only=False):
    """加载跨册专名标准库，返回归一化结构：
        {"names": [{"name","wrong_forms","source","confirmed","note"}...],
         "compound_words": {标准形: {"aliases":[...], "source","confirmed","note"}},
         "path": <库文件路径>}

    confirmed_only=True 时只返回已确认条目（派工 brief 注入口径，防污染）。
    兼容两种历史 schema：names 数组 / proper_names dict。
    """
    path = proper_names_lib_path()
    empty = {"names": [], "compound_words": {}, "path": path}
    if not path:
        return empty
    # v2.7.4：命中 resources/ 旧副本（非 references/ 权威库）时静默兼容，
    # 但专名条数可能不全，打印 stderr 告警以防污染下游注入。
    _ref_path = _os.path.normpath(_os.path.join(
        _os.path.dirname(_os.path.abspath(__file__)), *PROPER_NAMES_LIB_CANDIDATES[0]))
    if _os.path.normpath(path) != _ref_path:
        import sys as _sys
        print("⚠️ [proper_names] references/ 权威库未命中，已静默回退 resources/ 旧副本"
              "（专名条数可能不全）；建议补齐 references/proper_names_cross_book.json。",
              file=_sys.stderr)
    try:
        import json as _json
        data = _json.load(open(path, encoding="utf-8"))
    except Exception:
        return empty

    names = []
    for n in data.get("names", []) or []:
        nm = (n.get("name") or "").strip()
        if not nm:
            continue
        names.append({
            "name": nm,
            "wrong_forms": [w for w in (n.get("wrong_forms") or []) if w and w.strip()],
            "source": n.get("source", "") or "",
            "confirmed": bool(n.get("confirmed", False)),
            "note": n.get("note", "") or "",
            "topic": (n.get("topic", "") or "").strip(),  # 主题桶：供 select_cross_book_names 按书目领域过滤
        })
    # 历史 schema：{"proper_names": {标准形: {"aliases": [...], ...}}}
    for nm, v in (data.get("proper_names") or {}).items():
        if not nm or not isinstance(v, dict):
            continue
        names.append({
            "name": nm,
            "wrong_forms": [w for w in (v.get("aliases") or []) if w and w.strip()],
            "source": v.get("source", "") or "",
            "confirmed": bool(v.get("confirmed", False)),
            "note": v.get("note", "") or "",
            "topic": (v.get("topic", "") or "").strip(),
        })
    if confirmed_only:
        names = [n for n in names if n["confirmed"]]
    # 去重（同名合并错形），保持可读稳定序
    merged = {}
    for n in names:
        e = merged.setdefault(n["name"], dict(n))
        for w in n["wrong_forms"]:
            if w not in e["wrong_forms"]:
                e["wrong_forms"].append(w)
        e["confirmed"] = e["confirmed"] or n["confirmed"]
    return {
        "names": [merged[k] for k in sorted(merged)],
        "compound_words": data.get("compound_words", {}) or {},
        "path": path,
    }


def select_cross_book_names(mode="off", topic=""):
    """按策略取跨卷专名，返回 {"names":[...], "compound_words":{...}}（v2.3.0）。

    **为什么默认 off**：`references/proper_names_cross_book.json` 是**全库单一库**，条目来自
    互不相关的若干系列（实测主体系「三十年战争·威斯特伐利亚」与「甲午战争·清末人物」两族）。
    无条件注入等于给每本书一条错误先验——唐写本《史通》的派工 brief 里出现「奕訢/吴大澂/
    大隈重信」，子 agent 会拿清末专名的错形规则去套唐代文本，比不注入更有害。跨卷专名成立的
    前提本就是「同一多卷本 / 同一系列」，故改为显式开启：

      mode="off"        不注入（缺省）
      mode="all"        注入全部已确认条目（同一多卷本整套精读时用）
      mode="topic:<词>" 只注入 `topic` 字段命中该词的条目（库条目按需补 topic）

    返回结构对齐 `load_proper_names_lib`，调用方无需分辨两种来源。
    """
    empty = {"names": [], "compound_words": {}}
    mode = (mode or "off").strip()
    if mode in ("off", ""):
        return empty
    lib = load_proper_names_lib(confirmed_only=True)
    names = lib["names"]
    words = {k: v for k, v in (lib["compound_words"] or {}).items() if v.get("confirmed", True)}
    if mode == "all":
        return {"names": names, "compound_words": words}
    kw = mode.split(":", 1)[1].strip() if ":" in mode else (topic or "").strip()
    if not kw:
        return empty
    hit = [n for n in names if kw in (n.get("topic") or "")]
    return {"names": hit, "compound_words": words}


# ==================== 加字型 systematic 通改误伤检测 ====================
# 单一真相源（2026-10-18 自 check_patch 移入）：check_patch.py（历史预检）与
# check_ledger.py（统一入口）共用，避免两处各写一份导致口径漂移。

# 标点/空白集合（加字型误伤检测中，old 出现在这些字符后=独立成词，不算误伤）
# v1.34.2 修正：原写法 set(" …！？""''（…") 中 "" 被解析为「结束引号+开始引号」的
# 相邻字面量拼接，ASCII 双引号实际未入集合；现补入 " 与中文引号 “”‘’、全角空格。
PUNCT_SET = set(
    " \t\n\r\u3000，。、；：！？·—…“”‘’\"'《》〈〉「」『』【】〔〕（）"
    ",.;:!?-()[]{}"
)


def check_systematic_overshoot(old, new, struct):
    """加字型 systematic 通改误伤检测（v1.34.1 任务E；v1.34.2 修正）。

    当 new 是 old 的头部/尾部超串时（如 old='个社会', new='一个社会'），两类损伤：
      A 误伤正确词——old 嵌在另一正确词内（'整个社会' 含 '个社会'），通改改成 '整一个社会'；
      B 重复加字——底本该处已是正确 new（'一个社会'），通改改成 '一一个社会'。
    v1.34.2 起两类都检出（B 类此前静默通过；实证曾致交付件 95 处 '《《唐会要》'）。

    返回 (n_overshoot, n_duplicate, samples)：前两者为全量计数（非样例数）；
    samples 至多 3 条 (kind, context, actual_boundary)，kind ∈ {"误伤正确词","重复加字"}；
    无损伤返回 (0, 0, [])。跳过：非加字型（new 非 old 头/尾超串）、裸单字、old 在 new 中间。
    中文无词边界，A 类告警约半数为真修复（前字只是上文），需人工复核；B 类基本即真损伤。
    """
    if len(old) < 2 or len(new) <= len(old):
        return 0, 0, []
    if new.endswith(old):
        ins = new[: len(new) - len(old)]
        side = "head"
    elif new.startswith(old):
        ins = new[len(old):]
        side = "tail"
    else:
        return 0, 0, []  # old 在 new 中间，前后都加字，暂不处理
    n_over = n_dup = 0
    samples = []
    for s, e in iter_spans(struct, old):
        if side == "head":
            if s == 0:
                continue
            actual = struct[max(0, s - len(ins)):s]
        else:  # tail
            if e >= len(struct):
                continue
            actual = struct[e:e + len(ins)]
        if actual == ins:
            # B：该处前后已是完整 new（如 '《唐会要》' 已带左书名号），施加会重复插入。
            # 须先于标点判断——ins 本身可能是标点（'《'），标点分支会把它误当独立成词。
            n_dup += 1
            kind = "重复加字"
        else:
            prev = struct[s - 1] if side == "head" else struct[e]
            if prev in PUNCT_SET:
                continue  # 标点后 = old 独立成词，应替换，非误伤
            n_over += 1  # A：old 嵌在别的词里（前字非标点、也非预期插入串）
            kind = "误伤正确词"
        if len(samples) < 3:
            ctx = struct[max(0, s - 6):e + 6].replace("\n", "⏎")
            samples.append((kind, ctx, actual))
    return n_over, n_dup, samples


# ============================================================================
# 预处理审计汇总（v2.1.0 · 2026-10-20）
# 自动读取 00b/00c/00d/00e 四份预处理报告，生成 00「预处理审计」小节。
# 设计原则：只读、容错、不加闸——报告不存在即标「未执行」，不阻断 assemble。
# ============================================================================

def preprocess_audit_summary(work_dir):
    """读取预处理四件套报告，返回 markdown 汇总字符串（供 00 嵌入）。

    读取顺序与容错：
      1. table_audit.json      —— 00b 表格审计（有 json）
      2. region_noise_audit.md —— 00c 碎片剥离（仅 md，正则提取关键数）
      3. figure_gaps.json      —— 00d 图片缺口（有 json）
      4. simplify_leak_report.md —— 00e 简繁抖动（仅 md，正则提取关键数）

    每份报告不存在时标「未执行」，不报错、不阻断。
    返回的 markdown 以「### 预处理审计（自动汇总）」开头，可直接插入 00。
    """
    lines = ["### 预处理审计（自动汇总）", ""]

    # ---- 1. 表格审计（00b）----
    ta_path = os.path.join(work_dir, "table_audit.json")
    if os.path.isfile(ta_path):
        try:
            ta = read_json_cn(ta_path)
            total = ta.get("total_tables", 0)
            s = ta.get("summary", {})
            n_align = s.get("redflag_align_fail", 0)       # 空td>30%
            n_hdr = s.get("redflag_header_empty", 0)       # 表头空列
            n_frag = s.get("fragment_pending_merge", 0)    # 碎片表待合并
            n_atlas = s.get("atlas_img_over_50pct", 0)     # 图谱表
            n_clean = s.get("clean_no_flag", 0)            # 无红旗
            lines.append(f"- **表格审计（00b）**：{total} 表；"
                         f"红旗·空td>30% {n_align} 个、表头空列 {n_hdr} 个、"
                         f"碎片待合并 {n_frag} 个、图谱表 {n_atlas} 个；"
                         f"无红旗 {n_clean} 个。"
                         + (" ⚠️ 有空td>30%表，须对照原图决定重建或保留。" if n_align else ""))
        except Exception as e:
            lines.append(f"- **表格审计（00b）**：报告存在但读取失败（{e}）")
    else:
        lines.append("- **表格审计（00b）**：未执行（无 table_audit.json）")

    # ---- 2. 碎片剥离（00c）----
    rna_path = os.path.join(work_dir, "region_noise_audit.md")
    rnl_path = os.path.join(work_dir, "region_noise_log.md")
    if os.path.isfile(rna_path):
        try:
            text = read_text_cn(rna_path)
            # 从摘要行提取：命中剥离页：**N**；整页排除：M；待补图页：K
            m_strip = re.search(r"命中剥离页[：:]\s*\*?\*?(\d+)", text)
            m_excl = re.search(r"整页排除[：:]\s*(\d+)", text)
            m_pend = re.search(r"待补图页[：:]\s*(\d+)", text)
            n_strip = m_strip.group(1) if m_strip else "?"
            n_excl = m_excl.group(1) if m_excl else "?"
            n_pend = m_pend.group(1) if m_pend else "?"
            applied = "已 --apply 剥离" if os.path.isfile(rnl_path) else "仅 dry-run（未 --apply）"
            lines.append(f"- **碎片剥离（00c）**：命中剥离 {n_strip} 页、整页排除 {n_excl} 页、"
                         f"待补图 {n_pend} 页；状态：{applied}。"
                         + (" ⚠️ 仅 dry-run，碎片仍在底本中。" if not os.path.isfile(rnl_path) else ""))
        except Exception as e:
            lines.append(f"- **碎片剥离（00c）**：报告存在但读取失败（{e}）")
    else:
        lines.append("- **碎片剥离（00c）**：未执行（无 region_noise_audit.md）")

    # ---- 3. 图片缺口（00d）----
    fg_path = os.path.join(work_dir, "figure_gaps.json")
    if os.path.isfile(fg_path):
        try:
            fg = read_json_cn(fg_path)
            counts = fg.get("counts", {})
            n_a = counts.get("A", 0)
            n_c = counts.get("C", 0)
            lines.append(f"- **图片缺口（00d）**：A 类断链 {n_a} 页、C 类疑似文字层 {n_c} 页。"
                         + (" ⚠️ 有缺口，须补图或确认原图已嵌入。" if (n_a + n_c) else " 无缺口。"))
        except Exception as e:
            lines.append(f"- **图片缺口（00d）**：报告存在但读取失败（{e}）")
    else:
        lines.append("- **图片缺口（00d）**：未执行（无 figure_gaps.json）")

    # ---- 4. 简繁抖动（00e）----
    sl_path = os.path.join(work_dir, "simplify_leak_report.md")
    if os.path.isfile(sl_path):
        try:
            text = read_text_cn(sl_path)
            # 从摘要行提取：通改候选 N 字 · 简形独占 M 字 · 混用占比高 K 字
            m_auto = re.search(r"通改候选\s*(\d+)\s*字", text)
            m_solo = re.search(r"简形独占[（(]人工判[）)]\s*(\d+)\s*字", text)
            m_mix = re.search(r"混用占比高[（(]人工判[）)]\s*(\d+)\s*字", text)
            n_auto = m_auto.group(1) if m_auto else "?"
            n_solo = m_solo.group(1) if m_solo else "?"
            n_mix = m_mix.group(1) if m_mix else "?"
            lines.append(f"- **简繁抖动（00e）**：通改候选 {n_auto} 字、"
                         f"简形独占（人工判）{n_solo} 字、混用占比高（人工判）{n_mix} 字。"
                         + (" ⚠️ 有通改候选，须核 §3.8 收窄口径后入补丁。" if n_auto != "?" and int(n_auto) > 0 else ""))
        except Exception as e:
            lines.append(f"- **简繁抖动（00e）**：报告存在但读取失败（{e}）")
    else:
        lines.append("- **简繁抖动（00e）**：未执行（无 simplify_leak_report.md；简体底本可跳过）")

    lines.append("")
    lines.append("> 以上为 assemble 时自动读取 work 目录预处理报告的快照；"
                 "处置明细见 04 改错留痕对应小节。预处理报告本身在 work 目录，可随时重跑。")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- 03 交付件（分册模式）
# 背景（2026-10-27）：大字书（如《资治通鉴》单文件 19MB）不便工作，交付层可按单元
# （纪/编/卷）切成多份 `03_带页码全文_NN_单元名.md`，并保留一份 `03_带页码全文.md` 作
# **索引页**（导航表，不含正文）。
# 口径风险：闸B 残留检查、图引用、交付指纹都要吃「03 全文」。分册一旦各算各的，两侧口径
# 必然漂移（assemble 按单件算、check_book 按分册算 → 指纹永久不符）。故**读取与指纹都收
# 在本模块**，两个脚本只调用、不各自实现。单件模式（无分册）行为与改造前完全一致。
DELIVERY03_BASE = "03_带页码全文"


def delivery03_parts(out_dir, prefix=""):
    """03 分册路径列表（文件名序）。无分册返回 []（= 单件模式）。"""
    return sorted(glob.glob(os.path.join(out_dir, prefix + DELIVERY03_BASE + "_*" + ".md")))


def delivery03_main(out_dir, prefix=""):
    return os.path.join(out_dir, prefix + DELIVERY03_BASE + ".md")


def read_delivery03(out_dir, prefix=""):
    """03 正文：有分册 → 按分册（文件名序）拼接，索引页**不参与**（否则锚重复计入）；
    无分册 → 读单件。缺件返回空串。"""
    parts = delivery03_parts(out_dir, prefix)
    if parts:
        return "\n\n".join(read_text_cn(p) for p in parts)
    p = delivery03_main(out_dir, prefix)
    return read_text_cn(p) if os.path.isfile(p) else ""


def sha256_delivery03(out_dir, prefix=""):
    """03 指纹：分册模式 = 索引页 + 各分册（文件名序）字节拼接的 sha256；
    单件模式 = 该文件 sha256。缺件返回空串。"""
    paths = []
    m = delivery03_main(out_dir, prefix)
    if os.path.isfile(m):
        paths.append(m)
    paths.extend(delivery03_parts(out_dir, prefix))
    if not paths:
        return ""
    h = hashlib.sha256()
    for p in paths:
        with open(p, "rb") as f:
            h.update(f.read())
    return h.hexdigest()
