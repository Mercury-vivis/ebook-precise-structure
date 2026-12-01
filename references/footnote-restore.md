# 脚注与正文区分 · 操作手册（三路径）

> 归口：SKILL.md §3.11 是规范正文，本文件是操作细节与判据展开，不重复规范、不另立口径。
> 适用：三路径（路径三 PaddleOCR 三件套 / PDF 文字层 / EPUB）。统一输出形态 `> 〔注〕`；`>` 只作呈现、不作识别判据。批注 `〖批〗/〖注〗` 是另一套体系，见 `references/nonbody-recognition.md`。

## 一、背景：为什么需要这一步

`book_ocr.py` 预产出三件套时，若把 footnote 剥进 `<名>_版式区块.md`，`00_ingest_bookocr.py` 会按 label 拆到 `work/other_strip_log.md`（`[footnote]` 块）。这些脚注不回到 struct，后续精读与 03 里就看不到它——而脚注承载引文出处、版本校勘、文献信息，缺失即违反「03 是完整权威底本」。另一类更常见的是注文**没被剥离、却也没带任何标记**地混在正文流里（来源C），03 里与正文分不出，同样不是可引用底本。

SKILL.md §0.3 的纪律「剥离集须锁死 `{header, footer, number}`、保留 footnote」是对**预产出端**的要求；本机无法改上游配置。本手册是**消费端**的兜底：不论上游是否漂移，脚注都必须进 03。

## 二、三种来源的判定与处理

| 来源 | 怎么判 | 处理 |
|---|---|---|
| **A·被剥离** | `other_strip_log.md` 有 `[footnote]` 块，且 `fulltext_struct.txt` 相应页无 `> 〔注〕` 块 | 跑 `gen_footnote_restore.py --apply` 恢复 |
| **B·在正文且已有 `> `** | 干净 `.md` 自带 `> ①…` 引用块，进 struct 后 03 直接可见 | 不跑恢复脚本（跑了零改动）；00g 把它当「已标」出 `agree` / `over` 供核对，不自动改；精读原样保留 + 00z 形态归一 + 保守校对 |
| **C·在正文且无标记** | 注文混在正文段落流里，无 `>`、无统一标签（EPUB 的 `<aside>`/`<div class="footnote">` 被压平、PDF 同字号注释本、路径三未被剥离的注） | 跑 `00g_mark_footnotes.py` 出候选清单 → 逐条人裁 → `--apply` 原地加 `> 〔注〕` 前缀 |

判定不看「上游配置」这类无法在本地核实的前提，只看**本地文件的实际形态**。一本书可能多种来源并存（部分页脚注在正文、部分被剥），按页分别处理。上游信号双向都会错：正文可能被误剥进版式区块，注也可能与正文同字号，故识别结果一律只进候选清单交人复核，不自动落判。

**顺序铁律**：来源A 的恢复必须先于来源C 的标注，见第四节。

## 三、统一输出形态

一条脚注一行引用块：

```
> 〔注〕脚注原文
```

- **来源A**（恢复块）落在每页正文末尾、下一个页锚之前；一页多条多行、同页块相邻。**来源B/C 原地加前缀、不搬位置**——它们本就混在正文流里，搬动即改书。
- 脚注自带序号（`①②③`）原样保留，不重编号；原文含换行时逐行加 `>`，引用块连续。
- 块进 `fulltext_struct.txt` → assemble 原样进 03；闸B 反向零差异（struct 与 03 同在），**无需为脚注块另建 04 记录**。
- **`>` 只作呈现形态，不作识别判据**：「有 `>` 就是脚注」会把误排的正文块一并标成注；识别只走信号 + 人裁（§3.11）。若某书正文确有以 `> ` 排的引文，须人工排除。

## 四、脚本用法（两道脚本，顺序固定）

```bash
# ── ① 来源A：恢复被剥离的脚注 ──
python scripts/gen_footnote_restore.py --work <work>                 # 默认 dry-run，不写盘
python scripts/gen_footnote_restore.py --work <work> --apply         # 确认条数后落盘
python scripts/gen_footnote_restore.py --work <work> --strip --apply # 只删台账登记的块，逐字节还原

# ── ② 来源B/C：标注混在正文流里的注（三路径必做）──
python scripts/00g_mark_footnotes.py --work <work>                 # 出候选 + 报告 + 裁决模板
python scripts/00g_mark_footnotes.py --work <work> --check          # 校验裁决文件
python scripts/00g_mark_footnotes.py --work <work> --apply          # 按裁决落 `> 〔注〕`
python scripts/00g_mark_footnotes.py --work <work> --apply --strip  # 按台账逐字节回退
```

**顺序铁律（先恢复、后标注；回退相反）**：`gen_footnote_restore.py` 按「页内已有 `> 〔注〕` 块数 ≥ 数据源该页条数」判重。若先跑 00g 把正文注标成 `> 〔注〕`，这些行会被算进「已有块数」，恢复脚本误判该页已恢复、**静默漏掉真正被剥离的脚注**。这一步不报错，只能靠流程顺序防住。

