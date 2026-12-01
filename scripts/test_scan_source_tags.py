"""回归测试：scan_source_tags.py 陈述来源标签扫描（v1.28.0 新增 · P0）。

验证：
- 四类标签（A/B/C/D）正确计数；
- 「疑似推断未标」能抓出含推断词却无 C/D 标签的行；
- 原文直引行（引号整句包裹）里作者自己用「可能」不算推断，不误报；
- 已标注行不重复告警；报告落盘且含统计表；
- 空话/套话（含套话词、无锚点、无数字）被抓出，带锚点或带数据的评价不误报；
- 空动词句（抽象作用、无具体做法）被抓出，带数字、带手段的不误报，带页锚的仍报（锚不证明有做法）；
- 一行多句时逐句判：同句有空动词、另一句有手段，不因后者放过前者。

运行：python scripts/test_scan_source_tags.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scan_source_tags import scan_file, TAG_RE


def _tmpdir():
    return tempfile.mkdtemp(prefix="srtest_")


def test_tag_counting():
    """四类标签分别计数，不串档。"""
    d = _tmpdir()
    p = os.path.join(d, "01.md")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("作者认为兵民合一 〔A 原意〕\n")
        fh.write("全书共十二卷 〔B 事实〕\n")
        fh.write("此处当为传抄之误 〔C 推断〕\n")
        fh.write("该年份未见他书记载 〔D 未验证〕\n")
        fh.write("又一次原意标注 〔A 原意〕\n")
    counts, suspects, _hollow, _vague = scan_file(p)
    assert counts == {"A": 2, "B": 1, "C": 1, "D": 1}, f"FAIL: 计数错误 {counts}"
    assert suspects == [], f"FAIL: 已标注行不应告警 {suspects}"
    print("✅ test_tag_counting: 四类标签计数正确、已标注行不复告警")


def test_suspect_detection():
    """含推断词且无标签的行必须被抓出。"""
    d = _tmpdir()
    p = os.path.join(d, "02.md")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("这一制度大概沿袭自唐代前期的府兵旧制\n")
        fh.write("此处可能是作者笔误造成的年代错位问题\n")
    counts, suspects, _hollow, _vague = scan_file(p)
    assert len(suspects) == 2, f"FAIL: 应抓到 2 处疑似未标，实际 {suspects}"
    assert counts == {"A": 0, "B": 0, "C": 0, "D": 0}
    print("✅ test_suspect_detection: 疑似推断未标被抓出（含行号）")


def test_quote_line_not_suspect():
    """原文直引行里作者自己用「可能」→ 不判为推断（防误报）。"""
    d = _tmpdir()
    p = os.path.join(d, "03.md")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("「此事可能出于权宜之计，非长久之策」\n")
        fh.write("> 引文块：大约当时兵力不足以支撑两线作战\n")
    counts, suspects, _hollow, _vague = scan_file(p)
    assert suspects == [], f"FAIL: 引号整句/引用块不应误报 {suspects}"
    print("✅ test_quote_line_not_suspect: 原文直引与引用块不误判为推断")


def test_report_generated():
    """主流程跑通：报告落盘且含统计表与判级指引。"""
    import subprocess
    d = _tmpdir()
    work = os.path.join(d, "work")
    notes = os.path.join(work, "notes")
    os.makedirs(notes)
    with open(os.path.join(notes, "01.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("作者明确指出兵农分立 〔A 原意〕\n")
        fh.write("此处大概沿袭了前朝旧制\n")
    r = subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scan_source_tags.py"),
         "--work", work],
        capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, f"FAIL: 退出码 {r.returncode}\n{r.stderr}"
    assert "疑似推断未标：1 处" in r.stdout, f"FAIL: 未报疑似数\n{r.stdout}"
    rep = os.path.join(work, "source_tag_report.md")
    assert os.path.isfile(rep), "FAIL: 报告未落盘"
    body = open(rep, encoding="utf-8").read()
    assert "〔A 原意〕" in body and "疑似推断未标" in body, "FAIL: 报告内容缺失"
    print("✅ test_report_generated: 报告落盘且含统计与判级指引")


def test_strict_exit():
    """--strict 下存在疑似未标 → 退出 1；无问题时退出 0。"""
    import subprocess
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scan_source_tags.py")
    d = _tmpdir()

    bad = os.path.join(d, "bad")
    os.makedirs(os.path.join(bad, "notes"))
    with open(os.path.join(bad, "notes", "01.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("此处可能是后人窜入的文字内容\n")
    r1 = subprocess.run([sys.executable, script, "--work", bad, "--strict"],
                        capture_output=True, text=True, encoding="utf-8")
    assert r1.returncode == 1, f"FAIL: --strict 应退出 1，实际 {r1.returncode}"

    good = os.path.join(d, "good")
    os.makedirs(os.path.join(good, "notes"))
    with open(os.path.join(good, "notes", "01.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("此处可能是后人窜入 〔C 推断〕\n")
    r2 = subprocess.run([sys.executable, script, "--work", good, "--strict"],
                        capture_output=True, text=True, encoding="utf-8")
    assert r2.returncode == 0, f"FAIL: 已标注时 --strict 应退出 0，实际 {r2.returncode}"
    print("✅ test_strict_exit: --strict 仅在疑似未标时退出 1")


def test_hollow_detection():
    """空话/套话：含套话词且无锚点无数字 → 计空话；带锚点或带数字 → 有据判断，不误报。"""
    d = _tmpdir()
    p = os.path.join(d, "01.md")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("**可商之处**：该书具有重要价值，论证严密，填补空白。\n")
        fh.write("**可商之处**：作者据居延汉简推定候官驻地，与陈梦家分歧，详见（原书页 12）。\n")
        fh.write("**可商之处**：该结论客观公允，12 例可证。\n")
        fh.write("**作者与史料**：据《水经注》记载，此处距县三里。\n")
    _counts, _suspects, hollow, _vague = scan_file(p)
    assert len(hollow) == 1, f"FAIL: 空话应只抓 1 条，实际 {len(hollow)} 条 {hollow}"
    ln, txt = hollow[0]
    assert "具有重要价值" in txt, f"FAIL: 抓错行 {txt}"
    print("✅ test_hollow_detection: 空话抓出、带锚点/带数字的不误报")


def test_vague_verb_detection():
    """空动词：说了作用没说做法 → 抓；带数字/带手段/带页锚 → 不抓。"""
    d = _tmpdir()
    p = os.path.join(d, "01.md")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("**过程要点**：明廷加强了九边的防御。\n")                      # 空：有对象没做法
        fh.write("**过程要点**：明廷增设九边重镇，加强了防御。\n")              # 不空：有手段
        fh.write("**过程要点**：守军增至 8 万人，实力大为提高。\n")            # 不空：有数字
        fh.write("**过程要点**：此举提高了军队的战斗力（原书页 32）。\n")       # 应报：锚不证明有做法
        fh.write("**过程要点**：筑城促进了边地发展；办法是招募流民屯田。\n")    # 逐句判：后者不该救前者
    _c, _s, _h, vague = scan_file(p)
    sents = [v[1] for v in vague]
    assert any("加强了九边的防御" in x for x in sents), f"FAIL: 空动词句未抓出 {sents}"
    assert not any("增设九边重镇" in x for x in sents), f"FAIL: 带手段的误报 {sents}"
    assert not any("8 万" in x for x in sents), f"FAIL: 带数字的误报 {sents}"
    # 页锚不作为免责条件：01 每条都带锚，若「有锚即不空」，本项在 01 上全部失效。
    # 锚只证明有出处，不证明精读者交代了怎么做——「提高了战斗力（原书页 32）」正该报。
    assert any("提高了军队的战斗力" in x for x in sents), f"FAIL: 带页锚的空动词句漏报 {sents}"
    assert any("促进了边地发展" in x for x in sents), f"FAIL: 同句有手段不应免除该句 {sents}"
    print("✅ test_vague_verb_detection: 空动词抓出、三类不误报、逐句判")


def test_quota_detection():
    """引用红线：超长单条被抓、总量占比按 03 字数算、摘录小节外的引号不算。

    判据要点：只统计「关键原句摘录」小节（C 口径）——正文里的引号还用于强调/术语/反讽，
    把它们算成引文会让这个数字既不可比也不可改（同 §6.8 的取舍）。
    """
    from scan_source_tags import quota_scan
    d = _tmpdir()
    p = os.path.join(d, "01.md")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("**关键原句摘录**：\n")
        fh.write("> 「" + "甲" * 50 + "」（原书页 12）\n")     # 未超线
        fh.write("> 「" + "乙" * 120 + "」（原书页 13）\n")    # 超线
        fh.write("**下一步**：正文引号「" + "丙" * 60 + "」不是引文。\n")
    q = quota_scan([p], book_chars=10000)
    assert q["n"] == 2, f"FAIL: 应只统计摘录小节 2 条，实际 {q['n']}"
    assert len(q["over"]) == 1 and q["over"][0][2] == 120, f"FAIL: 超长条识别错 {q['over']}"
    assert q["total"] == 170, f"FAIL: 合计字数应为 50+120=170，实际 {q['total']}"
    assert abs(q["ratio"] - 1.7) < 0.01, f"FAIL: 占比应为 1.70%，实际 {q['ratio']}"
    # 不给 03 字数时只报单条，不编一个占比
    q2 = quota_scan([p], book_chars=0)
    assert q2["ratio"] is None, "FAIL: 无分母时占比应为 None（写「未算」），不得写 0"
    print("✅ test_quota_detection: 超长单条/总量占比/摘录小节口径")


if __name__ == "__main__":
    test_tag_counting()
    test_suspect_detection()
    test_quote_line_not_suspect()
    test_report_generated()
    test_strict_exit()
    test_hollow_detection()
    test_vague_verb_detection()
    test_quota_detection()
    print("\n✅ test_scan_source_tags 全部通过。")
