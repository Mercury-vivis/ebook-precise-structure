#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_00g_mark_footnotes.py —— 00g 脚注候选与标注的单测。

覆盖：
  1. split_pages：按页锚切块，锚行不进正文行列表；
  2. 形态判据：版权页强特征（开本/印数/CIP/分类号）、目录行、作者署名；
  3. decide_signal：comm > note > geometry 优先级；竖版不出 geometry；
     detect_vertical：null 键不算竖版、col=0/note=false 仍判竖版、无字段按高宽比兜底；
  4. map_to_struct：等值／struct 包含 raw／raw 包含 struct 三级匹配，且一行只被认领一次；
  5. build_candidates：文本轨**始终跑**（不是无附档才用的降级）、两轨按行号去重、
     三态方向 miss/agree/over、非注材料不进候选；
  6. 跨页续行：页首短段进候选，行内带注号的正文段不进；
  7. 已标可疑（over）：极短／出版形态的已标行进候选；
  8. apply：按 (phys, text) 定位落前缀、二次 apply 幂等、strip 逐字节回退；
  9. check：动作非法／skip 缺 reason／定位不到都会报出。
"""
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import importlib.util

spec = importlib.util.spec_from_file_location(
    "g", os.path.join(HERE, "00g_mark_footnotes.py"))
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

fails = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ✔ {name}")
    else:
        fails.append(name)
        print(f"  ❌ {name} {detail}")


def write(path, text):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def t_split_pages():
    text = ("导言\n"
            "<<<PAGE phys=1 book=1>>>\n"
            "正文一\n"
            "<<<PAGE phys=2 book=2>>>\n"
            "正文二\n")
    pages = M.split_pages(text.splitlines())
    check("切出两页", [p for p, _ in pages] == [1, 2], str(pages))
    check("锚行不进正文行", [t for _, rows in pages for _, t in rows] == ["正文一", "正文二"],
          str(pages))


def t_matter():
    check("版权页·开本印数（强特征，长行）",
          M.is_front_matter("850×1168毫米1/32 18十印张 434千字1979年2月第1版印数：1—26，000册"))
    check("版权页·CIP", M.is_front_matter("中國版本圖書館 CIP 數據核字(2014)第 160295 號"))
    check("版权页·分类号行", M.is_front_matter("Ⅰ. 史… Ⅱ. ①司…②裴…"))
    check("版权页·卷次说明", M.is_front_matter("卷第一至卷七第册"))
    check("书名页·作者署名", M.is_front_matter("〔漢〕司馬遷撰〔宋〕裴駰集解〔唐〕司馬貞索隱"))
    check("正文长句不算版权页",
          not M.is_front_matter("这句意思是：所以，木材经过加工以后就能变直，刀剑在砺上磨过就会变锋利，"
                                "君子广泛学习并且每天检查反省自己，就会智慧明达、行为无过了。"))
    check("目录行", M.is_nonnote_material("二十一解蔽…343"))
    check("目录行·无点线", M.is_nonnote_material("二十三性恶389"))
    check("注文不算目录行", not M.is_nonnote_material("①溪：山涧。先王：古代的帝王。"))


def t_signal():
    frame = {"anchor": 100.0, "body_x1": 10, "body_x2": 500,
             "body_y_top": 10, "body_y_bot": 700}
    b = {"text": "索隱曰紀者記也", "comm": True}
    check("comm 优先", M.decide_signal(b, False, frame, 500, 700) == ("comm", "high"))
    b = {"text": "太史公曰余南登廬山", "note": True}
    check("note 次之", M.decide_signal(b, False, frame, 500, 700) == ("note", "mid"))
    b = {"text": "中國版本圖書館 CIP 數據核字", "note": True}
    check("note 但属版权页→剔除", M.decide_signal(b, False, frame, 500, 700) is None)
    b = {"text": "注文行", "size": 60.0, "bbox": [10, 100, 500, 120]}
    check("几何：小字版心内→注", M.decide_signal(b, False, frame, 500, 700) == ("geometry", "mid"))
    check("竖版不出几何", M.decide_signal(b, True, frame, 500, 700) is None)


def t_vertical_detect():
    """版式判定：与 00_ingest_bookocr 的「缺键 vs null」口径对齐。"""
    h = [{"phys": 1, "text": "正文一段话。", "size": 100.0,
          "bbox": [10, 100, 500, 130], "note": None, "comm": None, "col": None}]
    check("横版带 null 键不算竖版", M.PNB.detect_vertical(h)[0] is False,
          str(M.PNB.detect_vertical(h)))
    v = [{"phys": 1, "text": "索隱曰紀者記也", "note": False, "comm": True, "col": 0}]
    check("col=0 与 note=false 仍判竖版", M.PNB.detect_vertical(v)[0] is True)
    tall = [{"phys": 1, "text": "正文文字四字以上", "bbox": [10, 100, 40, 300]}
            for _ in range(25)]
    check("无字段时按高宽比兜底判竖版", M.PNB.detect_vertical(tall)[0] is True)


def t_map():
    rows = [(10, "正文段落"), (11, "①木直：木材很直。"), (12, "④受绳：经过墨绳校正。")]
    used = set()
    check("等值匹配", M.map_to_struct({"text": "①木直：木材很直。"}, rows, used) == (11, "①木直：木材很直。"))
    hit = M.map_to_struct({"text": "④受绳：经过墨绳校正。金：这里指金属。"}, rows, used)
    check("struct 被 raw 包含", hit == (12, "④受绳：经过墨绳校正。"), str(hit))
    check("已占位不重复认领",
          M.map_to_struct({"text": "①木直：木材很直。"}, rows, used) is None)


def t_build():
    lines = [
        "<<<PAGE phys=1 book=1>>>",
        "正文第一段这里有话。",
        "①木直：木材很直。",
        "> 〔注〕已标的一条注。",
        "二十三性恶389",
        "<<<PAGE phys=2 book=2>>>",
        "辱也，君子慎其所立乎！",
        "②续行的注。",
    ]
    pages = M.split_pages(lines)
    # 横版样本：两块同页不同字号，正文行 100 成锚，小字行 50 判注（geometry）；
    # 第三块小字映射到 struct 已标行 → geometry/agree。文本轨始终跑，与附档轨互补。
    # 注意：note/comm/col 是竖版 OCR 专有字段（PNB.detect_vertical），与 geometry
    # 互斥。不要在同一份 raw 里既放 comm 又要 geometry——那是现实中不存在的伪样本。
    raw = [
        {"phys": 1, "text": "正文第一段这里有话。", "size": 100.0, "bbox": [10, 100, 500, 130]},
        {"phys": 1, "text": "①木直：木材很直。", "size": 50.0, "bbox": [10, 140, 500, 160]},
        {"phys": 1, "text": "已标的一条注。", "size": 50.0, "bbox": [10, 170, 500, 190]},
    ]
    items, stats = M.build_candidates(pages, raw)
    sigs = {(it["lineno"], it["signal"], it["direction"]) for it in items}
    check("横版判定", stats["vertical"] is False, str(stats))
    check("文本轨与附档轨并存",
          any(s[1] == "text" for s in sigs) and any(s[1] == "geometry" for s in sigs), str(sigs))
    check("同一行只出一条", len({it["lineno"] for it in items}) == len(items), str(sigs))
    check("已标且信号符→agree", any(it["direction"] == "agree" for it in items), str(sigs))
    check("目录行不进候选", not any("性恶389" in it["text"] for it in items),
          str([it["text"] for it in items]))
    check("统计含 agree 键", "agree" in stats)
    # 竖版样本：comm 命中已标行 → agree；note 命中注号行 → miss；整本不做几何。
    raw_v = [
        {"phys": 1, "text": "①木直：木材很直。", "note": True, "col": 1},
        {"phys": 1, "text": "已标的一条注。", "comm": True, "col": 0},
    ]
    items2, stats2 = M.build_candidates(M.split_pages(lines), raw_v)
    check("竖版标记", stats2["vertical"] is True)
    check("竖版不出 geometry", not any(it["signal"] == "geometry" for it in items2))
    check("竖版 comm 命中已标行→agree",
          any(it["signal"] == "comm" and it["direction"] == "agree" for it in items2),
          str([(it["signal"], it["direction"]) for it in items2]))


def t_continuation():
    lines = [
        "<<<PAGE phys=1 book=1>>>",
        "事例，形象地说明了后来者居上的事实。",
        "①第一条注。",
        "②第二条注。",
        "<<<PAGE phys=2 book=2>>>",
        "君子不近，庶人不服⑦。其质非不美也⑧。",
        "①第一条注。",
        "②第二条注。",
    ]
    items, _ = M.build_candidates(M.split_pages(lines), [])
    cont = [it for it in items if it["signal"] == "continuation"]
    texts = [it["text"] for it in cont]
    check("页首短段→续行候选", any("事例" in t for t in texts), str(texts))
    check("行内有注号的正文段不进续行", not any("庶人不服" in t for t in texts), str(texts))


def t_over():
    lines = [
        "<<<PAGE phys=1 book=1>>>",
        "> 〔注〕好。",
        "> 〔注〕850×1168毫米1/32 434千字 印数：1000",
        "> 〔注〕正常的注文，很长很长的注文内容在这里。",
        "正文。",
    ]
    items, _ = M.build_candidates(M.split_pages(lines), [])
    over = [it for it in items if it["direction"] == "over"]
    check("极短已标行进 over", any("好。" in it["text"] for it in over), str([i["text"] for i in over]))
    check("出版形态已标行进 over", any("千字" in it["text"] for it in over))
    check("正常已标行不进 over", not any("正常的注文" in it["text"] for it in over))


def t_apply_strip():
    d = tempfile.mkdtemp()
    try:
        struct = ("<<<PAGE phys=1 book=1>>>\n"
                  "正文第一段。\n"
                  "①木直：木材很直。\n"
                  "②受绳：经过墨绳校正。\n")
        p = os.path.join(d, M.STRUCT_FILE)
        write(p, struct)
        before = io.open(p, encoding="utf-8").read()
        decs = {"decisions": [
            {"phys": 1, "text": "①木直：木材很直。", "action": "mark", "reason": "圈码注"},
            {"phys": 1, "text": "②受绳：经过墨绳校正。", "action": "mark", "reason": "圈码注"},
            {"phys": 1, "text": "②受绳：经过墨绳校正。", "action": "skip", "reason": "留着不标"},
            {"phys": 9, "text": "不存在", "action": "mark", "reason": "定位失败"},
        ]}
        write(os.path.join(d, M.DECISION_FILE), json.dumps(decs, ensure_ascii=False))

        changed, skipped, missing = M.apply_decisions(d)
        text = io.open(p, encoding="utf-8").read()
        check("apply 新标 2 行", changed == 2, f"{changed}/{skipped}/{missing}")
        check("apply 未定位 1", missing == 1)
        check("前缀已落", "> 〔注〕①木直" in text)

        changed2, _, _ = M.apply_decisions(d)
        check("二次 apply 幂等（新标 0）", changed2 == 0, str(changed2))

        removed = M.strip_marks(d)
        after = io.open(p, encoding="utf-8").read()
        check("strip 回退 2 行", removed == 2, str(removed))
        check("strip 后逐字节还原", after == before)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_check():
    d = tempfile.mkdtemp()
    try:
        write(os.path.join(d, M.STRUCT_FILE),
              "<<<PAGE phys=1 book=1>>>\n①木直：木材很直。\n")
        decs = {"decisions": [
            {"phys": 1, "text": "①木直：木材很直。", "action": "wrong"},
            {"phys": 1, "text": "①木直：木材很直。", "action": "skip"},
            {"phys": 1, "text": "找不到的行", "action": "mark", "reason": "x"},
            {"phys": 77, "text": "x", "action": "mark", "reason": "x"},
        ]}
        write(os.path.join(d, M.DECISION_FILE), json.dumps(decs, ensure_ascii=False))
        problems = M.check_decisions(d)
        joined = "\n".join(problems)
        check("报动作非法", "action 非法" in joined, joined)
        check("报 skip 缺 reason", "必须写 reason" in joined, joined)
        check("报定位不到", "找不到该行原文" in joined, joined)
        check("报无页锚", "无页锚" in joined, joined)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_empty_manifest():
    d = tempfile.mkdtemp()
    try:
        write(os.path.join(d, M.STRUCT_FILE), "<<<PAGE phys=1 book=1>>>\n正文。\n")
        items = []
        stats = {"raw": 0, "matched": 0, "miss": 0, "agree": 0,
                 "over": 0, "unmapped": 0, "vertical": False}
        cp = M.write_candidates(d, items, stats, os.path.join(d, M.STRUCT_FILE))
        dp = M.write_decision_template(d, items)
        check("空清单也落盘", os.path.isfile(cp) and os.path.isfile(dp))
        obj = json.loads(io.open(cp, encoding="utf-8").read())
        check("空清单 total=0", obj["total"] == 0)
        dobj = json.loads(io.open(dp, encoding="utf-8").read())
        check("模板 decisions 为空", dobj["decisions"] == [])
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    t_split_pages()
    t_matter()
    t_signal()
    t_vertical_detect()
    t_map()
    t_build()
    t_continuation()
    t_over()
    t_apply_strip()
    t_check()
    t_empty_manifest()
    print()
    if fails:
        print(f"❌ {len(fails)} 组失败：{fails}")
        sys.exit(1)
    print("✅ test_00g_mark_footnotes 全部通过")