- **00g 出什么**：`footnote_candidates.json`（phys／struct 行号／原文／信号／置信度／方向）、`footnote_report.md`（按页分组的人读视图）、`footnote_decisions.json`（裁决模板，只写要处理的）、`footnote_mark.json`（apply 台账）。信号按 `comm > note > geometry（仅横版）> text > continuation` 降序；方向 `miss`（漏标）/`agree`（已标且相符）/`over`（已标但形态可疑）。脚本**只呈现事实、不判定对错**，判断归人。
- **幂等**：恢复脚本按块数判重、00g 按「已带前缀即跳过 + 台账去重」判重，都不做文本逐字比对——精读阶段做过保守校对后重跑不会重复落。
- **回退**：两份脚本各按自己的台账逐字节还原，非本脚本所加的 `> 〔注〕` 不受影响；台账保留到交付完成。
- **无告警 / 退出码**：恢复脚本只输出流程信息（`[i]`/`[✔]`），0 正常（含「无数据源/零改动」）、2 = 无 `fulltext_struct.txt`；00g 亦恒 0（缺 struct 为 2），漏标不阻断。**不设闸**——完成靠第九节凭证，不靠退出码。

## 五、保守校对纪律（精读阶段人工，脚本不做）

- 只清明显 OCR 孤立噪声（孤立 `r.`、`R`、残符号）；**不改文献信息本身、不臆改 OCR 串行错乱**（引注次序颠倒等按原貌保留并记存疑）。
- 校改动走台账：转录层纠错登记 `corrections/*.json` 加 `"ocr": true`；不改信息、仅作判断说明的写 `work/04_dispositions.md`（并入 04 §4.4）。03 正文不留校改记号。
- **脚注旧形与 systematic 联动**：正文有 per-phys 补丁而脚注漏改，会造成闸B 正向残留（真阻断）。脚注块内的旧形若与正文 systematic 同族，把该通改覆盖到脚注（改 physical 为 `phys:"ALL"`），原 per-phys 标墓碑，再跑 `check_ledger.py <work>` 全量体检。

## 六、收尾

来源A 的恢复会插入新行、改变 struct 行数，恢复后**重算** `reading_progress.json/md`（按新行数），保证精读覆盖率仍 100%；这一步不做，覆盖率校验会因行数对不上而失败。00g 只加前缀、行数不变，不触发重算。改完重跑 `pipeline_assemble.py` 与 `check_book.py`。

## 七、实测样本（《陇右历史文化与地理研究_雍际春》，2026-11-21）

| 项 | 实测值 |
|---|---|
| 数据源 `[footnote]` 条数 | 304（每页 1 条） |
| 来源A apply 后脚注块数 | 304，页锚 501 不变 |
| 来源A 幂等二跑 | 0 改动 |
| 来源B（脚注已在正文）跑恢复 | 0 改动 |
| `--strip` 回退 | 逐字节一致（SHA256 同），行数 7700→7092 复原 |
| 回归测试 `test_footnote_restore.py` | 6/6 PASS（来源A/幂等/回退/来源B/校对容忍/解析） |
| 保守校对 | 清孤立 `r.` 1 条，文献信息与 OCR 串行原貌保留 |
| systematic 联动 | 4 条文献名旧形（黄溶→黄濬等）由 per-phys 改 systematic，原条标墓碑，闸B 残留归零 |

## 八、适用范围与边界

- **三路径都做脚注区分**，差别只在信号：路径三有 `<名>_blocks.jsonl`（默认产出／默认消费）→ `fulltext_raw.jsonl`，可用 `comm`/`note`/几何 + 文本四路信号；PDF 文字层路径走 `01a_raw.py --with-format` 出的同构 jsonl，用几何 + 文本两路；EPUB 无 jsonl 时只有文本形态轨（置信度低），必须逐条人工复核。
- 来源A 的 `gen_footnote_restore.py` 只消费路径三的 `other_strip_log.md` `[footnote]` 块；PDF/EPUB 无此数据源时跑它即零改动，属正常。
- 竖版排版不做几何硬算（横版通栏／字号判据在竖版原理性失效），吃上游语义信号 + 文本轨出候选清单人工复核，见 `references/nonbody-recognition.md`。
- 若脚注以 HTML `<sup>` + 文末注块形态存在（EPUB 注本／校点本），由 `01b_annotated.py` 按 profile 分流为 `〖注〗`，属批注体系，**不改成 `> 〔注〕`**。
- 脚注号形态归一（§3.6）与脚注本体区分（§3.11）是两件事，前者靠 `corrections/00z_footnote_form.json`，后者靠本手册两道脚本，互不替代。

## 九、完成判据（进入切章/派工前，不设闸）

1. `footnote_candidates.json` 与 `footnote_report.md` 已出（空清单也落盘）；
2. `footnote_decisions.json` 已落文件——**全 `skip` 也要写**，作为「已逐条复核」凭证；
3. `--check` 报出的未定位项已逐条处置；
4. `--apply` 后 `footnote_mark.json` 台账在，03 里 `> 〔注〕` 可见。

四条是流程纪律，由人核对；脚本不判定对错、不进闸。判注是语义判断，写成自动落盘就是假标记——它以「已识别」姿态进 03，后面无从分辨哪些是机器猜的。
