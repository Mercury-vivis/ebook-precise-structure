---
name: ebook-precise-structure
title: "电子书精确梳理（正确性优先）"
description: "电子书精确梳理（正确性优先）：把一本电子书变成『读得通、引得住、改得清』的书 + 一份读懂它的笔记。支持 OCR-PDF(有文字层)、EPUB、PaddleOCR三件套（路径三自动识别）3条路径（SEC 锚点体系）。交付五件（00–04）：补丁 corrections 台账 + patch_manifest 索引（deleted 不物理删）+ 04_改错留痕.md（台账主源 + diff 兜底）。三道闸：闸A 可读性抽检（测书）、闸B 书账互释（03 与 04 对得上）、闸C 主张有据（01 每条主张在 03 有无支撑句，报告项不阻断）。另配三项量化核查（数字一致性 / 覆盖问答题 / OCR 页级置信度）。02 第 2 节为全书论证骨架：自动层给每章主张密度与跨章主题矩阵，骨架本体由人写（`work/argument_skeleton.md`），未填显式标注。章级可用 `book_meta.chapters[].type` 覆写类型。00 第七节为图表与征引文献清单（表/图/书目带页锚）。笔记守引用红线（单条 ≤100 字、总量 ≤5%）与触发边界（摘要类 / 已是干净文本 / 单篇论文不该用本技能）。断点续跑先跑 `pipeline_state.py`：状态只认盘面证据，并报「交付后被手改」的重跑风险。已交付且人已校对的书走修订路径：书为真相源、定点改、04 留痕、禁止重算。"
version: 4.5.0
read_when:
 - 用户要求"梳理 / 精读 / 拆解 / 做笔记 / 提取"某本电子书（PDF / EPUB）
 - 用户提到"精确梳理""可引用笔记""带页码""回原文核对""按章节梳理""OCR纠错"
 - 用户要把一本书变成结构化知识资产（章节脉络 / 人名·战役·概念索引 / 时间轴表格 / 引用卡）
---

## 0 本心原则（第一条，高于一切）

> **内容正确与语义完整，重要性大于程序设计。**
> 如果内容是错的，反馈不了正确信息，检索不到、引用不准。

**本技能的最终目的**：把一本 OCR 烂书，变成一本**读得通、引得住、改得清**的书，外加一份让人快速读懂它的笔记。

**唯一判据**（不是"闸过不过"）：

> 随手翻开 03 的任意一页，读得通；拿这一页去 04 里查，查得到它改过什么、原文是什么。

由此派生四条铁律：

- **03_带页码全文 必须是"已纠错的权威底本"，不是"剥了书眉的原材料"。** 任何非平凡的 OCR 误读，必须在该文件被修正，并在 04_改错留痕.md 留痕。
- **零静默改动。** 每个字要么来自原 OCR 字节，要么来自带痕纠错；所有改动可逆、可溯源到原样。
- **设闸的目的是保护书，不是保护流程。** 闸有三种合法结局：
  - ① **闸过** → 继续。
  - ② **闸报的错确实是书的错** → 改书（或在台账改后重算），再跑。
  - ③ **闸报的错是闸自己的错**（测错对象、口径过时、与本书形态不符）→ **停工报告，附证据，交人裁定**；裁定放行后须在 00 的成书过程一节写明放行理由。

  **禁止的行为**：为了让闸通过而改输入、改计数、改闸的判据，却不动书。**判据永远是"书对不对"；闸报错而书是好的，说明该修的是闸。**
- **读原文优先。** 任何关于"这本书怎么样"的判断，下判断之前必须先贴出原文片段——至少 3 处，分布在不同章节。**禁止用计数、闸报告、git log、文件 mtime 代替读原文。** 判一份书况报告合不合格，先问：写这份报告的人，读过它引用的那几页吗？

#### 动手前先判定走哪条路径

| 情形 | 路径 | 做什么 |
|---|---|---|
| **书还没做出来**（首次梳理） | 生成路径 | 底本 → 台账 → 施加 → 03 |
| **书已存在且人已校对过** | **修订路径** | 以书为准，定点改 03 → 在 04 §四 记 `phys / 原文 / 改为 / 理由` → **禁止重算** |

**修订路径的三条硬规矩**：① **书是真相源**，台账降为参考资料，不得反向覆盖；② **每一处手改必须在 04 留痕**；③ **改完必须抽读上下文**（每处改完前后各 20 字），确认读得通——这是唯一不可省略的核验。

**什么时候必须重算**：只有"动结构"才重算——换底本、改通改规则、动页锚体系。零星错字（几十处以内、不动锚、不动章节）**一律手改 + 留痕，不重跑**。

#### 四种情形必须停工报告，不许自己想办法

1. 闸报错，但抽读原文发现书是好的 → **是闸错了**。
2. 补丁的 `old` 在原文找不到，但原文那处确实有错 → **是补丁写错了，不是书错了**。
3. 需要覆盖一份用户已人工校对过的成品 → **停，问**。
4. 台账与书冲突 → **书为准，停，报告**。

> 停工不是失败。**把"停工报告"设为合法且正确的行为，是让执行者不再绕行的唯一办法。**

#### 触发边界：三种情况不该用本技能

本技能的大部分工序在把 OCR 烂书变成**可引用底本**（纠错、页锚、台账、闸）。需求若不需要这个底本，这些工序就是空转，还会留下一堆与需求无关的文件。

| 情形 | 为什么不该用 | 该用哪个 |
|---|---|---|
| **只要「这本书讲了什么」**（读书笔记、书评、拆书稿、知识卡） | 这类产出不要求逐字回查的底本，也不需要页锚与改错台账；走一遍只是把摘要的成本抬上去 | `book-distillation` / `book-distiller`（摘要与蒸馏）、`deep-reading-coach`（读书引导） |
| **书本身已是干净排版文本**（正规 EPUB，无 OCR 错，不需要页锚） | 纠错与闸在测一个不存在的问题，`check_book` 只会报「无补丁可核」 | 直接读；若仍要可引用的整书本，只走 Stage 4 之后的组装，跳过 Stage 1–3 |
| **单篇论文 / 报告 / 网页（几十页，非整书）** | 章节切分、进度台账、五件交付都是为整书设计的；用在小文本上是流程空转，还平添五份文件 | 直接读，笔记按需写 |

**分界一句话**：本技能交付的是**底本 + 索引**，不是摘要。读者要「这本书讲了什么」，本技能的产出对他太重；读者要「这句话在第几页、改了哪个字、作者引了哪些史料」，才是本技能。

> 书库的目录治理与查重走 `bookshelf-steward`；已交付 03 的目录层级规整走 `ebook-03-restructure`（本技能的下游）。

#### 引用红线：单条 ≤100 字，总量 ≤5%

> 精读笔记的用途是「让人读懂这本书」，不是「把书抄一遍」。

- **单条 ≤100 字**：一条原文直引超过 100 字，须断引（首尾各留一段，中间用 `……`）或改转述、只保留关键短语。**例外**：不可分割的条文、判词、名录、名单可整段照录，但须在该条后写明「全文引：〈理由〉」。
- **总量 ≤5%**：交付件中原文直引合计字数不得超过 03 正文总字数的 5%（分母＝03 去空白后的字符数）。
- **两个数的由来**：100 字是「一条还能在一屏内读完」的实用上限；5% 是版权合理使用的常识线，也是「笔记不能变成摘抄本」的线。**实测基线**（51 本已交付中文书）：占比中位 0.41%、最高 1.91%，无一超 5%；单条超 100 字的 26 本。故 5% 是远未触及的安全线、**不是质量目标**，100 字是真会触发的日常线。
- **与既有「金句每节 ≤2 句、占叙述段 ≤40%」的分工**：那条管**笔记内部的密度**（防一节全在摘抄，分母是笔记本节）；本条管**引文自身的绝对上限**（防整段搬运与超量引用，分母是原书）。两条同时生效。
- **超长本身不是错**，是「读者不如直接去读 03」的信号。按此改，不必为凑字数硬砍。
- **机检**：`scan_source_tags.py --work <work> --out <交付目录>` 第六节列出超长单条（文件:行 / 字数 / 开头）与总量占比。

---

## 0.1 交付件说明（00–04）

> 下列 00/01/02/03/04 五份文档全部为必须交付的内容，没有例外！

| 文件 | 角色 | 用途 | 备注 |
| --- | --- | --- | --- |
| **00_梳理总览与目录对照.md** | 书级元数据 + 成书过程 + 检索清单 | 页码体系、目录↔页码对照、成书过程与遗留问题、图表与征引文献清单（第七节） | |
| **01_章节详解.md** | 逐章卡片 | 论题/概念/要点/原句（全带锚），语义问答与写材料主入口 | |
| **02_脉络与速查卡.md** | 概念+名句索引 | 关键词速查，带锚 | |
| **03_带页码全文.md** | 干净纠错全文 | 已纠错的权威底本（不含〔〕留痕与通改清单），引文核对与原文溯源。**超大字书可加 `--split03`（v2.7.0）**：按 `book_meta.books` 切成 `03_带页码全文_NN_单元名.md` 多册，本文件退为索引页（导航表），锚点与正文逐字不变；闸B/图引用/指纹的「03 全文」口径由 `_common.read_delivery03` / `sha256_delivery03` 统一拼接，不因分册放松 | |
| **04_改错留痕.md** | 全部改错记录 | §一通改总清单 / §二逐页明细 / §三一致性自校验 / §四撤销与人工修订 / §五交付指纹 | 详细规范见§6.3 |

> **五件各有一个不重叠的读者用途**：00 这本书是什么、怎么做的、还剩什么问题、图表与书目在哪；01 每章讲了什么；02 关键词速查；03 干净可引用的正文；04 每个字为什么改、第几页改了什么、撤销了哪些。书籍摸底与成书过程在 00；「经核实删除补丁」与人工修订登记在 04 §四。**读者要的是"这本书讲什么 + 改了哪些字"，不是"我过了几道闸"。**

### 0.1.1 交付判据（一句话，不必逐项背诵）

> **一次交付 = 闸A 抽检清单已逐条核过 + 闸B 书账互释通过 + 03 抽读通顺 + `check_book.py` 通过。** 闸A 清单与闸B 反向差异都是报告项、不阻断；`check_book.py` 的阻断项是闸B 正向残留与交付完整性（§6.1）。

- 闸的定义只在 §6.1 一处；`check_book.py`（落地状态见 §6.1）一把过：闸A（抽页扫混淆词典，输出「phys + 疑似片段」）、闸B（03 改动 ↔ 04 记录互释）、五件齐全、BOM/CRLF/占位符、03 图引用 ⊆ 交付 imgs//fig/ 实体、00–03 交付指纹（防 assemble 后手改）。
- **此处的「check_book 通过」= 对交付目录的完整跑**（含交付完整性）。assemble 内嵌的是预检（`--no-delivery`，00/01/02 未生成），**不等于终审**；定稿后 assemble 自动跑完整终检（§6.1），也可独立跑 `python scripts/check_book.py --work <work> --out <交付目录>`。
- **闸A 的清单指向书里的位置，不指向台账**——照着清单去改 03，不要照着清单去改补丁。
- 04 必须含 §一至§五（含「撤销与人工修订」），`patch_manifest.json` 已生成（删除只标 `deleted`，不物理删）。
- **交付前自问一句**：我读过这份 03 的几页？一页都没读过，就不许说它合格。

## 0.2 路径决策速查表（首次上手先看这张）

> **OCR-PDF**（用户已 OCR、含文字层）与 **EPUB**（无印刷页，用「阅读序章节号 SEC idx」作锚）常规路径。两条路径脚本**别混用**（混用会丢 02、覆盖率误判、引用错位；各自边界见 §3 Stage 2 / Stage 4 与 §3E）。路径三见下。**标题规整（01c 落标题 + 00f 定级）三路径都必做，见 §0.4；脚注与正文区分（恢复 + 标注）三路径都必做，见 §3.11。**

| 阶段 | OCR-PDF 路径（脚本） | EPUB 路径（脚本） | 关键产物 |
|---|---|---|---|
| Stage 0 受理与类型确认（人工） | 先定书类型（见 §3 Stage 0 任务受理）；`00_probe.py` 探文字层 | 同左；建 `book_meta.json` | 书类型锁定；`book_meta.json`（EPUB） |
| 表格审计（ingest后·Stage3前） | `00b_audit_tables.py --work <work>` → `table_audit.md` | 同左 | 表格分类/红旗清单（图谱表/需重建/碎片/粘连/表图后碎片噪音） |
| 碎片剥离（00b后·Stage3前） | `00c_strip_region_noise.py --work <work> --deliv <交付目录>`（先dry-run，再`--apply`）→ `region_noise_audit.md`/`region_noise_log.md` | 同左 | 表/图后OCR碎片行确定性剥离（**逐行分类+75%软容忍+部分剥离+整页排除表4类+img断链待补图保护+REGION 注释标记感知（`<!--REGION:…-->` 指定区段才剥；无 marker 页的疑似图片文字层仅标记不剥）**，有台账可恢复） |
| 图片缺口扫描（00c后·Stage3前） | `00d_scan_figure_gaps.py --work <work> --deliv <交付目录>`（或`--root`批量）→ `figure_gaps_report.md`/`.json` | 同左 | 图片缺口统一清单：A类=有<img>但引用图缺失（断链，00c已整页保护为待补图）、C类=无marker短行散字疑似整图页（排除标题/目录/版权页）；只读不写正文，交08补图 |
| 简繁码位抖动扫描（00d后·Stage3前·繁体底本必跑） | `00e_scan_simplify_leak.py --work <work>` → `simplify_leak_report.md`（依赖 opencc，见 §3.8 简繁码位抖动） | 同左（EPUB 出版社底本罕用） | 简形/繁形逐字比值三档表：通改候选 / 简形独占（疑整类泄漏，人工判）/ 混用占比高（新字形对，保留）；样例带 phys 定位；派工 brief 与终检共用此清单 |
| 图片补嵌（可选·00d标出后） | `08_backfill_figures.py --pdf … --pages N --work <work>`（**框架，单页示例，批量须用户批准**） | —（PDF 回渲） | `imgs/p{phys}_backfill.jpg` + silent 补丁骨架 |
| Stage 1 原样 fulltext | `01a_raw.py <pdf> <work>`（文字层缺失/劣化时改用 `01a_ocr.py <pdf> <work> [--backend auto\|paddle\|rapidocr] [--engine v6] [--workers N]`，重 OCR，产物同构；`--start/--limit` 抽样扫描仅覆盖部分页，产物写 `.partial` 后缀、不覆盖正式底本） | `01b_extract_epub.py <epub> <work>`；**注本/校点本改用 `01b_annotated.py <epub> <work> --profile <p.json>`**（v2.7.0：按底本 class 语义把注/校记/内条序号分流为 `〖注〗/〖校〗/〔N〕`，通用件会把注文压平进正文——注本引文即失真；先 `--dump-classes` 普查再写 profile，schema 见 `references/annotated-profile.md`） | `fulltext_raw.txt`（法医底本；抽样跑法只出 `fulltext_raw.partial.txt`/`page_index.partial.json`） |
| Stage 1.5 NCX 节锚细化（仅 EPUB） | — | `02_ncx_split_epub.py <epub> <work> [--apply]` | `fulltext_struct.txt` 重排 SEC 到节级（phys 连续 1..N）+ 重建 page_index/toc_tree/book_meta |
| Stage 1.6 落标题（PDF/EPUB 必做，路径三跳过） | `01c_add_headings.py --work <work> [--level N] [--dry-run]` | 同左（必须排在 Stage 1.5 之后） | `fulltext_struct.txt` 标题行加 `#` 前缀（幂等、可 `--strip` 回退）+ `work/headings_missed.json` 未命中清单；03 由 assemble 带出，闸B 零差异。**路径三不走本步**（上游已带 `#`）。落标题后还有定级一步，**完整工序与完成判据见 §0.4** |
| 非正文识别（可选·批注/汇校类书籍） | 路径一：`01a_raw.py <pdf> <work> --with-format` → `preprocess_nonbody.py --format-jsonl <jsonl> --text-out <out>`；路径三：`00_ingest_bookocr.py` **默认消费** `<名>_blocks.jsonl`（`book_ocr.py` 已默认产出；`--no-format-jsonl` 关闭；透传 `note/comm/col`）→ 同构 `fulltext_raw.jsonl` → `preprocess_nonbody.py`（**表格原图校验 + `table_image_missing.md`**：有表格结构无对应原图的清单，Stage 3 前人工判补） | `preprocess_nonbody.py --epub-dir <解包目录> --out-dir <标记后目录>`（需重新提取） | 批注 `〖批〗...〖/批〗`、通栏小字注文 `〖注〗...〖/注〗`（§3F）；全书正文锚定与版心四界由 `compute_frame` 与 00g 共用；竖版不做几何、物理边界见 §3F.4。**脚注不在此标记体系内，走 §3.11** |
| Stage 2 结构清洗 | `01b_struct.py <pdf> <work> [--offset …]`（重 OCR 底本改用 `--from-raw <fulltext_raw.txt>`，PDF 不参与） | 已并入 Stage 1，**无需跑** | `fulltext_struct.txt`（锚 + 未纠错） |
| 脚注号形态归一种子（Stage 2 后·Stage 3 前） | `gen_footnote_seed.py --work <work>`（路径三已由 `00_ingest_bookocr.py` 自动跑，不必单跑） | 同左 | `corrections/00z_footnote_form.json`（中文书且底本存在非标准形态时生成；西文书不生成） |
| 脚注本体恢复（Stage 2 后·Stage 3 前·来源A） | `gen_footnote_restore.py --work <work>`（默认 dry-run；`--apply` 落盘；`--strip` 按台账回退）；无 `[footnote]` 数据源即零改动 | 同左 | `fulltext_struct.txt` 页末 `> 〔注〕` 引用块 + `footnote_restore.json` 台账 |
| 脚注标注（**紧接恢复之后**·Stage 3 前·三路径必做） | `00g_mark_footnotes.py --work <work>` 出候选 → 人裁 `footnote_decisions.json` → `--apply` 落 `> 〔注〕`；`--apply --strip` 按台账回退 | 同左（PDF/EPUB 无格式附档时走文本形态轨，置信度低、更须人工复核） | `footnote_candidates.json` / `footnote_report.md` / `footnote_decisions.json` / `footnote_mark.json`；struct 原地加前缀，03 由 assemble 带出。**顺序不可颠倒，见 §3.11** |
| Stage 3 语义清洗 | LLM/Agent 产出 `corrections/*.json`；**每写一条补丁即验**：`check_ledger.py --one` 核 `old` 在该页真实存在、不多命中、不与已有补丁冲突；同族聚类推荐通改（同一正字 ≥2 种 OCR 错形自动聚类，候选清单头部输出「同族推荐通改」段落）；跨卷继承 `--inherit <已完成卷 proper_names 路径>`；**收尾偏页归位**：`05b_calibrate_phys.py --work <work>`（默认 dry-run 只报告；`--apply` 就地归位，幂等；判据六分：noop/syscover/ok/moved/multihit/unresolved） | 同左 | `corrections/*.json` |
| Stage 4 组装（03+04） | `pipeline_assemble.py --work --out --meta [--retrieval] [--tolerate-miss]`（内部自动调 `gen_patch_manifest.py` 更新 `patch_manifest.json`，失败即中止） | `assemble_epub.py --work --out --meta [--retrieval]`（**无** `--tolerate-miss`——PDF 路径专有；同样内部自动调 `gen_patch_manifest.py`） | 出 `03+04`（见 §3 Stage 4） |
| Stage 5 收尾核验与交付 | 并行 Agent + `pipeline_split.py` 切章；`check_book.py` 过闸A/闸B；00 补写「成书过程」一节 | 并行 Agent（SEC 切章）；同左 | `notes/*.md`、`corrections/*.json`、`00_梳理总览与目录对照.md` |
| Stage 6 生成 00/01/02 | **与 Stage 4 同一条 assemble 一并产出**（非独立一次运行） | 同左 | `00/01/02`（见 §3 Stage 6） |
| 图表与书目清单（00 第七节） | **assemble 自动产出**（现算，与本次 03 恒同步）；单独重抽用 `10_inventory.py --work <work> --out <交付目录>` | 同左 | `work/inventory.json` / `inventory.md`：表 / 图 / 征引书目三张清单，带页锚（§6.10） |
| 阶段状态与重跑风险 | `pipeline_state.py --work <work> --out <交付目录>`（断点续跑、接手他人半成品、准备重跑之前跑） | 同左 | `work/PIPELINE_STATE.md`：逐阶段状态 + 交付后手改清单（§2.2） |
| 收尾命名 | assemble 一步带前缀（交付目录名，去_OCR/_文字版标注），五件统一，无需 rename | 同左 | 五件（00/01/02/03/04） |
| 校验 | `check_book.py`（唯一内容类阻断＝闸B 正向残留；另有交付完整性阻断——五件齐全/BOM/CRLF/占位符/图引用。闸A 抽检清单、闸B 反向五类、交付指纹与预处理闭环均为报告项、不阻断；assemble 定稿后自动跑完整终检，§6.1）；`check_ledger.py`（补丁可落地性，事中提示）；`check_reading.py`（覆盖率 100%，测「行范围是否被声明」；`--evidence` 另核逐页关键句是否在该页逐字命中。**二者都不等于「真读过」**——真读靠纪律三：进度数字本人填 ＋ 终检分布核对 ＋ 定稿前抽问）；报告项 `04_check_citations.py --auto` / `scan_source_tags.py` / `export_proper_names.py`（定义见 §6.1）；量化核查 `check_claims.py`（闸C 主张有据）/ `check_numbers.py`（数字一致性）/ `probe_coverage.py`（覆盖问答题）/ `01a_ocr.py --low-score-warn`（OCR 页级置信度）（定义见 §6.9） | 同左（`check_book.py` 两路径共用） | `audit_report.md`、`correction_miss_log.md`、`patch_manifest.json`、`04_改错留痕.md` |
| 图版嵌入（可选·在 assemble 之后） | `06_embed_pdf_figures.py --pdf … --md … --pages N-M [--apply]` | `06b_embed_epub_figures.py <epub> <md> [--apply]`（图号通道）／`06c_embed_epub_slice_figs.py <epub> <03> [--apply]`（切片型·占位对齐通道） | 06/06b：图落 03 同层 `fig/` 子目录 + 03 引用 `fig/fig_图N.jpeg`；06c：图落 `imgs/` + 引用 `imgs/fig_….jpg`（§6.4） |
| 正文内嵌图版（可选·图与正文同页 / 无图号，先于 06） | `07_probe_page_figures.py --pdf <pdf> --out <dir> [--pages N-M]` → `07e_figcrop_refine.py --pdf <pdf> --out <dir> [--in probe.json]`（**旁路可选**：OCR 掩膜精裁，产物 `figcrop_refined.json` 无自动消费者，且裁图命名 `figNN_pNNN.png` 与 07b 期望 `fig_pNNNN_k.png` 不一致、未接线；核心库 `07d_figcrop_core.py` 由 07e 按路径动态加载）→ `07b_classify_figures.py --probe <json> --figdir <dir> --out <json>` → `07c_embed_figures.py --pdf <pdf> --md <03> --probe <json> --classify <json> [--apply]` | —（EPUB 走 §6.4 支） | `fig/fig_pNNNN_k.png` + 03 图片引用（§6.4） |

> 表中 `check_ledger.py` / `check_book.py` / `check_reading.py` 三个统一入口的落地状态见 §6.1。

**次级参数速查**（主参数见上表；各族常用旗标，完整以各脚本 `--help` 为准）：
- `gen_group_plan.py`：`--meta <book_meta>` / `--target-chars <每组目标字数>` / `--out <计划路径>`
- `gen_brief.py`：`--meta <book_meta>` / `--proper-names off|all|topic` `--topic <词>`（跨卷专名默认 off，见 §5.2；错形跨卷继承另走 `gen_error_forms.py --inherit <已完成卷 error_forms.txt>`）
- `gen_dispatch_brief.py`：同 `gen_group_plan` 派生（派工单一入口）；旗标 `--prev-experience` / `--simplify-leak` / `--proper-names` `--topic`
- `export_proper_names.py`：`--book <书名>` / `--min-len <最小词长>`
- `scan_source_tags.py`：`--notes <笔记目录>` / `--report <输出路径>`；报告五节——标签统计 / 分文件明细 / 疑似推断未标 / 空话套话 / 空动词句
- `check_environment.py`：`--group <依赖组>` / `--json`（环境体检）
- `split_volumes.py`：`--threshold <页数阈值>` / `--volumes <spec.json>` / `--title-pattern <正则>` / `--list-default-patterns` / `--apply --confirm`（语义路径落盘须双旗）
- `preprocess_nonbody.py`：`--format-jsonl` / `--epub-dir` / `--text-out <输出>` / `--annotation-classes <类别>`
- `00_ingest_bookocr.py`：`--format-jsonl` **默认开**（消费 `<名>_blocks.jsonl`），`--no-format-jsonl` 关（旧行为）
- `00g_mark_footnotes.py`：`--work <work>` / `--jsonl <附档>` / `--check` / `--apply` / `--apply --strip`
- `04_check_citations.py`：`--auto`（默认 C 口径：只核「关键原句摘录」）/ `--all-quotes`（旧全篇引号口径，默认不启用）/ 手工模式 `--checks` / `--min-len`
- `07_probe_page_figures.py`：`--text-source <pdf|ocr|auto>` / `--dense-fallback` / `--rect-json` / `--overlay` / `--anchor-md` / `--toc-max-lines`
- `06_embed_pdf_figures.py`：`--num-label <图号前缀，默认「附图」>` / `--width <图宽px>` / `--quality <JPEG质量>` / `--out-dir <图目录，默认 <md>/fig>`

**assemble 逃生旗（应急旁路，非默认，后果自负）**：`--no-error-forms`（跳过错字清单三项复扫）、`--force-systematic`（放行裸单字 systematic 通改，防「二→于」类误标全书静默改字）、`--no-fail`（历史兼容参数：补丁未命中已恒不阻断，本旗无实际作用）；PDF 路径另有 `--tolerate-miss`（上表）。另 `--miss-threshold <N>`（未命中补丁数超限才报，默认 10）。

## 0.3 路径三：PaddleOCR 三件套接入（自动识别 · 跳过 Stage 1+2 ）

> 适用：已有用 `book_ocr.py`（PPStructureV3 + GPU）预产出的「三件套」，**省去 Stage 1+2**（原样 fulltext / 结构清洗），直接进入 Stage 3 语义清洗与分章精读。

> **前置页锚规则**：`00_ingest_bookocr.py` 对无印页的前置页一律写 `book=None`（`fulltext_struct.txt` 锚写 `book=None`、`page_index.json` 写 `null`），自动推导与 `--offset/--pagemap` 手动覆盖同口径，不写负值或 0；正文印页与 `book_map_log.md` 的 `front_matter` 区间不变。根因、判定与执行点见 `references/RULE_bookocr_frontmatter_bookNone.md`。

**三件套（`book_ocr.py` 产物，位于同一目录）**：
- `<名>.md` —— 干净正文 + 逐页 `## PAGE phys=N` 锚（已剥书眉/页脚/页码；图表已转 HTML、图引用 `imgs/p{phys}_{label}_{n}.jpg`）
- `<名>_raw.md` —— 法医底本（未剥离，逐页 `## PAGE phys=N`），作 `fulltext_raw.txt` 溯源对照源（⬇ 缺则 Stage 3 审计无对照源，仍可读）
- `<名>_版式区块.md` —— 被剥区块附档（`## PAGE phys=N` + `- **[label]** 文本`），其中 `[number]` 块记录了**每页印页号码**
- `<名>_blocks.jsonl` —— **默认附带**的行级格式附档（每条 OCR 行一条：`text`/`bbox`/`size`/`color`/`score`；竖版另有 `note`/`comm`/`col`）。`book_ocr.py` / `vbook_ocr.py` 已默认产出（`--no-with-format` 可关），`00_ingest_bookocr.py` 默认消费成 `fulltext_raw.jsonl`。它不参与上方「三件套」自动识别（识别条件仍是三件 + `imgs/`），却是 §3F 与 §3.11 的判注依据。

**缺件处置（缺哪个会坏在哪，不要硬跑）**：

- **缺 `_版式区块.md`** → 没有印页号码来源，`book=M` 自动推导直接失效。两条出路：① 由 `_raw.md` 重建侧档——只收 `header`/`footer`/`number`/`table` 四类块（**不收 `merged_note`**，那是剥离日志，收了会把正文灌满）；**无标签行是正文块、不得并入上一块**（否则 `[number]` 块会吞掉整页正文）；页码里的中文数字须先折为阿拉伯数字（解析器只认 `\d+`）。② 改用手工 `--offset` / `--pagemap`，并在 00 的成书过程写明系人工给定。
- **缺 `imgs/`** → 03 图引用全部断链，按下文「图实体必须落交付目录」处置；确无图则走纯文本交付（03 不含图引用）。
- **`<名>.md` 混入版式残渣**（常见）：逐页元数据 HTML 注释（`<!-- … -->`）、整行页眉、竖排逐字断行。这些是 `book_ocr` 的版面产物，不是书的内容——Stage 3 前必须先清，否则精读落在假文本上，补丁与笔记一并作废。清完在 `04_dispositions.md` 记一段处置说明。
- **缺 `<名>_blocks.jsonl`** → 不阻断三件套接入，但 §3F 的 `preprocess_nonbody.py` 无输入、§3.11 的 00g 只能降级到文本形态轨（圈码／注号开头，置信度低）。先回预产出端确认是否被 `--no-with-format` 关掉；确实补不出时，00g 报告会写明「无格式附档」，人须逐条复核候选，并在 00 成书过程记一句。

**自动识别（无需用户声明路径三）**：当用户给的目录**同时含** `<名>.md` + `<名>_raw.md` + `<名>_版式区块.md` + `imgs/` 时，技能直接走路径三、跳过 Stage 1+2；用户只需说「精读 <三件套目录>」，与精读普通 PDF 的措辞一致。

**接入（纯文本转换）**：
```bash
# 解释器守卫（_interp_guard）会自动把脚本切到 EBOOK_PY 指定的 venv 重跑；下方直接用 python 即可（Windows PowerShell / macOS / Linux 通用）
python scripts/00_ingest_bookocr.py \
 --bookocr-dir "<三件套目录>" \
 --work "$EBOOK_WORK_ROOT/books/<书名>"
# 可选覆盖（仅当自动推导明显异常才用）：
# --offset N 印页偏移（book = phys - offset）
# --pagemap '{"6":5,"31":30}' 分段偏移
```
**book=M 全自动推导**：转换器从 `_版式区块.md` 的 `[number]` 块解析「每页印页号码」作锚点，**自行计算 phys↔book 对应**：
- 优先**众数偏移法** `book = phys - 众数偏移`（覆盖全书绝大多数页）；
- 锚点散布（如大量删页 / 双套页码导致漂移）时退化为**锚点插值**，相邻锚点间线性补值，物理页与印页的漂移由此兜住；
- 前页（`book<1`，封面/版权/前言等）自动标记为 `front_matter`，印页未校准、提示人工核对；
- `[number]` 里的插图号/脚注号噪声、OCR 乱码（如 `J`）、断档写入 `book_map_log.md` 供抽检。

转换器产出：`fulltext_struct.txt`（`<<<PAGE phys=N book=M>>>` 锚）、`fulltext_raw.txt`（若三件套含 `_raw.md`）、`fulltext_raw.jsonl`（默认接入 `blocks.jsonl` 时）、`header_strip_log.md`/`footer_strip_log.md`/`other_strip_log.md`、`page_index.json`、`book_map_log.md`（印页推导与异常标注）。**此后建议先跑 `00b_audit_tables.py --work <work>` 表格审计（输出 `table_audit.md`，含表/图后碎片噪音标记），再跑 `00c_strip_region_noise.py --work <work> --apply` 剥离表/图后碎片噪音（逐行分类+部分剥离+整页排除表4类[markdown标题/目录/版权/表格页]+img断链前置检查[缺失则整页保护为待补图不剥]，输出 `region_noise_log.md` 台账与 `region_noise_audit.md` 含「排除页」「待补图页」两节），再跑 `00d_scan_figure_gaps.py --work <work>` 扫描图片缺口（A断链/C文字层两类统一，只读报告，不写正文）；**繁体底本再跑 `00e_scan_simplify_leak.py --work <work>` 出简繁码位抖动三档表（§3.8 简繁码位抖动，结论写进派工 brief）**，再做**标题定级**（路径三已有 `#`，跳过 01c，直接跑 `00f_audit_headings.py` 定级）——**这是必做工序，完成判据见 §0.4**；随后按 §3.11 完成**脚注与正文区分**（先 `gen_footnote_restore.py` 恢复被剥离的注，再 `00g_mark_footnotes.py` 标注混在正文流里的注，顺序不可颠倒），完成后才进入 Stage 3+（corrections / pipeline_assemble.py），无需 Stage 1+2。**

**纪律**：
- 转换器只做格式转写，不改一字；剥离集须由预产出端 `book_ocr.py` 锁死 `{header, footer, number}`（保留 footnote/aside_text），否则破坏本技能学术溯源与边栏保留纪律。上游若已漂移、把 footnote 剥进附档，按 §3.11 恢复与标注，不要改转换器去追上游配置。
- **图版衔接**：book_ocr 三件套**本身已含图版**——`<名>.md` 里的 `imgs/p{phys}_{label}_{n}.jpg`（image 类）+ 结构化 `<table>`（table 类，PPStructureV3 已转 HTML）均带 phys 定位，经 Stage 3 → assemble → 03 链路**自然保留**（assemble 不碰图，只转文本；pipeline_assemble.py 无图处理代码）。故 Tier1 图版处理：
 - **跳过 §6.4 的 `06_` 整页图版页和 §6.4 的 `07_` 正文内嵌图探测**——其与 book_ocr 的 `image` 裁图完全重叠，复用已嵌裁图即可，**省掉 PDF 整页 raster + bbox 探测 + 精修 + 分类 + 裁切**；表格已是 HTML，连 `06_` 都不需。
 - **纪律**：默认不跑 `07_`；若误跑会与 book_ocr 的 `imgs/p{phys}_*` 引用并存导致重复嵌图。Stage 3 不得删 `imgs/` 引用；assemble 后**核验** `grep -c 'imgs/p[0-9]'` 图引用确实进入 03。
 - **图实体必须落交付目录**：03 里的 `imgs/p{phys}_*.jpg` 是**相对 03 所在交付目录**的路径，而 `00_ingest_bookocr.py` 只把源 imgs/ 同步到 `work/imgs/`（加工层）——只交五件 md 不交 imgs/＝03 图全部断链。**v2.2.0 起由 assemble 定稿自动同步**（`work/imgs/` → 交付目录同名子目录，`copytree(dirs_exist_ok=True)`；历史上为手工步骤，漏做只在终检断链时暴露）。核验口径＝「03 引用集合 ⊆ 交付 imgs/ 文件集合」（只数引用条数验不出断链）。
- **图版回收（v2.3.3 起·交付落定后的必做收尾）**：同一批图会同时存在于三处——`Book_raw/<书>/imgs/`（book_ocr 源）、`work/books/<书>/imgs/`（加工层）、交付目录 `imgs/`（03 的引用目标）。三份长期并存是纯占用，**交付方明确同意后才回收**（默认只清 `work/` 副本，`Book_raw/` 永不自动删；确需删 raw 须显式 `--purge-raw` 并二次确认），顺序不可颠倒：
  1. **前置断言（硬门槛，不过不回收）**：① `03`（含 `01/02/04` 等凡引用图者）的 `imgs/`·`fig/` 引用集合 ⊆ 交付目录实体集合，**断链数必须为 0**；② 交付目录 `imgs/`·`fig/` 非空（该书确有图）。任一不满足 → **停工先修**：缺图补图；确定不再要的图，从文档里删掉该引用并让 03 与 04 保持互释（删引用属正文改动，须在 04 留痕）。
  2. **只删「交付侧已有同名同字节」的图**：逐文件比对，`work/books/<书>/imgs|fig/` 中凡交付目录存在**同名且 md5 相同**者才删（默认不碰 `Book_raw/`；`--purge-raw` 时同理对 raw 比对删除）。**交付侧没有的一律保留**——那是唯一副本。只比文件名不比内容＝假安全，禁止。
  3. **删除用 `os.remove` 直删（work/ 副本）**：`work/` 副本本就是从交付目录可回拷的冗余，丢进回收站只是换个地方继续占盘，故直删；`Book_raw/` 仅在显式 `--purge-raw` 时删除，且删除前二次确认。
  4. **留档一处**：在 `00_梳理总览` 的「成书过程」加一行——`图版回收：交付 imgs N 张（md5 校一致）；删 work M 张 / Book_raw K 张；交付侧独有 J 张已保留`。**不进 04**（04 只记正文改错，不记文件清理）。
  5. **纯文本交付的例外**：该书 `03` 无任何图引用时，`imgs/` 全是未使用素材——**保留 `Book_raw` 那份作素材**，只删 `work/imgs/`（工作副本）；交付目录本无该子目录，不必处理。（与默认行为一致：`Book_raw/` 默认不删。）
  6. **回滚口径**：交付侧保留完整实体，任何时候可 `copytree` 回 `work/imgs/` 重跑 assemble，故回收**不损可重跑性**；但回收后不可再指望从 `work/` 或 `Book_raw/` 取回已删实体。
  7. **自动化落地（v2.5.0）**：以上 1–6 步由 `scripts/09_cleanup_after_delivery.py` 执行，不再手工逐文件比对。流程：① `00_ingest_bookocr.py` 末尾写 `work/bookocr_dir.txt`（记录 raw 真实路径，避免按书名拼路径遇 `_OCR`/改名而错位）；② `pipeline_assemble.py` 终检通过后，若 `bookocr_dir.txt` 在且未回收（无 `cleanup_log.md`），stdout 打印下一步命令；③ 交付收尾、经交付方确认后跑 `python scripts/09_cleanup_after_delivery.py --work <work>`（先 dry-run 列清单，确认后加 `--apply`；默认只清 `work/` 副本，删 `Book_raw/` 须显式 `--purge-raw`）。前置硬门槛（五件齐 / gate_report 结论「通过」/ 图断链=0 / 幂等）任一不过即退出不删。留档写两处：`work/00_after.md` 追加「图版回收」段（成书过程源头，下次 assemble 自动并入 00 并计入指纹，脚本同步更新当前 00 与 04 §五 的 00 指纹）+ `work/cleanup_log.md` 机器可读完整清单（文件名/md5/大小/处置/保留原因）。**防静默三层**：流程层（本条目）+ 提示层（assemble 末尾打印）+ 核验层（`check_book.py`「图版清理」报告项写入 gate_report.md，未回收即 ⚠️，不阻断但不得无视）。**两处口径（v2.6.2）**：① 00 指纹用 `_sha256()` 计算——字段名即 `00=sha256:`，此前误用 md5 写入 32 hex，与 `check_book` 的 sha256 校验口径冲突（实测表现为「00 sha256 与 04 登记不符」误报）；指纹正则按 32–64 位匹配，历史写坏的值能被重新覆盖修正。② stdout 与留痕加**盘面自检**：dry-run 与 apply 是两次独立扫描，期间若有外部增删，只有自检能看见——上游本次扫描少于 final 即逐位置报出并写入 `cleanup_log.md`，措辞只写「本次扫描时已不在盘面」，**不写「上游本就没有」**（那是脚本无法验证的推断，实测遇到过外部先删 49 张、脚本把差额错记为 final 独有）。清理日志同时记「扫描快照：final/work/raw 三个数」，便于事后对账。回归：`scripts/test_cleanup_09.py`（3 例：正常回收指纹 sha256 / 上游缺图如实报 / 32 hex 坏指纹可修）。重跑 assemble 幂等：`work/imgs` 已删时 copytree 段按 `isdir` 跳过（图的权威位置在 final/，不反向拷回 work）。

## 0.4 标题规整（三路径必做 · 落标题 + 定级）

**为什么必做**：标题是 00 目录对照、01 篇序、02 分组与闸A 抽样的骨架，标错或漏标，往下全歪。而闸A 只扫混淆词典、闸B 只认「纯插入 `#`」的结构标注（§6.1、§6.1.2），都不查标题标得对不对——**标题规整这件事没有任何闸替你把关，必须人工完成**。

**这是两道工序，不是一个动作**，顺序固定：**先 01c 落标题 → 后 00f 定级**。00f 的 `HEAD_RE` 只认已有的 `#{1,6}`（脚本:72），struct 里没有标题时它一个也扫不到；反过来先定级再落标题，层级就白定了。

| 工序 | 脚本 | 做什么 | 依据 | 三路径差异 |
|---|---|---|---|---|
| ① 落标题 | `01c_add_headings.py` | 给归一后等值的行加 `#` 前缀 | `book_meta.headings[].level` / `chapters[].level`（1–6） | **PDF / EPUB 必跑**；路径三跳过（上游 OCR 已带 `#`，脚本遇前缀即跳过） |
| ② 定级 | `00f_audit_headings.py` | 改已有 `#` 的层级、剥误标 | 人读 `heading_map.md` + 目录对账后写裁决 | **三路径都必跑**（EPUB 的 h 标签同样可能被出版社标错） |

**命令**：

```bash
# ① 落标题（PDF / EPUB）
python scripts/01c_add_headings.py --work <work> --dry-run   # 先看命中
python scripts/01c_add_headings.py --work <work> [--level 2]
# 未命中项落 work/headings_missed.json；--strip 可整体回退

# ② 定级（三路径）
python scripts/00f_audit_headings.py --work <work>              # 参考视图：出标题地图 + 空白模板
python scripts/00f_audit_headings.py --work <work> --toc <目录>  # 同上，并与目录对账（EPUB 自动取 toc_tree.json）
# 人读地图，把要改的条目写进 heading_decisions.json（只写要改的，未写即保持原样）
python scripts/00f_audit_headings.py --work <work> --check      # 校验裁决文件本身；缺文件只提示，不阻断
python scripts/00f_audit_headings.py --work <work> --apply      # 按裁决改 struct + 追加 work/04_dispositions.md
python scripts/00f_audit_headings.py --work <work> --fix-blank  # 标题前后空行归一（独立开关）
```

**为什么脚本只能呈现事实、判断归人**：「哪一行该是标题」是语义判断。古籍里「墾田」「州境」是正文条目字段，「卷一關內道一」却是合法标题；现代书里「第一章 绪论」是标题，「1.1 研究缘起」又可能只是小节编号。**任何写死在脚本里的词表都只覆盖写它的那一本书**——换本书就从帮忙变成添乱。故 00f 不判「误标」、不出「候选」、不预填动作、不设通过/不通过，报告里每条都只是事实。

- **01c 的未命中清单**：`work/headings_missed.json` 逐条记 `no_equal_line`（归一后无等值行，**需人核**）与 `already_prefixed`（块内已有 `#`，幂等跳过、非问题），附期望文本／层级／phys 范围／来源。`pending` 数即需处置的条数。**不设闸、不改退出码**，但流程要求 pending 逐条处置（改 `book_meta` 后重跑 01c）才进入下一步；空清单即"全部命中"的凭证。
- **00f 参考视图给什么**：`heading_map.md` 按印页分组列出**全部**标题（行号／层级／标题／上文／下文），后附「形态事实」表——首个标题非 1 级、层级跳跃、以句读结尾、仅 1–2 字。形态事实只说明「形状如此」，**不构成判定**。`heading_map.json` 为机读版。
- **目录对账（比形态事实更硬）**：把正文标题逐条对到目录条目，报「一致／部分一致／目录无此条／层级 目录 N 级、正文 M 级」，另列「目录有、正文未见」。目录来源：`--toc <清单>` 或自动探测 `work/toc_tree.json`（EPUB 已有、无需人工整理）。**基准是这本书自己的目录，不是脚本内置规则**。目录本身也会漏条、OCR 错字、编号体系不同，所以「对不上」只说明两边不一致，谁对谁错仍由人判。
- **裁决只写要改的**：`heading_decisions.json` 的 `decisions` 为空即「全部保持原样」。动作 `strip`（去 `#` 变正文）／`set1..set6`（改层级）／`keep`（显式记录看过、不改）。**`strip` 与 `setN` 必须写 `reason`**——判据是人读出来的，不写就无从复核。脚本只执行人写死的动作、落盘前自核验、写完回读；未写进裁决的一律不动。
- **校验只管「裁决文件能不能用」**：id 是否在当前标题集合、动作是否合法、`reason` 是否缺失、`_meta.heading_count` 与 `struct_sha256` 是否与当前 struct 一致（防漂移）。缺裁决文件返回 0 并提示「视为全部保持原样」——**脚本不阻断，但流程不认它是完成**。
- **空行是排版，不是语义**：`--fix-blank` 独立开关，默认不做；不与裁决混在一起。
- **落痕与重跑**：有实际改动才写 `work/04_dispositions.md`（改动项＋人工判据），由 `gen_correction_ledger.py` 并入 04 §四 4.4；全为保留则不写。标题是结构标注、非文字纠错，**不进 corrections 台账**，闸B 书账互释口径不变。改完重跑 `pipeline_assemble.py` 与 `check_book.py`。
- **提示层**：`check_book.py` 的「预处理闭环」会报标题结构状态——有 `heading_decisions.json` 报 ✅；只出参考视图未裁决报 ⚠️；未出视图报中性提示。它只回答「人有没有看过」，不评标题对不对，也不阻断。

**完成判据（进入切章/派工前必须全部可见）**：

1. struct 里有 `#` 标题（01c 已落 / 路径三上游已带）；
2. `work/headings_missed.json` 存在且 `pending=0`（或 pending 项已逐条处置）；
3. `work/heading_decisions.json` 存在——**即使全 `keep` 也要落文件**，并在 `_meta.note` 写「已对照 heading_map.md 与目录逐条核对」；缺此文件视为未完成；
4. 有层级改动时 `work/04_dispositions.md` 有对应留痕。

**不设闸**：以上四条是流程纪律，由人核对；`check_book` 的标题提示仍是报告项、不进退出码（§6.1「标题层级不做闸」口径不变）。

- **回归**：`scripts/test_00f_audit_headings.py`（17 组）／`scripts/test_01c_add_headings.py`（6 组：含未命中清单落盘、pending 与已有前缀分记）。

## 1 执行纪律与注意事项（强制）

**开工前先做环境自检**（依赖未装会在 Stage 1/3 才炸，排查成本高）：

```bash
# 解释器守卫（_interp_guard）会自动把脚本切到 EBOOK_PY 指定的 venv 重跑；下方直接用 python 即可（Windows PowerShell / macOS / Linux 通用）
python scripts/check_environment.py
```

依赖清单的单一真相源是 `skill-dependencies.json`（自检脚本只消费它，不在代码里另写包名）；安装命令与踩坑见 `references/setup-guide.md`。

**解释器由脚本自选（解释器守卫）**：脚本被任何解释器唤起时，若 `EBOOK_PY` 指向的 venv 存在且与当前不同，自动用该 venv 重跑（同参数、同环境变量、同工作目录，**并透传退出码**——退出码即闸，透传不能省）。依赖只装 `EBOOK_PY` 指定的 venv，不往托管解释器补装。
- `EBOOK_PY` 指向**本机自建 venv** 的解释器（各机路径自定，建议设为持久环境变量；**不写死具体盘符/机器名**，换机只改该变量即可）；
- `EBOOK_PY` 未设置或目标不存在时，按当前解释器运行，`check_environment.py` 如实报告缺失（不谎报齐备）；
- 改脚本时：守卫必须在第三方 import 之前；`_common` / `_fig_common` 已内置，其余脚本按 `_interp_guard.py` docstring 在文件头补两行。

> **本节是技能执行的强制纪律，高于一切流程优化和效率考量。违反本节任何一条即视为任务不合格，必须返工。**

### 纪律一：补丁创建前必须核实

- 每一条补丁创建前，必须先在 `fulltext_struct.txt` 中用 Grep 搜索确认错误真实存在（至少 1 处匹配），未核实不得创建。
- 补丁的 `reason` 字段必须标注"已核实原文存在 N 处匹配"。
- **核实不只是「查一下 old 在不在」**：完整口径见 §6.1.3（存在 / 多命中 / 冲突），其中最容易被漏掉的是**冲突**——这处是否已有带更长上下文的旧补丁覆盖同一位置（查 `corrections/*.json` 台账）。漏掉它的后果：同一处建两条补丁，`check_ledger` 报「同页重叠」（只提示、不阻断），assemble 按长 `old` 优先**静默丢弃**短的一条——新增那条从此永不生效，而书看上去是干净的。
- **`fulltext_struct.txt` 是施加补丁之前的底本快照，不是书的现状**：台账里早已修过的字，在它里面永远原样躺着。**故不能用它判断「这处改过没有」「这个错字是不是还没修」**——这类问题只有两个查法：查 `corrections/*.json` 台账，或查已落盘的 03（`fulltext_clean.txt` 同理）。

### 纪律二：补丁生命周期（未命中不得直接删）

- 组装报告中的未命中补丁不得直接删除：先核实 old 是否写错（写错就改对）；确属不存在的，须先在 `04_改错留痕.md` §四「撤销与人工修订」逐条登记（补丁文件/phys/old/new/reason/搜索关键词/结果/日期），并以 `correction_miss_log.md` 快照作依据，之后才能从 `corrections/` 删除。
- 删除只标 `status:"deleted"`（不物理删、不依赖 git）；`deleted:true` 是无效写法——工具不认它，补丁会被当 active 施加，`check_ledger.py --strict` 会直接报 ERROR。
- 不得以「减少未命中数」为目标处理补丁，也不得为了让闸通过而改计数、改判据——那是清闸，不是纠错。

### 纪律三：全量精读 100% 覆盖
- 必须逐字阅读 `fulltext_struct.txt` 的**每一行**，100% 覆盖。
- 必须有客观进度记录：在工作目录创建 `reading_progress.md`，分批读取（每批 ≤500 行），记录已读行数范围和该批发现的错误数量。
- **进度数字本人填**：`read_lines`（本批实读行数）、`found_errors`、`evidence[].quote` 三项须由阅读者本人回填；辅助脚本只许产出页号骨架与**空的** quote 槽位，不得写这三项内容。用 `hi - lo + 1` 的批次行数冒充实读行数，视同未读。
- **终检一次分布核对（报告项，不阻断）**：`read_lines` 总量、corrections 台账的 phys 覆盖、evidence 的 phys 覆盖，三者须相称。读了上千行而台账 page 覆盖不足全书六成，是异常信号，报出来人工判断。**不设为阻断闸**——干净的书本来就有整批零错，逐批卡只会制造噪音。
- **定稿前抽问（唯一不可代劳的判据）**：由未参与本书的人（Vivis 或另一台机）从底本**现场**随机抽 3 页出题，问只有真读过才答得出的内容（该页举了哪个例子、反驳了谁、数字是多少）。答不出或答错，视为未读，退回重读。脚本查不了这一项，措辞也绕不过——因为题是现场出的。
- 全部读完后，必须统计总已读行数，与 `fulltext_struct.txt` 总行数对比，确认 100% 覆盖。
- **严禁**使用"核心内容""重点部分""关键章节""主要论点"等说法跳过任何部分。

### 纪律四：零静默改动

- **定义**：凡改动 03 正文任何一个字，必须在 04 有对应记录，含 `phys / 原文 / 改为 / 理由`。**「改了但查不到」即静默改动，任务不合格。**
- **两条路径各自怎么留痕**：生成路径——登记 `corrections/*.json`，assemble 自动生成 04 §一/§二；修订路径——以书为准定点改 03，同批把该处写入 04 §四。两路径都不在 03 正文留 `〔〕` 记号、不写通改清单（§3.1）。
- **可逆的落点**：04 记录 + `fulltext_raw.txt`（逐字未改的法医底本）二者对齐，任一改动都能回到原样。转录层纠错（我方 OCR 误读、非原书之误）在 04 归入「ocr转录层纠错」类。
- **改完必读**：每处改动抽读前后各 20 字，确认读得通；结果记入 00 的成书过程。04 记得再全，读不通也是不合格。

### 纪律五：操作速查

| 事项 | 做法 |
|---|---|
| 纠错不造错 | 形近字互换补丁（己↔已、曰↔日、刺↔剌、汎↔氾）**须带上下文或词边界，禁裸串全替换**；应用报告标注"无上下文形近互换"供人工复核 |
| 回读验证 | 组装后按闸A 抽检清单回读，抽到的每一页都记"已读过"（清单为空也要记），结果写进 00 的成书过程；**以磁盘落盘实况为准**，不以工具 success 为准；纳入版本控制时再比对 `git diff`——既查"该改未改"，也查"已写被回退" |
| PDF / EPUB 脚本边界 | 结构清洗 `01b_struct.py`（PDF）↔ `01b_extract_epub.py`（EPUB）；组装 `pipeline_assemble.py`（PDF）↔ `assemble_epub.py`（EPUB）。混用会丢 02、覆盖率误判、引用错位 |
| 多套页码（仅 PDF） | 前辅文/正文/附录各自起算时 OFFSET 分段、换算表入 03 头部；EPUB 无此问题（锚即 SEC idx） |
| 夹注 vs 脚注（古籍） | 集注交嵌 → 保留〔夹注〕标记；页脚独立小字号 → 剥离另存。混淆是古籍失真最高频源 |
| 批注类书籍 | 行内夹批/侧批/眉批标 `〖批〗`、版心内通栏小字标 `〖注〗`；触发条件与识别机制见 `references/nonbody-recognition.md` |
| 多卷合订本 | phys 页数 >3000 先跑 `split_volumes.py`；拆分模型与边界检测见 `references/multi-volume.md` |

---

## 2 目录约定（按书隔离，防覆盖——关键！）

每本书独立成目，绝不共用通用文件名。

下文涉及**两个根**，各用环境变量指代——真实路径只在本处出现一次（单一真相源），换机器 / 换根时改这里或设环境变量覆盖即可，不必全文搜改（与 §1 的 `PY` 同一写法）：

```bash
EBOOK_WORK_ROOT="${EBOOK_WORK_ROOT:-<你的加工根>/.work}"   # 加工层 .work 目录本身，须在本机非同步盘
EBOOK_DELIV_ROOT="${EBOOK_DELIV_ROOT:-<你的交付库根>}"      # 交付根：成果所在的库目录
```

**命名与库级脚本一致**：`EBOOK_WORK_ROOT` 的值是 `.work` **目录本身**（不是它的父目录），库 `_tools/` 多个脚本同用此变量；`EBOOK_DELIV_ROOT` 供 `00c` / `00d` 缺省 `--deliv` 时解析交付目录。

⚠️ **两个根不是同一个目录**（2026-10-25 起加工层移出 OneDrive；实例：`EBOOK_WORK_ROOT=E:/Books_work/.work`、`EBOOK_DELIV_ROOT=E:/OneDrive/Workspace/Books_final`）。**照旧写 `<交付库根>/.work/...` 会把加工层静默建回同步盘**。入口脚本的建目录动作已由 `_work_guard.ensure_work_dir()` 把守：**只允许在既有的 `.work/books/` 下加新书，父目录不存在即硬失败（exit 2）并给出应有形态**；但 `EBOOK_WORK_ROOT` 若设错，写出去的脏数据仍要人工清理——守卫拦的是"凭空造树"，拦不住"指对了根、写错了书"。

- **工作数据** → `$EBOOK_WORK_ROOT/books/<书名>/`
 - `fulltext_raw.txt`（**原样法医底本**：仅加 `<<<PAGE phys=N>>>` 标记，不剥书眉、不改一个字——所有纠错的对照源）
   - ⚠️ **锚只有 `phys`、无 `book=`**（EPUB 路径为 `<<<SEC idx=N title=...>>>`）。图版类脚本（`00b`/`00c`/`00d`/`00e`）与 `pipeline_split.py` 只认 `fulltext_struct.txt` 的 `phys=N book=M` 锚；**拿 raw 顶替 struct 会静默得到 0 页**，不是报错。
 - `fulltext_struct.txt`（结构清洗后：剥书眉/页脚 + `<<<PAGE phys=N book=M>>>` 锚，**仍保留原 OCR 字节，未纠错**。**EPUB 同此锚格式**：物理页 `phys` 与原书页 `book` 都取「阅读序章节号 SEC idx」（`phys=book=N`，无印刷页），由 `01b_extract_epub.py` 产出）
 - `page_index.json`（物理页 ↔ 原书页映射）
 - `chapters/`（按章切分的结构文本，双标记）
 - `notes/`（各并行 Agent 的分析笔记）
 - `header_strip_log.md` / `footer_strip_log.md`（页眉/页脚剥离日志，可溯源可恢复）
 - `PIPELINE_STATE.md`（阶段状态与重跑风险；由 `pipeline_state.py` 从盘面事实生成，**非手填**，§2.2）
 - `inventory.json` / `inventory.md`（图表与征引书目清单；assemble 现算落盘，§6.10）
- **交付笔记** → `$EBOOK_DELIV_ROOT/<书名>/`（最终交付目录，固定落此，不再落 `.workbuddy/outputs`；目录名与工作目录 `.work/books/<书名>` **同名直连，一律不带任何后缀**）
 - 命名规范：所有交付件**直接带交付目录名前缀**（去掉 `_OCR` / `_文字版` 等加工标注，assemble 脚本内联 `derive_prefix` 一步到位，五件统一）：`<前缀>00_梳理总览与目录对照.md`、`<前缀>01_章节详解.md`、`<前缀>02_脉络与速查卡.md`、`<前缀>03_带页码全文.md`、`<前缀>04_改错留痕.md`。

 - **图片实体随五件同落交付目录**：凡 03 引用 `imgs/…`（路径三 book_ocr 裁图、`06c_` 切片型图）或 `fig/…`（`06`/`06b` 整页图版、`07c` 正文内嵌图），**v2.2.0 起由 assemble 定稿自动同步** `work/imgs/`、`work/fig/` 到 `$EBOOK_DELIV_ROOT/<书名>/` 下同名子目录（历史上为手工步骤）——03 的图引用是相对交付目录的路径，缺实体即断链；两个子目录均须在 `check_book.py` 断链核验（认 `imgs/`·`fig/` 前缀）下保持非断链（路径三详见 §0.3 图版衔接）。

- **`00c` / `00d` 的交付目录：显式 `--deliv` 或设 `EBOOK_DELIV_ROOT`**。解析顺序＝`--deliv` → `EBOOK_DELIV_ROOT/<书名>` → 按 `.work` 标记沿 `--work` 上找交付根（仅老布局 `work = <交付根>/.work/books/<书>` 成立）→ 上跳三层兜底。两个根分开后后两步会认到 `$EBOOK_WORK_ROOT/../<书名>`（不存在）→ 把已同步到交付目录的图判成缺失，**A 类断链误报**。

下一本书自动新建独立目录，互不覆盖。

---

### 2.1 覆盖升级（换底本重出）时旧工作文件必须先隔离

`corrections/` 与 `notes/` 里的旧轮次文件会被 assemble 一并加载。换底本重做时若只换 `fulltext_*`，上一轮基于劣化底本的补丁与笔记仍会照旧施加到新底本上。

收工清点两条判据：

- `corrections/` 的文件集合应等于本轮的分组数，多一个即漏隔离；

- assemble 日志里的「加载补丁 N 条」应与本轮提交条数一致，多出来的部分来源必在旧轮次。

---

### 2.2 阶段状态机（`pipeline_state.py`）：断点续跑与重跑风险

**它回答两个问题，且只用盘面证据回答**：① 这本书做到哪一步；② 现在重跑 assemble 会丢什么。

```bash
python scripts/pipeline_state.py --work <work> --out <交付目录> [--json] [--no-reading-check]
```

**为什么不让人手填**：手填的是声明。停了几天再回来，看到「阶段 3 已完成」判断不了这句话今天还成不成立——底本换过吗？03 交付后被手改过吗？故本脚本一律从产物推断：没有 `fulltext_struct.txt` 就是没做结构清洗；没有 100% 覆盖记录就是「未证明读完」；04 里没有指纹就是「未定稿」。**拿不出证据的一律「未开始」，不采信任何历史说法。**

**判据表**（状态只由下列事实决定）：

| 阶段 | 算「已完成」的硬证据 |
|---|---|
| S0 受理 | `book_meta.json` 含 book / type / chapters |
| S1 底本 | `fulltext_raw.txt` 含 `<<<PAGE` 锚 |
| S2 结构 | `fulltext_struct.txt` 的锚**带 `book=`**（锚只有 `phys=` 说明是 raw 顶替，下游会静默得 0 页） |
| P 预处理 | 00b–00f 五件产物（**可选**：缺件只记「◻ 可选未做」，不占「下一步」） |
| S3 精读 | `corrections/*.json` + `notes/*.md` + 覆盖率 100%（覆盖率优先取 `audit_report.md` 的实算行，没有才现跑 `check_reading.py`） |
| S4 组装 | 交付目录 03 与 04 **同时**存在 |
| S5 终检 | `gate_report.md` 的「- 结论：」行以「通过」开头。**不按字样判**：报告里满篇「报告项，不阻断」，按字样判会把合格交付报成未通过 |
| S6 三件 | 00/01/02 齐 |
| S7 定稿 | 04 §五 的指纹与当前 00–03 逐件一致 |

**第二项职责是重跑风险**：`04_改错留痕.md` §五 记着 00/01/02/03 的 sha256（assemble 定稿前算）。当前值与之不符，说明交付后有人改过该件——**此时重跑 assemble 会把那些改动覆盖且事后不可查**（新 03 只体现台账里的改动，手改部分不留痕）。

> 这不是理论风险：全库 394 本有 04 台账的书里，165 本的 03 在交付后被改过（多为 `ebook-03-restructure` 的目录块重建）。**故「准备重跑」之前先跑一次本脚本。**

三条出路按顺序试：① 改动已在 04 §四 有记录 → 同步回 `corrections/` 台账再重跑；② 未记录 → 先整体归档当前交付件，补 04 §四，再重跑；③ 只补一两个错字 → 走**修订路径**（§0），不重跑。

**未定稿时重跑是安全的**（无指纹即无历史可丢）；`work/00_after.md` 存在的书，00 的成书过程由后置钩子并入，重跑不丢。

---

## 3 主流程（PDF 路径为详写主体）

### Stage 0 任务受理（开工前必做，不可在流程中中断）

**第一步不是流程，而是先确定"书类型"**——它决定分章 Agent 的输出结构，必须在派工前锁定：
- 用户已声明类型/领域（"这本是军事思想书""梳理这本军事地理"）→ 直接采用，不追问。
- 用户未声明 → **AI 必须先问一句"这本书属于什么类型（可参照 §4 类型库的 11 类推荐）"**，用户回答后才开工。未问清不开始、不猜测。
- 类型判定前置到此环节，分章 Agent 不判断类型、不自行增减字段。

**输入前提（本技能接三类输入）**：
- **OCR-PDF（文字层可用）**：用户已自行 OCR、PDF 含文字层且质量可接受。走 `01a_raw.py` 常规路径；先 `00_probe.py` 探文字层占比（只判有无/占比，不评估 OCR 质量；占比低即纯扫描件，转 `01a_ocr.py`）。
- **EPUB**：无印页，用「阅读序章节号 SEC」作锚。
- PaddleOCR 三件套接入，跳过 Stage 1+2

### Stage 1 · 原样 fulltext（法医底本）
跑 `scripts/01a_raw.py <book.pdf> <work>`：逐页 `get_text()`，每页正文前置 `<<<PAGE phys=N>>>` 标记。**不剥书眉、不改变任何字符。**
- 这是整条流水线的"法医底本"——所有纠错的对照源，必须原样可还原。
- 同时落 `page_index.json` 占位（仅 phys 计数）。

### Stage 1 · 重 OCR 后端选择（2026-10-25 新增，v2.3.2）

文字层缺失/劣化走 `01a_ocr.py`，其 `--backend` 三选一，**产出门径与旧版完全一致**（`fulltext_raw.txt` / `page_index.json`），下游无需改动：

- **`paddle`**：PP-OCRv5 server det + PP-OCRv6 medium rec，GPU 推理。det 取 server 保检测质量、rec 取 v6-medium 求效率（跨族实测可混用，2026-10-25 经老陈裁定为效率/质量最优解，原为 v5 server det + v5 server rec）；速度最快（实测 3 页 17s vs rapidocr 72s，约 4×）。权重落地 `D:\Tools\models\paddlex\official_models`（server det 曾缺失，2026-10-25 补下；v6-medium-rec 已在缓存）。**限制**：paddle 3.x + oneDNN 在 CPU 上有 PIR 属性转换 bug 会崩，`auto` 仅在 CUDA 可用时选它。
- **`rapidocr`**：ONNX 引擎（rapidocr-onnxruntime，CPU/GPU 皆可），无 GPU 机型的兜底；首次运行从 ModelScope 下载 ONNX 权重。
- **`auto`（默认）**：检测到 `paddleocr` 可用**且** CUDA 可用 → paddle，否则 rapidocr。

> 选用 `--backend paddle` 前，确认 `PADDLE_PDX_CACHE_HOME` 指向已落地权重的目录（`D:\Tools\env.bat` 已设，各机一致），否则会重新下载或报缺权重。

### Stage 2 · 结构清洗（程序确定性）
跑 `scripts/01b_struct.py <book.pdf> <work> [--offset N] [--pagemap '{...}'] [--head-frags ...] [--footer-frags ...] [--ratio 0.5] [--no-freq] [--comment-markers "○"]`：
- **去运行书眉 / 页脚**（逐行记 `header_strip_log.md` / `footer_strip_log.md`，可溯源可恢复）。
- 加 `<<<PAGE phys=N book=M>>>` 锚（按 OFFSET / 分段 pagemap 算 `book=M`）。
- **仍保留原 OCR 字节，不做语义纠错。**
- 输出 `fulltext_struct.txt`。

> **EPUB 分支**：结构清洗已由 `01b_extract_epub.py`（Stage 1）一并完成，**无需再跑本步**。

### Stage 3 · 语义清洗与分章精读（CORE · 合并同步 ★本技能真正的核心）
> **核心机制**：逐字阅读与纠错**同步进行**——分章 Agent 读 struct 章节时，同时产出 `corrections/NN_corrections.json`（纠错补丁）与 `notes/NN.md`（分析笔记），**不得先纠错后补笔记、不得跳过阅读**。阅读进度记 `reading_progress.md`（行范围 + 发现错误数），覆盖率须 100%。
从 `fulltext_struct.txt` 出发，做**噪音清理 + OCR 纠错（上下文逻辑判断，LLM）**，结合语义与理解。每处非平凡纠错**记 `corrections/*.json` 台账**（含 `old/new/reason/type/source`），且**先按下方「纠错判层与留痕落点」判层**——判层决定台账里怎么写（转录层 vs 底本层）：
- **低频、易歧义**：先在 `reason` 写明判据与原文原形（如「原书作『篮子曰』，据义应为『管子曰』」）；**修正照常施加进 03，正文不留记号**。但先确认这不是我方 OCR 的误读（「纠错判层与留痕落点」判据 1–5）——是则**判为转录层**，条目加 `"ocr": true`，台账即 `corrections/` 条目本身（防把 OCR 误读记成原书之误）。
- **高频系统噪声**（如 `属千→属于`、`儿何→几何`、`力址→力量`）：由 systematic 补丁全局替换，正文直接写修正后文字；**通改清单统一移出进 `04_改错留痕.md`（§6.3），03 头部不再写通改清单**。
- **OCR 衍字删除**：原书 OCR 多出、本不应有的字，用删除型补丁 `{"phys":N,"old":"X","new":"","reason":"原书OCR衍X，删"}`（`new` 为空即删除）；**03 正文不留记号**，删除记录归入 `04_改错留痕.md`「删除型」类，可逆。

**纠错依据三级（先分级再改；版本学可证必须反查，不得臆改）**：
- **形近可证**：字形相近造成的 OCR 误读。判据是**本处读不读得通**，不是字形像不像——该字在原位若本身就成词成义（「士兵」「士人」的「士」是正字），即判为本字，不得改；只有原位读不通、而形近的那一字恰好读通时，才判为误读。形近字对的两侧常都是合法字（士/土、己/已、刺/剌），故**落补丁必须带上下文或词边界，禁止把单字做全书替换**（与纪律五「纠错不造错」同源）。例：`力址`→`力量`、`游介石`→`蒋介石`（错形本身不成词，方向唯一）。
- **语境可证**：结合上下文语义可确定（跨页断词、明显语义不通），可直接改。
- **版本学可证**：注家名归属、引文出处、专名、书名等，**必须联网检索或查权威原典反查**。**古籍引文反查法**：拿不准说话人/出处时，用「引文内容」反查（联网/训练知识）——如「计先定于内，而后兵出境」查证为《管子·七法》，故「篮子曰」当为「管子曰」，而非「孙子曰」。拿不准的一律标 `〔存疑〕`，不臆改。

**标点普查（易漏的系统噪声）**：OCR 常把标点识别错（「曰；」应为「曰：」、全角/半角句号混用、引号误作分号）。纠错时**统计高频标点串**（`曰；`、`。；` 等），高频者列入**通改清单**统一处理，勿当零散错字逐处建补丁。

**正则型 systematic 通改**：字面型 `old` 会被 `compile_linebreak` **逐字 `re.escape`**
（字间插 `[\n\r]*` 容忍硬换行），因此表达不了"一类形态"——只能枚举。遇到"同一错字出现在多种上下文"
（典型：年份/编号里的零有 `○`U+25CB 与 `〇`U+3007 两形，且**零可能在末位、居中、后接括号**），
枚举会漏且笨：第18册用 7 条 `二○/四○/…/九○` 才覆盖 55 处，换个数字组合就失效。

此时给补丁条目加 **`"regex": true`**，`old` 即按正则原文编译：

```json
{"phys":"ALL","old":"[○〇](?=年)","new":"〇","systematic":true,"regex":true,"reason":"年份末位的零形 ○/〇 不统一"}
```

非法正则在加载期即被丢弃并进 `miss`（不会拖到逐页扫描才崩）；正则型条目在 `04_改错留痕.md §一 通改总清单` 中标 `〔正则型〕`。

**补丁随时校验（§6.1.3）**：每写一条补丁即跑 `check_ledger.py --one` 核三件事——`old` 在声明页块是否真的存在（0 命中＝`old` 写错或 phys 偏页，当场改）、是否多命中（>1 处即 `old` 太短，带 ≥6 字上下文使全书唯一命中）、是否与已有补丁冲突。**跨页断裂当场提示**：`old` 含换行或跨页时，建议缩短为单页内的子串并按实际页归位 phys。批量体检跑 `check_ledger.py <work>`（不带 `--one`），输出报告不阻断。

Stage 3 的落盘产物是 `corrections/*.json` 与 `notes/`；`fulltext_clean.txt` 由 Stage 4 施加补丁时产出（留痕在落盘前已剥除，§3.4）。

> **EPUB 分支（补丁格式完全一致）**：纠错补丁 `corrections/NN_corrections.json` 与 PDF 同构，仅 `phys` 填 SEC idx。施加与组装由 §3E 的 `assemble_epub.py` 完成（它直接读 `fulltext_struct.txt` 的 PAGE 锚，施补丁 → 03 + 04_改错留痕.md，并顺带生成 00/01/02），**不要**把 PDF 耦合的 `pipeline_assemble.py` 用到 EPUB 上。

#### 3.1 纠错判层与留痕落点

> 03 正文**不留任何记号**（〔〕类留痕一律不写入 03），生成路径下改错全程以 `corrections/*.json` 台账为唯一真相源（已交付且人已校对的书走修订路径、以书为准，§0），并由 `gen_correction_ledger.py` 生成 `04_改错留痕.md`。03 保持干净、可检索、可引用；`04_改错留痕.md` 承载全部改错记录（全部 active 补丁按类型入册，含转录层「ocr转录层纠错」类）。

纠错要区分「原书（排印）」与「OCR（我方转录）」两个层——台账的 `reason` 与类型须能反映是哪一层错了。给纠错定层的判据，按可信度排：

1. **台账自证**——`corrections/*.json` 的 `reason` 字段是建账时写的原始判词。

2. **同书反证**——若 `X` 在该书 OCR 原始层出现 N 次（N≥3）、而正确形 `Y` 出现 M≫N 次，`X` 是 OCR 专有误形。

3. **跨书复现**——同一对 `X→Y` 出现在 ≥2 本书。原书的错字不会跨书复现，字形混淆会。

4. **密度反证**——OCR 误形密度若达 N 条/万字，原书错字率即 N‰，现代出版物不可能。

5. **空壳自曝**——`X == Y` 的空替换条目（脚本批量自造时曾一次产生上千条），无需判层即知无信息量。

**三层与台账写法**：

| 层 | 判据 | 台账记法 |
|---|---|---|
| L0 转录层 | 上述 1–5 任一条成立（错在我方 OCR） | 条目加 `"ocr": true`，记 OCR 误读/衍字（**不写「原书作」**） |
| L1 底本层 | 1–5 全不成立，改字有据（原书排印之误） | 条目在 `reason` 记原书原形 + 判据；04 按类型归入 |
| L2 存疑层 | 拿不准 | 条目标存疑，交 `pending` 与 `04_改错留痕.md` 供人工核实 |

**三层共同点：03 正文一律不留记号。注意**：L0 一旦成立就不能在台账里写成「原书作」——那等于把已判定的 OCR 误读重新赖给原书。

#### 3.2 页内软换行 / 专名 OCR 拆字

跨页残句合并只管「页间」断裂，管不到「页内」软换行：PDF 排版换行会把一个词切成两行，OCR 还可能把专名拆错。对策分两层：

- **换行切断**：用 `resources/term_dict.json` 里的「标准专名清单」做**匹配源**（确定性），修复页内软换行切断——仅辅助合并/专名还原，**不自动改写正文**；真正改字须走 corrections 台账（零静默改动）。

- **OCR 拆字**：不靠字形，靠「注家名单 + 引文反查」；拿不准标 `〔存疑〕`。

- 通用软换行合并（行末无句读就并）**不做自动**——古文句读稀少，易误并，只标记给人工复核。

#### 3.3 术语字典

`resources/term_dict.json` 是**可配置资源**（按书换表，不写死进脚本），含两类：

- ①「标准专名清单」（注家名/书名/军事术语）——供页内软换行合并/专名修复做匹配源（确定性）。

- ②「OCR 错形对照」——供纠错**反查**（仅提示、不自动替换：错形可能有歧义，必须语境/引文反查判断）。

改字典即改匹配源；新书可换表或增补。

#### 3.4 逐页补丁的 `old` 必须写「body0 形态」

**body0** = 本页原始 body，**只经过 systematic 全局通改**，不含本页其他补丁的改动、也不含任何留痕。`apply_corrections` 的施加顺序是 **systematic 通改 → 同页 per-phys 全部基于 body0 定位 span → 重叠消解后整体写回并加留痕**。

施加器同时兼容一种存量形态：`old` 按通改前原文写、且锚被通改吃掉时会走进让位——通改对逐页补丁的声明区间让位，该锚原样留存后仍能命中。故校验工具的定位基准统一为 **body0 优先、raw 兜底**（`_common.find_span_dual`，三处校验共用）；两种基准都找不到才算真「账/底本不一致」。只认其中一种会各漏一半：按 body0 写的 old 被判「全书 0 命中」，或按原文写的长锚被漏掉。

**留痕记号仅在施加期内部存在，落盘 03 前由 `strip_correction_traces` 统一剥除——03 正文不留记号（§3.1）。** 其间留痕引述文本里的 `〔`/`〕` 由施加器转写为 `⟦`/`⟧`（已自动生效），使留痕定界唯一、下游剥得干净；配套自检 `_common.trace_balance` 已接入两条路径，为**软告警、不阻断**。

**新增 systematic 通改后必跑 `check_ledger.py <work>` 全量体检**：systematic 先于逐页补丁施加，会改写 body0，此前按旧 body0 写下的逐页 `old` 会整批失配而静默不生效。全量体检先施加全部 active systematic 再逐条核命中，失配项给处置建议；据原文核实后改台账，再跑 assemble。失配 `old` 不自动迁移——补丁创建前必须核实原文。

#### 3.5 换底本 / 重 OCR 后旧 systematic 通改清单必须整份作废重判

**换底本等于换语言。** 旧底本上定下的通改清单，在新底本上**不是"存活率打折可用"，而是整份作废后按实况重判**。

**正解三步**：① 整份作废；② 在新底本上重扫候选，只保留**上下文可证**的进 systematic；③ 逐字级候选一律不用。

**通改按词形级重构**，整句形态留给逐页补丁。自动从整句提词形时**必须人工过一遍**：difflib 求出的差异片段会把正确常用字的双向形近当成通改，直接放行即静默损坏全书。

#### 3.6 脚注号吞入（古籍类专病）

OCR 会把 `〔一四〕` 的**括号与序号一起读进正文**，只留下中间的汉字。

**处理原则**：脚注号承担的只是「参见哪个注」，**不承担文义**。所以吞进正文留下的孤立数字，**删掉即通顺，不需要猜序号**。

**两条硬约束**：① 序号不可回填（除非另有外部真字可依，否则只能删、不能补）；② 必须先排除校勘记区（校勘记里的数字是真实页码，按脚注号判据会成片误命中）。

**附·脚注号形态归一（与上文「吞入」是两件事）**：OCR 会把脚注号的括号打成半角或混用（`[12〕`/`〔12]`/`[3}`），03 里应与全书统一为全角 `〔12〕`。这件事**由 `corrections/00z_footnote_form.json` 一条 `regex:true` + `systematic:true` + `phys:"ALL"` 的种子条目完成**，施加器内不做任何形态改写——写在施加器里就是账外改动：04 查不到、闸B 反向报假「未登记」、闸B 正向也无从验残留。三条判据：① 只匹配非标准形态，`〔N〕` 本身不匹配（否则全书每条脚注都算一次空转命中）；② 位数限 1–3，4 位以上按年份/书目对待不归一（西文书目 `[1795]` 归一是改写语义）；③ 西文书（CJK 占比 < 10%）整本不生成种子——`[N]` 本就是西文脚注的正规形态。要停用就把该条 `status` 改为 `deleted`，不要删文件（删了下次生成会重建）。重跑旧书前先跑一次本脚本，否则归一生效情况与历史交付件不一致。

**补丁里写脚注号，须与种子同形（对生成了种子的书）**：种子属 systematic 通改、先于逐页补丁施加（§3.4 body0），故 `old` 涉及脚注号时必须写种子施加后的 `〔N〕` 形态才可能按页命中；`new` 也须写 `〔N〕`——写成半角 `[N]` 会让施加后的正文与台账登记的形态对不上，old 留在 03 构成**闸B 正向残留（真阻断）**（实测《革命3》phys 381 一条 `new` 误写 `[2]`，终检报未登记差异）。03 里残留的非标准脚注号另由 §6.1「脚注号形态」报告项提示，**那一项不阻断**，别与前者混。西文书不生成种子，`[N]` 本就是其正规形态，不受此限；写这类补丁前先看 `corrections/00z_footnote_form.json` 是否已生成、归一用哪款形态。

**本节的「脚注号」与 §3.11 的「脚注本体」是两件事**：本节管脚注编号的括号形态与吞入正文的孤立序号；§3.11 管被剥离的脚注正文是否回到 03。前者靠 00z 种子，后者靠 `gen_footnote_restore.py`，互不替代。

#### 3.7 表格处置决策树

OCR 把源书表格转成 HTML `<table>`，但质量参差。**不要默认保留HTML**，按以下决策树逐表处置（基线为 `00b_audit_tables.py` 输出的 `table_audit.md`）：

1. **单元格主要是图形**（img格占比>50% 或空td>50%）→ **整表图片嵌入**。

2. **置信度低/空td>30%/复杂表头失败** → 原图清晰则 **LLM 对照原图重建HTML表格**；原图不清则整图嵌入 + `〔存疑〕`。

3. **简单数据表**（空td≤30%）→ **保留HTML，抽检关键数字格**。

4. **跨页表** → **合并为连续表**，去跨页残行。**⚠️ 合并后必须回补被吞掉的页锚**（v2.6.0）：跨页表的第二页，页首往往就是 `<<<PAGE phys=N book=M>>>`，整块合并重排时极易把它一并吃掉。症状是**页锚总数 < `total_phys`**、该页在 03 里无法按页直达。这种缺页在 assemble 时会被硬拦（R4 第四条断言拿 `book_meta.total_phys` 对账，§6.1），但那是 Stage 4 才拦——发现越晚返工面越大。故合并当场就核：**在合并表前补回页锚** `<<<PAGE phys=N book=M>>>`（前后各留一空行），再核：`grep -c '^<<<PAGE' fulltext_struct.txt` **必须等于** `book_meta.total_phys`。实测《唐代马政》179 页，因 phys 31+32、68+69 两次合并掉到 177，补回才复原。

5. **粘连格** → 按原图拆分为多列或多行。

6. **行结构塌陷 / 单元格爆量**（`00b` 两条提示级判据：整表塌成单个 `<tr>` 且格均字量 ≥50，或最大格 ≥500 字）→ **先查格内连续重复片段**（「杭州、杭州、…」式 OCR 机械重复），**勿直接重建 HTML**：无原图、无原 PDF 时结构还原即臆造。按扫描顺序保留全部唯一文本、把重复爆量截为 `〔…OCR 重複損壞〕`、整表转「残文块」并加 `〔原書…OCR 表格結構損壞〕` 标记，台账留痕。两条均为提示级，人核后定夺（实测 Moon 第09册 phys 271–277；合法短格单行表如目录横排不在此列，判据已带字量下界）。

#### 3.8 简繁码位抖动

**现象**：OCR 引擎对繁体底本会把部分字**整类**输出成简体码位。反方向的陷阱同样致命：**大量简体字形在繁体书里是合法的**——按「见简形就改繁形」全局通改会大规模误改。
**工具**：`00e_scan_simplify_leak.py --work <work>`（依赖 opencc，只读不改正文）。按书内简形/繁形比值分三档：通改候选 / 简形独占（疑整类泄漏，人工判）/ 混用占比高（新字形对，保留）。

#### 3.9 占位符安全定字纪律

- **占位符本质**：EPUB 内嵌 `<img>` 转换来的图字 / PDF 扫描图版，文字层提取不到，**不是转录错字**；每个占位符对应原书一个具体位置的缺字。

- **三类与处置**：字符型→「前驱定字模式」或「书中互证」还原；注记型→ 转 `〔注〕`；图版型→ md 内嵌原图。**任何占位符只能从原书图片或权威版本还原，不可按"同一占位=同字"盲替换。**

- **字库无字时的填充规则**：正文填通行可写的正确字，括号内备注图片中的原始字形；唯一权威依据 = 用户核图定字。

#### 3.10 列举序号体系（㈠㈡㈢ 类）整类崩坏

**现象**：中文书的分条列举常用**单字符序号** ㈠㈡㈢……（`U+3220` 起，括号内含中文数字，占一字宽）。OCR 对这类字符极不稳定，常**整类**读坏：`㈠`→`〔`／`〔一`；`㈡`→丢失／`□`；`㈢`→`曰`；`㈣`→`四`；`㈤`→`(五)`；`㈥`→`冂`／`閃`；`㈦`→`出`；`㈧`→`八`。

**为什么不能当普通错字处理**（三条都会致错）：

- **序号与正文首字黏连会造出伪词**：「㈢戴竿」读成「曰戴竿」、「㈥打毬」读成「閃打毬」。若按形近错字把「曰」「閃」删掉，序号永久丢失、语义同时走失——**删错字这个动作本身就是错的**。
- **丢失的那一半不留痕迹**：`㈡` `㈤` `㈦` 整字消失后，正文里凑不出任何检索线索，读者数不出条目总数，闸A/闸B 都查不出来（正文读得通）。
- **会冒充留痕泄漏**：`㈠`→`〔` 造出的孤立方括号会让 `_common.trace_balance` 报「留痕定界」告警（§3.4）。**先排除 OCR 残形，再怀疑留痕泄漏。**

**与 §3.6 方向相反，别混**：脚注号不承担文义，吞进正文的孤立数字**删掉即通顺**；列举序号承担条目计数，**删掉即丢失**，必须逐页还原。见 `〔N〕` 先查 §3.6，见 `㈠㈡㈢` 才走本节。

**预检判据（可机械跑）**：两条硬信号任一命中即须排查——① 全文 `U+3220–U+325F` 计数为 **0**，而书里存在语义明确的分条列举段（并列条目首尾相接、条目之间却没有任何序号）；② 正文夹孤立 `□`（**先排除 §3.9 的图版占位**）或 `〔`/`〕` 计数不配平（**先排除留痕记号**）。体例用分条列举的书，这一区间不该是零。

**处置三条**：

1. **逐页渲染原书，按原列次序逐项核对**序号与条目的对应关系后恢复原形。这是唯一可靠路径。
2. **禁「同残形＝同序号」盲替换**：同一个 `□` 在不同列举里分别是 `㈠`／`㈡`／`㈣`；同一个 `〔` 在不同页分别是 `㈠` 与「西㈡」。每处都要看原页。
3. **禁全库归一**：同一本书可能两种形态并存（某处作 `㈠㈡`，另处确作全角「（一）」），归一即改动原文版式。按原页逐处保留，并在 00 成书过程与 04 处置说明里写明本书用的是哪种形态——否则按「（一）」检索只能命中少数条目。

#### 3.11 脚注与正文区分（三路径必做 · 恢复 + 标注）

> **本节的对象**：脚注的**正文**（引文出处、版本校勘、文献信息），不是脚注号形态（§3.6）。脚注缺失、或与正文混在一起分不出，03 就不是可引用的完整权威底本，直接违反 §0「内容正确与语义完整」。这是 Stage 3 精读前的标准工序，**三路径都必做**。
> **操作细节见 `references/footnote-restore.md`**；`〖批〗/〖注〗` 是批注体系（§3F），本节只管 `> 〔注〕`。

**统一输出形态（全书一致，不因来源不同而变）**：一条脚注一行引用块 `> 〔注〕脚注原文`。

- 原文自带序号（`①②③`）原样保留在块内，不重编号、不改文献信息本身；原文含换行时逐行加 `>`，保持引用块连续。
- 来源A 的恢复块落在每页正文末尾、下一个页锚之前，一页多条就多行、彼此相邻；来源B/C 是**原地加前缀、不搬位置**（它们本就混在正文流里，搬动即改书）。
- 引用块进 `fulltext_struct.txt`，经 assemble 原样进 03；闸B 反向零差异（struct 与 03 同在），无需为脚注块另建 04 记录。
- **`>` 只作呈现形态，不作识别判据**：上游 label 与版式都不可靠（正文会被误剥进版式区块，注也可能与正文同字号），「有 `>` 就是脚注」会把误排的正文块一并标成注。识别只走下面的信号，结果一律交人复核。
- **边界**：EPUB 注本／校点本由 `01b_annotated.py` 按 profile 分流为 `〖注〗`，属 §3F 体系，不改成 `> 〔注〕`；本节处理的是页末脚注与独立成行却未带标记的注文。若某书正文确有以 `> ` 排的引文，须人工排除，不得当脚注标。

**三种来源，分别处理（按来源分类，不做全局探测）**：

| 来源 | 判定依据 | 做法 |
|---|---|---|
| **A·被剥离** | 上游把 footnote 剥进 `<名>_版式区块.md`；`00_ingest_bookocr.py` 按 label 拆到 `work/other_strip_log.md` 的 `[footnote]` 块 | 跑 `gen_footnote_restore.py --work <work>` 看 dry-run，确认条数后 `--apply`；按页锚把脚注插回 struct 页末，写 `footnote_restore.json` 台账。默认不写正文。 |
| **B·在正文且已有 `> `** | 上游 md 自带 `> ①…` 引用块，随 `.md` 进 struct | 不跑恢复脚本（跑了也是零改动）。00g 把它当「已标」出 `agree`（信号相符）或 `over`（形态可疑）供核对，不自动改；精读时只做脚注号形态归一（§3.6）与保守校对。 |
| **C·在正文且无标记** | 注文混在正文段落流里，无 `>`、无统一标签：EPUB 的 `<aside>`/`<div class="footnote">` 被压平、PDF 同字号注释本、路径三未被剥离的注 | 跑 `00g_mark_footnotes.py` 出候选 → 人裁 → `--apply` 原地加 `> 〔注〕` 前缀。 |

**00g 的判注信号（按可信度降序，全部只进候选清单）**：

| 信号 | 来源 | 说明 |
|---|---|---|
| `comm`（高） | 上游竖版 OCR 的三家注标志词 | 语义判定，命中即认 |
| `note`（中） | 上游竖版小字层 | 语义是「小字/孤立块」不是「注文」，实测会抓 CIP 版权页与作者署名，须过书名页／版权页／目录形态剔除 |
| `geometry`（中） | 全书正文锚 + 版心四界 | **仅横版**；竖版通栏行占比近 0，几何判据原理性失效，一律跳过 |
| `text`（低） | 圈码／`[n]`／`【注释】`／「注：」开头 | 始终跑，不是「无附档才用」的降级——同字号注释本几何一块都认不出，只能靠注号形态；正文列表也用圈码，故仅作提示 |
| `continuation`（低） | 页首短段 | 疑为上页注文被页锚截断的尾巴；行内带注号的正文段不进 |

方向三态：`miss` 疑似漏标（主体）／`agree` 已标且信号相符／`over` 已标但形态可疑（极短、出版信息、目录行）——最后一向专防「标错比不标更糟」。

**横版／竖版两条线**：`blocks.jsonl` 的竖版块带 `note`/`comm`/`col`，`detect_vertical` 据此判版式（键值为 null 不算）；判为竖版即**不做几何硬算**，改吃上游语义信号 + 文本轨，出候选清单交人复核——宁可零标记，不可假标记。横版无这三字段，走几何 + 文本两轨互补。通栏过滤、锚定聚类、版心四界只此一份，由 `preprocess_nonbody.py` 的 `compute_frame` 与 00g 共用，改一处不许只改一边。

**顺序铁律（先恢复、后标注）**：`gen_footnote_restore.py` 按「页内已有 `> 〔注〕` 块数 ≥ 数据源该页条数」判重。若先跑 00g 把正文注标成 `> 〔注〕`，这些行会被算进「已有块数」，restore 误判该页已恢复、**静默漏掉真正被剥离的脚注**。故必须 ① `gen_footnote_restore.py` → ② `00g_mark_footnotes.py`；回退顺序相反。

**00g 四态**：

```bash
python scripts/00g_mark_footnotes.py --work <work>                 # 出候选 + 报告 + 裁决模板（只读 struct）
python scripts/00g_mark_footnotes.py --work <work> --check          # 校验裁决文件
python scripts/00g_mark_footnotes.py --work <work> --apply          # 按裁决落前缀，写台账
python scripts/00g_mark_footnotes.py --work <work> --apply --strip  # 按台账逐字节回退
```

**完成判据（进入切章/派工前必须全部可见）**：

1. `footnote_candidates.json` 与 `footnote_report.md` 已出（空清单也落盘）；
2. `footnote_decisions.json` 已落文件——**全 `skip` 也要写**，作为「已逐条复核」凭证；
3. `--check` 报出的未定位项已逐条处置；
4. `--apply` 后 `footnote_mark.json` 台账在，03 里 `> 〔注〕` 可见。

**不设闸**：以上四条是流程纪律（与 §0.4 标题规整同一范式），由人核对；脚本不判定对错、不改退出码、不进闸（§6.1 闸表不因此加项）。判注是语义判断，写成自动落盘就是假标记——它以「已识别」姿态进 03，后面无从分辨哪些是机器猜的。

**保守校对纪律（精读阶段人工判断，脚本不做）**：

- 只清明显 OCR 孤立噪声（孤立的 `r.`、`R`、残符号），**不改文献信息本身、不臆改 OCR 串行错乱**（如引注次序颠倒的残行按原貌保留并记存疑）。
- 校改动必须走台账：转录层纠错登记 `corrections/*.json` 并加 `"ocr": true`；不改文献信息、仅作判断说明的写 `work/04_dispositions.md`（并入 04 §4.4）。**03 正文不留校改记号**。
- 脚注块内的旧形（人名、书名）若与正文 systematic 通改同族，**必须把该通改覆盖到脚注**：正文有 per-phys 补丁而脚注漏改会造成闸B 正向残留（真阻断）。判据与处置同 §3.4「新增 systematic 后必跑 check_ledger 全量体检」。

**幂等与回退**：`gen_footnote_restore.py` 按块数判重、00g 按「已带前缀即跳过 + 台账去重」判重，两者都不依赖文本逐字比对；`--strip` 各按自己的台账逐字节回退，非本脚本所加的 `> 〔注〕` 不受影响。两份台账保留到交付完成。

**收尾**：来源A 的恢复会插入新行、改变 struct 行数，须重算 `reading_progress.json/md`（按新行数），保证精读覆盖率仍 100%（纪律三）；00g 只加前缀、行数不变。改完重跑 `pipeline_assemble.py` 与 `check_book.py`。

- **回归**：`scripts/test_footnote_restore.py`（来源A/幂等/回退/来源B/校对容忍/解析）／`scripts/test_00g_mark_footnotes.py`（版式判定、四路信号、映射去重、三态方向、跨页续行、apply 幂等与逐字节回退、裁决校验、空清单落盘）。

### Stage 4 · 生成 03 + 04_改错留痕.md（干净纠错底本 + 改错留痕）
`pipeline_assemble.py` 从 `fulltext_struct.txt` 加载 `corrections/*.json` 施加为 `fulltext_clean.txt`，再套头部说明落成 `<书名>03_带页码全文.md`，并**同时生成** `<书名>04_改错留痕.md`（见 §6.3）。

> **`--out` 只能是交付目录，绝不能填工作目录。** 定稿逻辑会把 `--out` 下已有的旧交付件归档为 `_bak/*.prev.bak`；若误填工作目录，这一步会把工作目录顶层的 `book_meta.json` / `fulltext_struct.txt` / `corrections/` / `notes/` 等**工作文件**一并搬进 `_bak`，命令照报成功、交付件却生成在错误位置。跑之前核一次：`--out` 的值必须是 `$EBOOK_DELIV_ROOT/<书名>`，不是 `--work` 的值。恢复方式：从 `_bak/*.prev.bak` 按原名（去掉后缀）移回即可，归档后缀是唯一救回线索。

- 此时 03 才是**已纠错的权威底本**，兼检索友好（锚可 grep、错字已清零）；**03 正文干净**（不含〔〕留痕与通改清单，§3.1）。
- 头部写明：来源 / 作者 / 出版 / 类型 / 规模 / 页码体系 / OCR·通改规则 / 锚点格式 / 本文件性质（**不含通改清单**）。
- **04_改错留痕.md 由 `gen_correction_ledger.py` 生成，台账为主源**（`patch_manifest` 中 active 逐条取 old/new/类型/依据/来源 → §一/§二），**diff 只作兜底**（提示台账漏记的改处，不靠它定改错）。
- 04 五节：§一 通改总清单 / §二 逐页明细 / §三 一致性自校验 / §四 撤销与人工修订 / §五 交付指纹（§6.3）。

> **EPUB 分支**：`assemble_epub.py` 同权——干净 03 + 04_改错留痕.md，一步带交付目录名前缀生成（见 §3E），五件统一。

**assemble 应用报告规范**（§6.1.3 补丁可落地性；闸B 反向据此核）：

- 遍历 `patch_manifest` 中 `status=active` 的每条补丁，结果分两类：**已应用** 或 **底本 0 命中（报"补丁/底本错位"，禁止静默跳过）**。

- 输出"应用 N / 未命中 M（列明细）"，未命中须人工复核方可继续。

- **形近互换无上下文标注**：形近字互换补丁若未带上下文或词边界，应用报告标注"无上下文形近互换"供人工复核（防纠错造错，纪律五「纠错不造错」）。

### Stage 5 · 收尾核验与交付（先过闸A/闸B，再定稿五件）
1. **回读验证**：按闸A 抽检清单回读 03（每章至少 1 页），逐页核关键纠错点、高频错字、书名号、锚点、笔记引文。
2. **闸B 书账互释**：`python scripts/check_book.py --work <work> --out <out>` 须通过（落地状态见 §6.1）——04 记录的每处改动在 03（剔除〔〕留痕）残留 = 0，03 中每处非原文改动在 04 有登记。不一致时报差异清单交人裁决，**不自动重算**。
3. **补写成书过程**：闸A/闸B 过后，在 00 补写「成书过程」一节（关键判断 / 派工概况 / 收尾结论，§6.2）；该节只引用 `04_改错留痕.md` 摘要，不内嵌改错留痕。

### Stage 6 · 一条生成 00 / 01 / 02
> **与 Stage 4 是同一条 assemble 的产物**（先出 03+04，闸A/闸B 过检后同批落 00/01/02），非独立一次运行。交付包落 `$EBOOK_DELIV_ROOT/<书名>/`，全部来自**最终 03 + notes**：
- `<书名>00_梳理总览与目录对照.md`：元数据、页码映射/换算表、目录骨架 + 页码对照、全书总览表、OCR/通改规则、**成书过程**（§6.2：关键判断 / 派工概况 / 收尾结论）。
- `<书名>01_章节详解.md`：编译 `notes/`，统一 `## N.` 标题，全带原书页码；输出结构按 §4 书类型选定。
- `<书名>02_脉络与速查卡.md`：从 notes 自动抽取要点/概念/原句（按章 + 原书页锚）+ 阅读方法说明；**类型自适应**（叙事型 ①③④⑤⑥⑧⑩⑪ → 「要点+名句」；非叙事型 ②⑦⑨ → 「概念+名句」），详见 §4.1。

---

## 3E EPUB 路径（SEC 锚点体系 · 官方组装）

> **编号说明**：本节是 §3 主流程的 **EPUB 分支**，编号记作 §3E——与 Stage 3 下的 §3.1–§3.10 子节（四级标题）不同编号空间，避免同号误读。全文凡写「§3E」均指本节。

EPUB 没有 PDF 那样的固定印刷页码，但本技能对「可引用、可检索、可回溯原文」的契约不变。办法是把**阅读序章节号（SEC idx）**当作锚——它等价于 PDF 路径的 `phys`/`book`，只是来源是 EPUB 的 spine 阅读序而非印张。

### 锚点体系（全链路统一）
| 文件 | 锚格式 | 说明 |
|---|---|---|
| `fulltext_raw.txt` | `<<<SEC idx=N title=...>>>` | 法医底本，逐字不改 |
| `fulltext_struct.txt` | `<<<PAGE phys=N book=B title=...>>>` | 清洗后；EPUB 无印刷页，**`phys`=SEC idx（N）**；`book` 默认=SEC idx，**探测到真实印刷页码锚时回填 print_page 真值**（见 §3E「EPUB 印刷页码回填」）。组装脚本通用 |
| 笔记引用 | `（SEC idx=N）` | 与所引正文所在文档单元锚一致 |

> 一句话：**EPUB 把「SEC idx」填进 `phys`，`book` 默认=SEC idx**；**探测到真实印刷页码锚时 `book` 回填 print_page 真值**（phys 不变，引用/grep 锚仍是 SEC idx，见 §3E「EPUB 印刷页码回填」）。凡 PDF 路径写 `<<<PAGE phys=N book=M>>>` 的地方，EPUB 即 `<<<PAGE phys=N book=N>>>`（无页锚时）或 `<<<PAGE phys=N book=<印页>...>>>`（有页锚时）。

### 必建 `book_meta.json`（EPUB 专属，供 assemble_epub.py）
PDF 路径靠 `page_index.json` + 印页换算；EPUB 靠这份元数据锁定「篇目 ↔ SEC 区间」与书类型。在派工前/分章后填写：
```json
{
 "book": "书名", "author": "作者/译注", "translator": "译者(可选)",
 "publisher": "出版社(可选)", "year": "出版年(可选)",
 "type": "② 思想/理论型（取自 §4 类型库；决定 02 速查卡形态）",
 "source": "版本/来源说明",
 "pagemap_desc": "锚点体系一句话说明（SEC 如何对应阅读序）；**句末不带句号**（01 头部渲染时自拼「。」，带了就成了「。 。」；PDF 路径同一字段同源，同样适用）",
 "ocr_note": "纠错留痕规则(可选,缺省给默认)",
 "total_phys": <SEC 单元总数>,
 "offset": <印页偏移整数,可选；book = phys − offset，与 01b_struct.py --offset 同源；EPUB 无印页可省>,
 "is_traditional": <true/false,可选；缺省按简体/待确认显示>,
 "overview": "全书总览一段话(可选)",
 "chapters": [ {"no":1,"name":"篇名","phys_start":<SEC idx>}, ... ], // no=全局篇序(1..N)；phys_start=该篇首个 SEC idx；phys_end 可省略（由脚本推导），需要时用 level 字段定标题层级；可选 "type" 覆写该篇类型（见 §4.4）
 "headings": [ {"text":"篇名或小节名","level":3,"phys":<SEC idx>}, ... ], // 可选：01c_add_headings 的标题清单，用于"书名/卷/篇/节"多级层级
 "books": [ {"name":"子书/单元","sec_start":<SEC idx>,"sec_end":<SEC idx>,"chapter_count":<n>}, ... ] // 可选：02 按单元分组；缺省按 chapters[].book 分组或平铺
}
```
- **键集是本 schema 的独家口径**：读方只认上列键，**不得自造键、不得写同义并列键**（`title`/`book_type`/`total_pages` 一律不给面子——读方已只认 `book`/`type`/`total_phys`，写了也不生效，只会误导下一个人）。缺字段请补 schema，不要在代码里 `.get()` 兜底冒充"内容待填"；`_common.check_meta_keys()` 对缺必需键与残留旧键都会打 stderr 告警。
- **`chapters[].type`（可选，章级类型覆写）**：以类号 ①–⑪ 开头，如 `"④ 制度/沿革型"`。填了则该篇的笔记字段与 02 卡片按**该类型**取，其余篇按书级 `type`。写法不合法（无类号）由 `check_meta_keys()` 打告警并按书级处理；与书级同码不同名（`⑤ 军事地理型` vs `⑤ 地理/空间型`）不算覆写。判据与理由见 §4.4。
- `chapters` 的 `phys_start` = 该篇第一个文档单元的 SEC idx；`assemble_epub.py` 用它 + 相邻篇 `phys_start` 算出每篇 SEC 区间，做**章节覆盖率审计**（内置、按权威篇目判定）。`chapters[].phys_start` 必须填该篇首个 SEC idx（见 §3E「EPUB 组装路径踩坑」）。
- **`phys_end` 不用手填**：篇的结束位置＝「下一章 `phys_start` − 1」、末章＝`total_phys`，纯派生值，由 `_common.derive_phys_ends()` 在 `pipeline_split` / `gen_group_plan` / `gen_brief` / `gen_dispatch_brief` 入口统一补。手填有两个坑：锚号一重排（NCX 细化/删空锚）就静默过期；与 `chapters/_chapters.json` 的同名字段必然双份不同步。填了但与推导值不符时脚本保留填写值并在 stderr 告警（人工修正过的以填写值为准）。
- `books` 用于 02 速查卡「按单元分组」；无子书结构的书可省略（自动平铺）。
- `headings` 只给 `01c_add_headings.py` 用（把标题落进 `fulltext_struct.txt`，完整工序见 §0.4）；篇级标题可不写本字段，脚本会退回用 `chapters[].name`。

### Stage 1.5 · NCX 节锚细化（源头级，必跑于 EPUB）

**为什么需要**：`01b_extract_epub.py` 按 spine 文档抽取，**一个 HTML 文档 = 一个 SEC 单元**——而很多 EPUB 把整章打包进一个文档、文档内无 intra-anchor，于是抽取粒度 = 章级（实测 100–270 行/锚），失去「可回溯原文」精度。故 NCX 节锚**只在前头做**：在 `fulltext_struct.txt`（纠错前）就按 NCX 把 SEC 细化到节级，并**连续重排 SEC idx（1..N）**同步重建 `page_index.json` / `toc_tree.json` / `book_meta.json`，使后续纠错补丁、覆盖率审计、00/01/02 标签全部基于细粒度锚。补在 03 上的节锚只惠及检索、惠不及 struct 与纠错粒度，故不作为落点。

**安全约束（来自 `assemble_epub.apply_corrections_core` 用 by_phys 字典、phys 为唯一键）**：插入的节锚**不复用父章 phys**——否则同一 phys 多块触发字典覆盖、纠错错配。本步对全锚（原章锚 + 新节锚）按阅读序重赋 1..N 连续 SEC idx，天然无碰撞；并同步更新 `book_meta.chapters[].phys_start` / `total_phys`，使覆盖率审计与 02 标签对齐。

**用法**（抽取后、Stage 3 纠错前；先 dry-run 看匹配率/密度，再加 `--apply`）：
```bash
# 解释器守卫（_interp_guard）会自动把脚本切到 EBOOK_PY 指定的 venv 重跑；下方直接用 python 即可（Windows PowerShell / macOS / Linux 通用）
python scripts/02_ncx_split_epub.py \
 "<原书>.epub" "$EBOOK_WORK_ROOT/books/<书名>" # 默认 dry-run
python scripts/02_ncx_split_epub.py \
 "<原书>.epub" "$EBOOK_WORK_ROOT/books/<书名>" --apply
```

### Stage 1.6 · 标题层级落到 struct（`01c_add_headings.py`）

> **本步是「标题规整」两道工序中的第 ① 道（落标题）**；第 ② 道（00f 定级）与两路径差异、完成判据统一见 **§0.4**。本节只列 EPUB 专属要点。

**为什么必须落 struct**：03 的渲染式是 `03 = fulltext_struct + corrections 台账`。标题若只加在 03 上（手改 / 外部平台改），① 重跑 assemble 即全丢；② 闸B 会把它逐条报成「③ 真未登记」。落 struct 后两侧同在，闸B 天然零差异，且重跑不丢。

**EPUB 专属顺序**：`01b_extract_epub` → `02_ncx_split_epub`（节锚细化）→ **本步** → 00f 定级 → `pipeline_split` 切章 → 派工。**必须排在 NCX 细化之后**：细化会重排 SEC idx，先加标题再重编号会让「标题所在块」与 meta 对不上。

```bash
python scripts/01c_add_headings.py --work "$EBOOK_WORK_ROOT/books/<书名>" --dry-run
python scripts/01c_add_headings.py --work "$EBOOK_WORK_ROOT/books/<书名>" [--level 2]
```

- **标题来自哪**：① `book_meta.headings`（显式清单，可表达"前言/卷 → `##`、篇名 → `###`、篇内小节 → `####`"这种多级曲线）；② 没有 `headings` 时退回 `chapters[].name`（`level` 字段可覆盖默认层级）。两条可并存：`headings` 已覆盖的篇名，`chapters` 不再重复认领。
- **判据宁少不多**：只给「归一后等值」的行加前缀，且每个锚块最多产出一处标题（实测「前　言」「原　序」在正文里还会作为小标出现，模糊匹配必误标）。未命中项落 `work/headings_missed.json`，逐条处置后再进入定级。
- **幂等与回退**：已带 `#` 的行跳过；`--strip` 可整体回退（往返实测逐字节一致）。
- **提醒**：加完标题重跑 assemble 后交付指纹会变（03/00 内容变了），属正常；`check_book` 比对的是本轮 assemble 记下的指纹。

### 组装（一条命令出 00/01/02/03/04）
闸体系（权威定义见 §6.1）、交付命名规范与 PDF 路径完全一致（§3 Stage 4/6），本路径只列命令与 EPUB 专属差异：EPUB 由 `assemble_epub.py` 一步带交付目录名前缀生成 00/01/02/03/04 五件（`04_改错留痕.md`，与 PDF 的 Stage 4 同出），五件统一前缀（见 §3 Stage 4 EPUB 分支）。

**`work/00_after.md` 后置钩子**：00 每轮整篇重写，人写的「成书过程」等段若靠事后手改，会撞两件事——① 下一轮 assemble 被抹；② 指纹先算、后改 00，`check_book` 必报指纹不符。故装配期约定：`work/00_after.md` 存在即追加到 00 末尾，**追加在指纹计算之前**（两路径同口径）。要写这一节，写 `00_after.md`，不要手改 00。

```bash
python scripts/assemble_epub.py \
 --work "$EBOOK_WORK_ROOT/books/<书名>" \
 --out "$EBOOK_DELIV_ROOT/<书名>" \
 --meta "$EBOOK_WORK_ROOT/books/<书名>/book_meta.json" \
 --retrieval "$EBOOK_WORK_ROOT/books/<书名>/retrieval_list.txt" # 可选：检索可达性报告清单
  ```
---

### EPUB 组装踩坑与印页回填

> **全文见 `references/epub-path.md`**：book_meta 换算表填法 / 笔记 `## N.` 全局篇序 / 卡片小节标题形态 / 印刷页码回填三条护栏。

- `book_meta.json` 的 `chapters[].phys_start` 必须填该篇**首个 SEC idx**，漏填/错填会让该篇被判「未覆盖」。
- 笔记 `## N.` 的 N 必须是**全局篇序**；写成单元内局部编号 → 该篇整篇被跳过，02 概念/名句**静默全空**。
- 卡片小节标题必须是**独立粗体行**、内容另起行（`SUBSEC_RE` 只认行尾即结束的粗体行），写成 `- **X**：` 一律漏抽。
- 印刷页码回填只在**真实探到 print_page（正 int>0）**时启用，`phys` 恒=SEC idx 不变，印页由 03 锚的 `book` 字段承载。

## 3F 非正文内容识别与标记（批注 / 注释）

> **触发条件**：古籍汇校、脂评本、带批注的电子书——批注（夹批/侧批/眉批）行内插入正文，影响阅读与引用准确性。
> **全文见 `references/nonbody-recognition.md`**：筛选原则 / `〖批〗`·`〖注〗` 标记体系 / EPUB 三层识别 / PDF 全书正文锚定与版心四界 / 六书实测形态光谱 / 三条物理边界 / 竖版分流 / 脚本入口 / 验证清单。脚注区分的归口见 §3.11 与 `references/footnote-restore.md`。

**要点**：

- 只标**行内批注**（`〖批〗`）与**版心内通栏小字**（`〖注〗`）；回前批、引用、题诗、凡例、图注一律不标。**脚注也不进本标记体系**——它用 `> 〔注〕` 引用块，按 §3.11 恢复与标注（三路径必做），两者不是一回事。
- 格式信息必须在**文本产出端**保留：路径一用 `01a_raw.py --with-format`；路径三由 `book_ocr.py` / `vbook_ocr.py` **默认产出** `<名>_blocks.jsonl`（行级；竖版另有 `note`/`comm`/`col`），`00_ingest_bookocr.py` **默认消费**成 `fulltext_raw.jsonl`（`--no-format-jsonl` 关闭）。
- 三条物理边界不自动识别：① OCR 把夹批小字并进正文检测行（金圣叹本）；② 整理本批注与正文同字号（脂校本）——两者交 Stage 3 精读按文本特征处理；③ **竖版排版**——横版通栏/字号锚定判据在竖版原理性失效，脚本显式判出后按原文输出、不加标记，改由 00g 出候选清单人工复核（§3.11）。
- 全书正文锚与版心四界由 `compute_frame` 一处计算，`preprocess_nonbody.py` 与 `00g_mark_footnotes.py` 共用；改判据须两边同改，不许只改一边。

---

## 4 书类型 → 输出结构库（11 类 + 兜底）

> 按"知识结构"分类型，不按学科标签。主控方在受理环节选定主类型；交叉书用"主类型 + 辅类型补字段"；兜底自定义。

**类型索引**（选定主类型后，按类号到 `references/book-type-output-templates.md` 取对应模板）：

| 类号 | 类型 | 适用 |
|---|---|---|
| ① | 事件 / 战役型 | 军事史料、战史 |
| ② | 思想 / 理论型 | 军事思想、政治哲学原典 |
| ③ | 人物 / 生平型 | 传记、人物研究 |
| ④ | 制度 / 沿革型 | 制度、职官、军事体制演变 |
| ⑤ | 地理 / 空间型 | 区域、地形、军事地理 |
| ⑥ | 通史 / 断代型 | 通史、断代史 |
| ⑦ | 方法论 / 史学型 | 方法、理论、史学著作 |
| ⑧ | 编年 / 纪事型 | 编年史、纪事本末 |
| ⑨ | 带注古籍型 | 经注交嵌・集注本 |
| ⑩ | 文献选编 / 文集型 | 文件选编、资料汇编、论文集 |
| ⑪ | 大事记 / 编年史型 | 按年/月/日编排的大事记、年表、编年史（章=年份或时段，如1920年/1921年）；与⑧编年/纪事型的区别：⑧有叙事主线和章节标题，⑪是纯条目式编年、章名即年份 |

> **生成 `01_章节详解.md` 前必读 `references/book-type-output-templates.md`**——各类型模板与**两铁律 + 两条补充的全文只在该文件**（本处只留指针，不重复规则原文）。不守会造成**静默缺陷（不报错）**，务必先读该文件开头：
> ① **正文叙述段铁律**（转述不搬运 / 金句限量 / 锚点全角 / 叙述段 ≤40% 等）；
> ② **笔记写法两铁律**（`## N.` 的 N 用全局篇序；卡片字段须独立粗体行等）。
> ③ **笔记写法补充两条**（v2.6.0；锚点条 v2.6.1 修订）：卷首笔记标题**不可用 `#`**（`clean_note` 遇首行 `^#\s` 整行丢弃 → 01 里卷首丢上级标题、`####` 子节悬空），须写 `### 卷首（…）`；正文印页锚点**写法唯一**为 `（原书页码 M）`、**行尾·单值·全角**（`>` 引用行同此规则）：多值 `（原书页码 24、26）` 只取首值、丢掉跨页信息，纯数字 `（328）` 与 `p.328`／`第328页` 一律禁；**前辅文无印页的法定写法是 `（phys N）`**（不折算印页，折算即造假）。解析器对「多值／纯数字」两档有容错，定位列不再空白，但**这两类按类计数进 00 审计报告**——容错只为保住可查性；`（phys N）` 不是容错、不计入「非规范」，审计报告单列为合法形态。**跨章引用须在锚点后 40 字内写「属第N章」**，否则 01 头部报该章锚点越界。
> 细则（含 ⑧/⑩ 分界、⑩ 的 02 专属形态、兜底自定义结构）均在该文件。

### 4.1 02 速查卡类型自适应（两条路径对齐）

> **为什么必须做类型自适应**：02 的读法建议若写死军事用语（"关键战争/技术变革""关键事件 / 战争 / 变革速查""军事技术·体制·战术变革"）、且不读 `book_meta.json` 的 `type` 字段，制度史、思想史等非军事书籍的 02 就会通篇出现与本书无关的读法提示。故两条路径共用同一套类型判据，判据即 `type` 字段。

**类型判据**（`NARRATIVE_TYPE_PREFIX = ["①", "③", "④", "⑤", "⑥", "⑧", "⑩", "⑪"]`）：

| 类型分组 | 包含类型 | 02 形态 | 第三节标题 | 读法建议 |
|----------|----------|---------|-----------|----------|
| **叙事型** | ①事件/战役、③人物/生平、④制度/沿革、⑤地理/空间、⑥通史/断代、⑧编年/纪事、⑩文献选编、⑪大事记/编年史 | 要点+名句 | 关键要点速查 | 通用「先抓每章主线与核心概念 / 论证要点」；**④ 制度/沿革型另给制度史专属读法**（先抓每章制度源流与职官设置主线）；**⑪ 大事记型走「大事年表+关键人物+关键文献」三轨**（02专属形态，见references/book-type-output-templates.md） |
| **非叙事型** | ②思想/理论、⑦方法论/史学、⑨带注古籍 | 概念+名句 | 核心概念与原句速查 | 通用「先抓每章主线与核心概念 / 论证要点」 |

**实现细节**：
- `is_narrative(btype)` 函数判断 `book_meta.json` 的 `type` 字段是否以叙事型前缀开头；缺省按叙事型处理（兼容旧 book_meta）。
- **读法建议按 `type` 三分支（两条路径同口径）**：④ 制度/沿革型（`"制度" in 类型名 or "沿革" in 类型名 or "④" in btype`）→ 制度史专属读法「先抓每章制度源流与职官设置主线（沿革脉络 / 机构职官 / 核心概念）」；其余类型 → 通用读法「先抓每章主线与核心概念 / 论证要点」。EPUB 侧与 PDF 走同一分支（两路径对齐）。
- 02 文件头标注类型标签和速查卡形态（如"（④ 制度/沿革型）""速查卡形态（类型自适应）：要点+名句"）。
- 第一节标题统一为"全书章节一览"（通用表述；不用"全书分期一览"这类军事/历史模板用语）。
- 说明文字统一为"取自各章笔记各小节条目（制度概说/沿革脉络/机构职官/论证要点/关键原句摘录等）"这类通用小节名，不列举军事专属小节名。
- `extract_events` 的 CAPTURE 列表保持通用（含"概念""要点""论题""摘录""逻辑"等），不局限于军事词汇。

**执行者纪律**：书类型判断必须在 Stage 0 锁定并向用户汇报；`book_meta.json` 的 `type` 字段必须填写完整（含圈号+类型名+括号说明），否则 02 类型标签显示"未标注"。

### 4.2 笔记锚点写法（EPUB）

全角数字（`（SEC idx=１）`）或裸编号（`（14）`）会让闸A / 闸B 与引文回查「静默漏统计」——assemble 的正则一律是 `（SEC idx=(\d+)）`（半角数字）。后果不是报错，而是**静默少算**：锚点有效性漏统计、引文逐字率虚高。

看到全角数字或裸数字即需规整。**注意避让**：年份 `（1011）`、文件名编号 `（04）`、正文序号 `（1）` 不是锚，别误改。

### 4.3 批判层字段（②⑦ 必备）

**问题**：②思想型与⑦方法论/史学型的 01，通篇是「作者说了什么」——论题、核心概念、论证要点、关键原句，**没有一个字段记「这话站不站得住」**。读者能复述作者，不能判断作者。⑦ 原有「适用范围与局限」，但规格是「复述作者自述的边界」，仍是作者视角。

**做法**：②⑦ 各加两个卡片字段（写法见 `references/book-type-output-templates.md`）——

| 字段 | 记什么 | 视角 |
|---|---|---|
| `**作者与史料**` | 材料来源与性质（原典自述 / 后世注疏 / 二手研究 / 考古实物各占几分）、作者的立场与时代烙印、所依底本的可信度与盲区 | 来源与立场 |
| `**可商之处**` | 论证哪一步没证、哪处推论跳步、与谁分歧（谁持异议、理由）、作者自己承认未解决的问题 | **我们的判断** |

**两条纪律**：
- 确无薄弱环写「未见明显薄弱环」，**不得只写「具有重要意义」「客观公允」「填补空白」这类无锚点评价句**——`scan_source_tags.py` 会把「含套话词 + 无页锚 + 无数字」三条同时成立的行计为**空话**（`HOLLOW_WORDS`），报告单列一节。带锚点或带数据的评价是有据判断，不计。
- 其余类型遇「作者评价章」按辅类型补写，不强制每章都填。

**同一脚本另查一类空转：空动词句**（报告第五节）。判据是「空动词 + 抽象宾语」且无数字、无手段标记——`加强了防御`、`提高了战斗力`、`促进了发展`：读者读完仍不知道做了什么。与空话的区别是**空话查「凭什么这么说」，空动词查「到底做了什么」**。三条判据的取舍：

- **页锚不免责**（与空话相反）：01 每条都带（原书页 N），若「有锚即不空」，本项在 01 上等于全部失效。锚只证明有出处，不证明交代了做法。
- **引号内不算**：`「为桓温的崛起创造了条件」` 是原文，不是精读者的空转；判前先剥引号与页锚括注。
- **有手段就不算**：句内出现「增设」「修筑」「通过」「配备」等，说明已经说了怎么做。

**实测基线（三本已交付 01）**：含空动词的位置 40 处，其中接抽象宾语的仅 3 处，扣除带手段的实报 1–2 处。**这不是高频缺陷**——精读笔记的常规写法是「- 增设九边重镇（原书页 45）」这类条目，天生少空转。故本项按**低概率兜底**定位：成本近零（同脚本同报告），有则抓、无则不添噪音，**不作为质量分**。

---

### 4.4 章级类型覆写（`book_meta.chapters[].type`）

**问题**：书级 `type` 管全书，管不了跨类型的章。实测《三国军事地理与攻防战略》第 2 章讲官制与军府（④ 制度/沿革型），却被书级 ⑤ 地理型强制填「地形·关隘·要地」，把成都、公安、汉中当关隘列。这种错**格式合规、语义错，四道闸全查不出**——闸A 测可读性、闸B 测账目、闸C 测主张有据、覆盖率测有无漏，都不问「这章该不该长这样」。

**做法**：三层生效，先看上层——

| 层 | 字段 | 作用 |
|---|---|---|
| ① 章级 | `chapters[].type` | 该篇按此类型写笔记字段、出 02 卡片 |
| ② 书级 | `type` | 全书默认类型 |
| ③ 缺省 | — | 02 形态按叙事型（`is_narrative` 缺省 True），模板取 ⑥ 通史型 |

**两条落点**：
- **派工**：`_common.brief_sections` 在章节清单里给覆写章打 `**◀ 本章类型：④ 制度/沿革型（覆写书级 ⑤）**`，并在表头汇总「本书有 N 章类型与书级不同」。Agent 按标注取模板，不按书级。
- **组装**：两条路径都按章判，不按全书一刀切——
  - `assemble_epub.py`：`_ch_show_point(no)` / `_ch_chronicle(no)` 逐篇算，决定该篇是否出「关键要点」卡、是否走 ⑪ 三轨。**不按章判会真丢内容**：书级 ② 思想型（非叙事）把 `show_point` 置 False，其中一篇实为 ① 事件型，该篇要点卡整节不出现，且所有闸都不报（闸只看有没有，不看该不该有）。
  - `pipeline_assemble.py`：同上按章判 ⑪；02 章节一览在**确实有覆写时**才增一列「本章类型」，无覆写不加空列（不给正常书平添噪音）。
- **不写 `type` 就完全无影响**：无覆写的书，00/01/02 与改前逐字一致。

**何时该填**：书的主干类型明确、但某几章换了骨架——通史里的制度章、地理书里的职官章、文集里的年表章。**不填的代价不是报错，是那一章的卡片字段与内容对不上，且查不出来**；填的成本只是 meta 里一个键。

---

## 5 并行 Agent 派工模板（参数化 · 双产出）

```
你是<领域>书籍梳理助手。任务：精读《<书名>》的 N 个章节，输出【双产出】。
文本来自 OCR/提取，可能个别错字，**请结合上下文与领域常识主动纠错**（这是本任务的核心价值之一），但：
 - 每个非平凡纠错都写进 `corrections/` 台账，**先按 Stage 3「纠错判层与留痕落点」判层**：属转录层（错在我方 OCR）的条目加 `"ocr": true`，属底本层的记明原书原形与判据；**03 正文一律不留记号**（〔〕留痕不写入正文）；拿不准的按存疑登记、不臆改；
 - 高频系统噪声在返回开头列"通改清单"，正文直接写修正后字；
 - 绝不无声改字、绝不臆改年代数字（疑则标不猜）；
 - 古籍集注本务必保留夹注（〔夹注〕标记），不可当噪声删。

**标题规整必须先完成**：派工前按 §0.4 走完标题规整——落标题（PDF/EPUB 跑 01c，路径三跳过）+ 定级（三路径跑 00f），`work/headings_missed.json` 的 pending 项已处置、`heading_decisions.json` 已落文件（全 `keep` 也要写并注明已核对）。脚本只呈现事实、不判定，也不阻断，但**未完成不得派工**。

**脚注与正文区分必须先完成**：派工前按 §3.11 走完两道工序——先 `gen_footnote_restore.py` 恢复被剥离的注，再 `00g_mark_footnotes.py` 出候选、逐条人裁、`--apply` 落 `> 〔注〕`；`footnote_candidates.json` / `footnote_report.md` 已出、`footnote_decisions.json` 已落文件（全 `skip` 也要写并注明已逐条复核）、`--check` 未定位项已处置。顺序不可颠倒（先标注会让恢复脚本判重误跳）；同样不设闸、不阻断，但**未完成不得派工**。

需读取文件（页间有锚标记，引用必用锚，勿自行编造页码）：
- **PDF**：`<<<PAGE phys=N book=M>>>`（N=物理页序，M=原书页码）；笔记页码**写法唯一**为 `（原书页码 M）`——行尾、一条一值、全角，`>` 引用行同此规则；禁纯数字 `（328）`／`p.328`／`第328页`，禁多值枚举 `（原书页码 14、29）`；前辅文无印页写 `（phys N）`。
- **EPUB**：`<<<PAGE phys=N book=N>>>`（N 即 SEC idx，无印刷页）；笔记一律用 `（SEC idx=N）` 标注引用，且 `N` 须与所引正文所在文档单元的锚一致。
1. <chapters/xx_名称.txt>
...

本书类型：<主类型 ①–⑪，可附辅类型>
对每个章节输出以下结构（严格按选定类型，不自行增减字段）：
**正文叙述段严守【正文叙述段铁律】（全文见 `references/book-type-output-templates.md`）——转述、禁整段原文搬运、金句每节≤2句、锚点全角（EPUB 用 `（SEC idx=N）` 非半角）、史料罗列砍并、占原篇幅≤40%**（超出即滑向"前半抄书、后半卡片"，须避免）。
<—— 从 §4 类型库粘贴对应类型的输出结构 ——>

**笔记结构硬约束（02 速查卡按此解析，写错即整章抽空）**：每章首行 `## N. 章名`，`N` 取 `book_meta.json` 的**全局篇序**，禁组内局部编号；`**过程要点**` / `**关键原句摘录**` 必须是**独立粗体行**（标题独占一行、内容另起行，禁 `- **X**：` 前缀与 `**X**：说明` 同行）；卷首／前辅文笔记一级标题用 `###` 不用 `#`。完整模板与正文叙述段两铁律全文见 `references/book-type-output-templates.md`。

【产出二·分析笔记】保存为 <notes/NN.md>（Write 工具），并在回复中给完整内容；每条带 `（原书页码 M）`（行尾·一值·全角，禁纯数字与多值枚举；前辅文无印页写 `（phys N）`）。

要求：忠实原文，数字/人名/年代/术语不臆造；每条带原书页码锚点。
```

> 提示：大章节务必强调"仔细完整读完"；务必让 Agent 把两份产物都落盘，避免长输出截断丢失。领域与输出结构**解耦**——领域决定助手身份，类型决定输出字段。

### 5.1 派工标准与子 agent 质量控制

| 书籍字数 | 推荐模式 |
|---|---|
| <10 万字 | 单 agent |
| 10–20 万字 | 单 agent + 子 agent 可选 |
| 20–30 万字 | **必须派子 agent** |
| >30 万字 | **必须派子 agent + 单 agent 整体检查** |

**派工前（替代人工估算与手写 brief）**

> 派工简报**必须含「笔记结构硬约束」块**：`gen_dispatch_brief.py` 已自动注入，**手写 brief 同样须照抄该块或直接用生成器**。实测手写简报漏这块 → 8 份笔记自创「章／节／###」层级，02 速查卡首轮抽 0 条（Moon 第09册）。

- `gen_group_plan.py --work <work>` → `group_plan.json`：贪心装箱分组（章节连续、不拆章、前辅文独立、超长章提示章内拆分），避免漏前辅文与组间失衡。`phys_end` 由脚本从相邻篇推导，book_meta 不必手填。
- **派工提示只有一个公共渲染源**：段落文本统一由 `_common.brief_sections()` 产出，下列两个脚本只是两个出口——
  - `gen_brief.py <work> [--meta <book_meta>]` → `_brief_common.md`（**全书级单文件**：书籍信息 / 章节切分 / 双产出要求 / 通改候选 / 专名 / 简繁 / 8 条漏校模式 / 执行铁律）；
  - `gen_dispatch_brief.py --work <work>` → `briefs/group_NN.md` + `_index.md`（**分组级**：本组章表与 phys 区间 / 重点专名 / 前卷经验 / 第一轮漏校模式 / 纠错要求 / 产出路径），公共段落同源嵌入，小节序号动态编号（无跳号）。
  - 两者都**只读 schema 权威键**（`book`/`type`/`total_phys`），缺键打 stderr 告警而不是往交付件里写「（待填…）」。
  - 跨卷专名**默认不注入**：`--proper-names all`（同一多卷本整套）或 `--proper-names topic --topic 甲午战争`（按主题桶）显式开启，理由见 §5.2。跨卷错形继承另走 `gen_error_forms.py --inherit <已完成卷 error_forms.txt>`。
- **撞 429 的处置**：先试命名模型通道（`model=lite` / `model=reasoning`）续跑；若仍立即失败（账户级限流，实测命名通道同样秒级失败），**停止继续派工**，转主控接管未完成组，不要反复重试。已中断的组可从会话转录（WorkBuddy 项目目录下 `*.jsonl`）的 `reasoning` 块找回子 agent 已做的逐行错形清单与频次核验记录，先落盘 `corrections/` 与 `reading_progress`，再定向采样章节开头补写 `notes/`——转录里找回的是错形与频次，不是完整叙事分析，不能据此省掉补写。

**回收时（客观校验，不合格即返工）**

| 校验项 | 判据与工具 |
|---|---|
| 覆盖率 | 每组 `reading_progress.md`（或 `.json`）记行范围 + 已读行数 + 发现错误数；`check_reading.py --work <work>` 按三种口径（全局行 / 章内行 / 已读行数和）自动判定，覆盖率 ≠100% 即返工。**该结论以「精读覆盖率（逐行）」一行写进 00 设闸审计报告与 `work/audit_report.md`**：无记录时明写「未执行 · 不代表通过」，因为漏读页的错误不会进台账，闸B 也查不到。**覆盖率只证明「行范围被声明过」，不证明「这一页真的打开过」**——要证明后者，在 `reading_progress.json` 的 `records[].evidence` 里逐条写 `{"phys": N, "quote": "该页上的一句话"}`，再跑 `check_reading.py --work <work> --evidence`：每条 quote 须在该 phys 的底本页块中逐字命中（比对前去空白，容忍 OCR 硬换行）。编一处 quote 只有在它确实来自那页时才会命中——**但前提是 quote 由阅读者亲手摘录**；脚本代抽的 quote 同样 100% 命中，故 evidence 能证伪「编造」，不能证伪「没读」。默认只报告；`--require-evidence` 才把「无证据/未命中」判为失败。 |
| 专名族一致性 | 全书 grep 高频专名：A 组校过的错形须确认 B/C/D 组同形也被覆盖；组间补丁密度差异 >2 倍须复核低密度组。线性阅读抓不全同族多变体（「吴淞」→具淞/臭淞/哭淞/昊淞/吴滋），此检查是漏改最后防线 |
| 返工上限 | 2 次仍不达标 → 单 agent 接管该章，00 的成书过程记「子 agent 质量不达标，单 agent 接管」 |
| 职责分离 | 子 agent 只做单章逐字精读 + phys 定位补丁 + 单章笔记；systematic 类（形近/专名/书名号）由单 agent 统一建全局补丁，避免邻章重复冲突 |

**phys 口径（派工第一口径，填错即成批回退）**

- **PDF**：`phys` = `old` 所在页块的**物理页号**（`<<<PAGE phys=N>>>` 的 N，**不是**印页 M）。偏页病根是 old 太短——派工侧 old 带足上下文（≥6 字）使全书唯一命中，收工侧用 `check_ledger.py --one` 当场核。
- **EPUB**：`phys` = **SEC idx**，不是切分序号。看到成批回退先查派工口径。
- **批量归位（收工侧）**：成批偏页用 `05b_calibrate_phys.py --work <work>`（Stage 3 收尾 / Stage 4 前置）：按 assemble 同口径定位，声明页未命中且全书唯一命中才归位（moved），多命中不动、单列待人工；默认 dry-run，`--apply` 落盘，幂等。退出码 1 = 有 unresolved 需人工处理（不改动）。

### 5.2 跨卷专名标准库与攒库（E1）

**库**：`references/proper_names_cross_book.json` 收录已确认专名（含 `wrong_forms` 错形清单）与 `compound_words` 复合词，供 `gen_brief` / `gen_dispatch_brief` 注入 brief（**提示性、人工确认、不自动改字**）。适合同一系列多卷书（如《六十年来中国与日本》八卷共用奕訢/奕劻/吴大澂/大隈重信）。可机读 JSON，除供派工注入，亦可被 MCP / 外部程序直接查询复用。

- **注入默认关闭**（`--proper-names off`）：这个库是**全库单一库**，条目来自互不相关的系列（实测主体系「三十年战争·威斯特伐利亚」与「甲午战争·清末人物」两族）。无条件注入等于给每本书一条错误先验——唐写本《史通》的 brief 里出现「奕訢/吴大澂/大隈重信」，子 agent 会拿清末专名的错形规则去套唐代文本，**比不注入更有害**。
- **开启方式**：`--proper-names all`（同一多卷本整套精读）或 `--proper-names topic --topic <词>`（按库条目的 `topic` 字段过滤）。要让某族专名可按主题取用，就在库条目上补 `"topic": "甲午战争"` 这类主题桶；未标 `topic` 的条目只在 `all` 下出现。

- **唯一入口**：加载一律走 `_common.load_proper_names_lib()`，两脚本不得各自拼路径（复制即漂移）。权威库 = `references/`（195 条专名 + 7 条复合词，错形取并集）；`resources/` 下同名旧副本仅作历史回退，**不得作为写入目标**——`export_proper_names.py` 写回的始终是 `references/`。

**攒库（精读即攒库）**：收尾跑 `python scripts/export_proper_names.py --work <work> [--apply]`（默认 dry-run 只预览，`--list` 打印摘要），从 `corrections/*.json`（type/reason 命中专名线索者，正字取 `new`、错形取 `old`）与 `book_meta.proper_names` 抽本书实战确认过的专名，**并集写回**。

- **为什么顺手做**：精读是逐字过底本的过程，此刻记下异形增量成本近零；等跨册引用/检索时再回头补，要重翻全库、成本高且必然漏——这是给引用阶段打地基，不是超前建设。
- **防污染（与 E1 同纪律）**：新增一律 `confirmed: false`，人工确认后才进 brief；只做并集、绝不覆盖已有条目（错形取并集、source 追加书名）；不自动改字。
- **噪声护栏**：正则型补丁（old 是正则原文）、删除型（new 为空，无正字可立）、单字（<2 字）不入典；reason 中的否定表述（「非专名」「不是人名」）不计数。

---


## 6 全局规则与交付件规范

### 6.0 交付件换行符铁律：全库统一 **LF**

- **五件（00–04）与全部中间文本一律 LF。** 写盘统一 `newline="\n"`；**禁** `newline="\r\n"`、**禁**手拼 `"\r"` 行尾。
- 为什么：① Windows 下 `open(path, "w")`（`newline=None`）会把 `\n` **自动翻成** `\r\n`——这是交付件 CRLF 的系统性来源，`_common.safe_write` 因此显式加 `newline="\n"`；② 旧「库内统一 CRLF」规则与 Obsidian（CodeMirror 6 保存即把 CRLF 归一为 LF）结构性冲突，实测同一库内 CRLF/LF 已各半，规则事实上失效。
- **`\r\r\n` 双 CR 陷阱**：对**已含 `\r\n`** 的文本再用 `newline="\r\n"`、或再拼一次 `"\r"`，会得到 `\r\r\n`——在 Obsidian 里表现为每行后多一个空行、行数虚增约一倍。修法是「**连续 CR 整段折叠为一个行尾**」（`re.sub(r"\r+\n", "\n", raw)`），不是简单的 `\r\n`→`\n`。
- 全库扫描/归一工具：`<书库>/_tools/eol_to_lf.py`（`scan`/`--fix`；`classify()` 会单列报出 `CRCRLF(双CR腐化)`）。

### 6.1 闸体系权威定义（唯一真相源）

> 本技能所有「闸」只在此处定义一次，他处（§0.2 速查表 / §3 / 两路径 assemble 脚本 / 00 模板）只引用本节记号与口径，**不重定义**。改闸口径只改此处。

**三道闸，都测书、不测台账；哪一支进退出码以 `check_book.py` 为准。其中闸A/闸B 可阻断，闸C 只报告。**

| 闸 | 测什么 | 判据 | 未过怎么办 |
|---|---|---|---|
| **闸A 可读性抽检** | 书读得通吗 | 随机抽页（每章至少 1 页，总量 ≥10 页），以 `ocr_confusion_dict` 为独立基准扫 03 干净正文，输出「phys + 疑似片段」清单 | 清单交人核；确认是书的错就改 03 并在 04 留痕；确认是误报就记一笔放行 |
| **闸B 书账互释** | 03 与 04 对得上吗 | ① 04 记录的每一处，03 无残留（字面型 `old` 残留 = 0；正则型再施加一次不再改变正文）；② 03 中每一处非原文改动，04 有对应记录 | 报差异清单，人工裁决；**不自动重算** |
| **闸C 主张有据**（报告项·不阻断） | 01 的每条主张，底本里有没有支撑句 | `check_claims.py`：从 01（或 notes）抽「论题/要旨/结论/论证/认识/意义/局限」等主张型小节，逐条回 03 该页及邻页找共现实体。≥2 个共现实体＝✅有据，1 个＝⚠️弱据，声明页与邻页皆无＝❌无据。**字面判定，不是语义等价** | 报「✅/⚠️/❌」三档与无据清单（`work/claim_no_evidence.md`）。无据多来自三处：跨页概括、该标 `〔C 推断〕` 而未标、概括过度。**不阻断**——无据率高的书先看是不是类型本身以主张为主（②⑦⑩），别拿数字当质量分 |

> 闸A 清单不阻断；闸B 只有**正向残留**是内容类阻断，反向五类差异为报告项。闸C 全程不阻断。`gate_report.md` 对闸A 分三态落盘：抽了几页 / 混淆词典是否可用（不可用即「未执行」，不得据此判通过）/ 有无已知事故错形命中。

**为什么只三道**：每个闸都是一个可被优化的代理指标，指标一多，注意力就从书转到闸上。闸C 之所以只报告不阻断，是因为「主张有没有据」在字面层判不准——判错方向的两个代价不对称：漏一条无据主张，读者至多读到一个概括；把有据主张判成无据并逼人返工，则会让人去给本来正确的段落硬凑引文。故闸C 只做提示。闸之外的一切校验都是报告，只打印，不阻断、不返工。

> **三个入口**：`check_ledger.py`（台账可落地性：事中 `--one` 核一条，全量默认出体检报告）、`check_book.py`（闸A + 闸B + 交付完整性，**唯一阻断**）、`check_reading.py`（覆盖率 100%，测「行范围有没有被声明」；`--evidence` / `--require-evidence` 另核逐页关键句是否在该页逐字命中。**两者都不证明内容被真读**——须配合纪律三的本人回填、终检分布核对与定稿前抽问）。
>
> 两路径 assemble 内部调 `check_ledger.py --strict`（只拦 schema 崩溃）与 `check_book.py --no-delivery`（**预检**，只报告、不阻断出书）；**定稿后 assemble 自动对真实交付目录跑完整 `check_book.py` 终检**（`--gate` 默认开，`--no-gate` 可跳过）。终检有阻断项时 assemble 返回 1——交付件已落盘可检视（与「缺陷件不落盘」不矛盾：那指中途崩溃），按各节处置提示定点修（「定点改 03 / 改台账」），修完重跑，勿带阻断项入仓。**预检输出 ≠ 终审**：此刻 00/01/02 尚未生成，交付完整性（五件齐全/格式/图引用/指纹/预处理闭环）不查。

**报告项（不阻断、不进退出码）**

> ⚠️ `check_anchors` 锚点完整性是 assemble 的 **R4 硬闸**（`_common.check_anchors` 在写任何交付件前 `raise SystemExit(2)`），**不在**下列报告项之列——锚点不全 assemble 直接拒产，并非只报告。四条断言：① 页锚数为 0；② 03 锚数 < struct 锚数；③ 按 phys 归并后的页块数 < 锚数（同一 phys 出现两次，dict 后块覆盖前块，被覆盖页正文静默消失）；④ `book_meta.total_phys` 给定时与页锚数不等（struct 自身缺页，②③ 都查不出）。这四条都是恒真性质：不依赖书型、无需人判、没有误报空间。**书型相关的形态性质（引号/括号配平、标题层级、逐页字数偏离）不做闸**——实测 300 本已交付书里 272 本括号计数不配平（91%），西文书引号转换、古籍夹注、跨段引文都会让它假红；假红清单没有信息量，只会把注意力从书转到闸上。这类差异交闸B 反向按「形态差异」人判。

| 报告项 | 查什么 | 落到哪 |
|---|---|---|
| 检索可达性 | 正确形态在 03 可达；检索词＝章名 ≥4 字片段 + `book_meta.proper_names` + 词典正形（仅取底本出现者） | 00 |
| 02 完整性 | 02 逐章有对应事件/概念/名句 | 00 |
| 引文逐字率 | 笔记「**关键原句摘录**」各条在 03 逐字命中（**C 口径**，四类分栏：✅03逐字 / ⚠️仅raw / ⚠️03疑似残留 / ❌均无；`04_check_citations.py --auto`，与两路径 assemble 同源） | 00 |
| 交付完整性 | 五件齐全、BOM/CRLF/占位符、03 图引用 ⊆ `imgs/`·`fig/` 实体、00–03 sha256 指纹 | `check_book.py` 输出（指纹不符只报告：修订路径改过则正常）。裸 `XXX` 按「上下文 ±8 字符含汉字」判占位——拉丁文献卷次 `SS. XXX, 2` 一类纯 ASCII 用法不阻断 |
| 错字清单三项（报告项·不阻断） | ① 错字清单复扫：`work/error_forms.txt`（人工确认的高频同形误全集，触发链见下）所列错形在 03 残留清零；② 方向校验：补丁 old→new 方向未写反；③ 裸单字覆盖：裸单字补丁的误面。与闸A 互补（闸A 扫混淆词典基准，本项扫人工清单） | `audit_report.md` 三行；`error_forms.txt` 缺失即三项如实标「未执行（无对象可查；不代表通过）」 |
| 数字一致性（报告项·不阻断） | 全书「数字+单位」抽出后按（实体, 单位）归组，同一实体出现 ≥2 个不同数值即报。`check_numbers.py`，中文数字与阿拉伯数字等价归一（「三万」≡「30000」），区间表述（「八万到十万」）不判冲突 | `number_consistency_report.md`。冲突**不等于错**（在编/实有、投入/总数、直线/道里都是合法差异），逐组三选一裁定后写进 04 §四 4.4 |
| 覆盖问答题（报告项·不阻断） | 从 03 逐章机械出 5 题（谁·哪里 / 何时 / 多少 / 结果），闭卷只用 01 本章作答，按章算覆盖率。`probe_coverage.py`，题面取原句挖空、答案即被挖掉的片段 | `work/coverage_probe.md`；`--checklist` 另出 `work/coverage_checklist.md`（各章须覆盖的核心对象，派工 brief 自动注入） |
| OCR 页级置信度（报告项·不阻断） | `01a_ocr.py` 逐页记识别行均分与最低分，低于 `--low-score-warn`（默认 0.90）的页进清单。均分低 ≠ 该页必有错，但错字密度显著更高 | `work/ocr_page_scores*.tsv`（全量台账）+ `work/ocr_lowscore_pages*.md`（低分页清单，派工 brief 自动注入） |
| 脚注号形态（报告项·不阻断） | 03 里仍存留的非标准脚注号形态（`[12〕`/`〔12]`/`[3}` 等）。归一本应由 `corrections/00z_footnote_form.json` 种子完成，此处分非空即说明种子未登记/未生效/被人标 deleted。标准 `〔N〕` 与 4 位以上（年份/书目，本来就不该归一）分列，不判错 | `check_book.py` 输出 + `gate_report.md`「脚注号形态」节 |

**缺陷件不落盘**：两路径 assemble 先把交付件写系统临时暂存区，整条装配流程走完才整体定稿到真实交付目录；中途退出（前置缺件 / 台账 schema 崩溃 / notes 解析不出章节）时真实交付目录不被触碰，上次成果不被破坏。定稿之后 Stage 5 的闸A/闸B 若认定书有问题，走修订路径定点改 03 并回写 04。

**审计落盘**：设闸结论落 `work/gate_report.md`，三项——闸A 抽检清单、闸B 差异、交付完整性；00 的「成书过程」引用这三项结论。assemble 另产 `work/audit_report.md`（报告项汇总，15 项字段，首项即「精读覆盖率（逐行）」），两者分工：`gate_report` 记闸判据，`audit_report` 记流程数据。15 项字段（键名 → 标签）依次为：`reading_coverage` 精读覆盖率（逐行）、`anchor_stats` 页码锚点统计、`retrieval_reach` 检索可达性、`error_form_residual` 错字清单复扫、`error_form_direction` 错字清单方向校验、`error_form_bare` 错字清单裸单字覆盖、`confusion_dict` 混淆词典扫描、`patch_replay` 补丁回放（记录→正文）、`chapter_completeness` 章节完整性、`citation_verbatim` 引文逐字率、`trace_ledger` 纠错留痕、`pending_conflict` 存疑待核（补丁冲突）、`patch_apply` 补丁施用、`silent_delete` 静默删除（结构性噪音）、`zero_fabrication` 零虚构；某字段本路径无数据时传 None → 渲染 N/A 并注明原因，不留缺口。

**报告口径（如实优先）**：`audit_report.md` 与 00 设闸审计报告只记录**已执行**的检查。凡标「未执行 / 无法判定 / 无样本 / 跳过」的项，按字面读作「这件事没有做」，**不得读成通过**。历史教训是覆盖率从不进报告、交付级复扫无条件打印 PASS，读者只看到一份漂亮的通过表，反而掩盖了没读、没改的部分。缺项须写明原因与去向（如 `work/reading_check.log`），不留空白填「N/A」了事。

> **`error_forms.txt` 触发链（人工，不自动）**：全书高频同形误的候选清单由 `gen_error_forms.py --work <work>` 生成 `error_forms.candidates.txt`（候选 + 出现次数佐证 + 人工确认要点），人读候选、删头注、定案后改名为 `error_forms.txt`，下一场 assemble 才扫它。流程任何环节都不自动生成该文件——未提供即错字清单三项「未执行」。该书型（如 per-phys 定点补丁为主、无全书高频同形误）跳过属正常，残留由闸B 兜底；多卷本 / 高频同形误多的书才值得跑。

#### 6.1.1 闸A 可读性抽检

- **抽页口径**：全书按 phys 均匀抽，每章至少 1 页，总量 ≥10 页；不足 10 页的书全抽。
- **基准独立于台账**：以 `ocr_confusion_dict`（不依赖 corrections）扫 03 干净正文，账本没列的错字也能抓。
- **输出必须带 phys**：形如 `phys=112 | 「国民党车队」| 疑为「国民党军队」`。**指向书里的位置，不指向台账**——照着清单去改 03，不要照着清单去改补丁。
- **判定由人**：抽检是抽样，不是全量证明；抽到的每一页都要记录"已读过"，清单为空也要记。
- **0 命中不是通过证明**：清单为空只说明「未发现已知事故错形」，不得作「书已读通」的证据；混淆词典不可用时闸A 记「未执行」，同样不得读作通过。
- 完整口径见 `references/gates-detail.md` 一。

#### 6.1.2 闸B 书账互释

- **正向**：04 记录的每一处改动（含 §四 4.2 人工修订），在 03 干净正文（先剥〔〕留痕）里 `old` 残留 = 0、`new` 命中 > 0。**`old==new` 空转记录不判残留**（v2.3.1）：不产生改动的记录（典型 `type=存疑`「拿不准、只登记不改」）书里留着 old 天经地义；该不该标 deleted 由 `check_ledger` ⑤ 形态学报告（不阻断）提示。**§四 4.4「考据裁定与预处理处置登记」不参与**（v2.2.0）：该节是人写裁定记录（多为「裁定不修」），「原文→改后」行形是记录在案的决定而非修订动作，参与正向会把合法文本误判残留。**§四 4.1「经核实撤销的补丁」（墓碑审计节）与 4.3「派生件同步」同样不参与**（v2.3.1）：撤销补丁的 old 本就该留在 03，当修订解析等于把台账已排除的东西重新放进正向——实测《中国的历史脉动》54 条撤销补丁被当修订解析，一条被 `_REV_RE` 截断出假 old==new 误阻断、两条截断出短 new 假报 2 页未登记差异。**判定域＝正文区**（首个真锚 `<<<PAGE phys=N` / `<<<SEC idx=N` 之后，`_body_of`）：03 头部是技能脚手架、用简体模板＋`book_meta` 字段值拼成，不是书的内容——繁体书的简→繁 systematic 通改会把头部简体逐条判成"残留"（实测 575 页繁体书假残留 28 处、正文 0 处；全库 159 本中 7 本共 54 条）。无真锚时回退全文，宁可误报不可 fail-open。细则见 `references/gates-detail.md` 二。
- **正则型补丁同口径**：记录源只认 `corrections/*.json`（`_common.load_active_patches`；`patch_manifest.json` 是派生件，只管墓碑与稳定 id）；正向残留按幂等判据 `is_residual_regex`（再施加一次是否改变正文区），与 `emit_apply_report` 共用。底本命中由应用报告与 `04 §三` 按 `re.subn` 计，不进闸B 判据。不能用「03 仍匹配该正则」判残留——正则型的 `new` 常仍落在 `old` 的匹配集里。正则型正向残留同样进阻断。
- **反向**：03 里出现的非原文改动，在 04 有对应登记。定位基准为 **body0 优先、raw 兜底**（施加器兼容两种 old 形态，判据统一在 `_common.find_span_dual`）；仅靠 raw 命中的条目单列为「附 raw 让位命中」，不计入②附或③。差异按五类报，**不要合成一个数**：
  - **① 已登记（消除误报）**：账里有这条，只是底本带空格/全半角差异，逐字比对命不中；放宽匹配即复现。
  - **② 页归属错位**：账的 `phys` 写错，补丁按全局回退仍生效、改动落在实测页。报「台账 phys=A / 实测 B」，处置是改台账页号，不是改书。
  - **②附 全书 0 命中**：`old` 特异化后（或补丁已删）原串在 body0 与 raw 两种基准下全书都 0 命中——不是漏改，单独报出来免误解。
  - **③ 真未登记**：账上谁都解释不了，才是要人动手补登记的。
  - **④ 结构标注**（2026-10-22 新增）：整页差异**全部**是行首 Markdown 标题标记（插入内容恰为 1–6 个 `#`，别处一字未动）——即 03 有标题、struct 侧没有。这**不是内容改动**，是「标题只落在 03、没落 struct」；单列、**不计入未登记**。判据故意收得很紧：正文里真出现井号、或标题被改写（插入带字）都仍走 ③。处置见 §0.4——用 `01c_add_headings.py` 把标题补进 struct 后重跑 assemble，本项自然清零且重跑不丢；层级是否标对另按 §0.4 的 00f 定级工序人工复核。
  维民实测：旧口径报 47 页「未登记」，拆开后只有 1 行是真的（其余 9 条①、0 条②，另 275 条「账/底本错位」全是逐字节比对造成的假阴性）。
- **只查 active**：`status:"deleted"` 的补丁不查。
- **失败不自动重算**：报差异清单，交人裁决。确认书对账错 → 在 04 §四 登记并放行；确认账对书漏 → 补改 03 并回写 04。

#### 6.1.3 补丁可落地性：闸前移

- **写一条，验一条**。每写一条补丁，立即在对应页块核对：`old` 是否真的存在、是否多命中（>1 处即提示 `old` 太短，建议带 ≥6 字上下文使全书唯一命中）、是否与已有补丁冲突。
- **0 命中当场提示**：此时上下文只有一条，人判得了、执行者也判得了。若原文那处确有错而 `old` 找不到，是 `old` 写错了，不是书错了。
- **不做事后总清算**：事后上千条积压错误是噪声，最终必然被"想办法让它闭嘴"绕过；事中一条是信号，能被处理。
- **批量体检**：`check_ledger.py <work>` 不带 `--one` 即全量体检（0 命中清单、多命中简表、冲突项、加字通改误伤、台账形态三类、**印页偏移误用探测**、**通改补丁 0 命中 dead 检查**），只报告，不阻断。
- **台账形态三类**（都不影响「能不能改」，但让账与书对不上号）：`old==new` 空转（废补丁，标 deleted；**例外**：`type=存疑` 的 old==new 是「拿不准、只登记不改」的正当登记，不标 deleted，由 00/04 存疑汇总表收集，闸B 正向亦不判其残留——v2.3.1）；`old` 写成一行而底本跨行（能施加，但照 `old` 去正文里搜搜不到）；同页两条 `old` 命中区间相交（assemble 按长 old 优先静默丢短的一条）。

#### 6.1.4 跨行连行与页块定域

- **跨行连行**按「仅匹配视图、按坐标回拆」实现（命中返回原 body 坐标，不改写存储的换行结构），`test_logical_join.py` 固化回归。
- **页块定域**：`_page_blocks` 按 `<<<PAGE phys=N>>>` 切块，补丁只在声明页块内生效；应用报告 `emit_apply_report` 两路径共用（含 A+C 修正），`test_emit_apply_report.py` 固化回归。`status=deleted` 的 tombstone 整条跳过存在性校验。
- 完整细则与实测根因见 `references/gates-detail.md` 五。

### 6.2 `00_梳理总览与目录对照.md` 的「成书过程」一节

成书过程一节记三件事，读者看这一节就知道这本书怎么做出来的、还剩什么问题：

> **写在哪**：写 `work/00_after.md`，**不要手改 00**。assemble 每轮整篇重写 00，手写的会被下一轮抹掉；而装配期约定该文件存在即追加到 00 末尾、且追加在指纹计算之前，所以指纹天然包含它（两路径同口径，见 §3E「组装」）。旧做法「assemble 之后另跑一个 finalize 脚本补 00 再重算指纹」已不必再写。

1. **关键判断**：底本类型与页码体系怎么定的、结构清洗做了哪些、有无形态特殊之处（整页图、批注、多套页码）。
2. **派工概况**：分章方案（章范围 / phys / 字符数 / 补丁数）、各组产出、合并校准中的主要问题。
3. **收尾结论**：闸A 抽检清单的处置结果、闸B 差异的裁决、已知遗留问题。存疑项从 `corrections/*.json` 中 `type=存疑` 或 `reason` 以"存疑"开头的补丁自动汇总成表（来源 / phys / 原文 / 存疑说明）。

> **数字口径统一**：补丁总数、active/deleted 计数与 `patch_manifest.json` 最终态一致；新增或撤销补丁后须回写本节数字。

> **v2.1.0 预处理审计自动汇总（2026-10-20）**：assemble 生成 00 时自动读取 work 目录下 `table_audit.json` / `region_noise_audit.md` / `figure_gaps.json` / `simplify_leak_report.md`，在「五、预处理审计」小节汇总四份报告的关键指标（表格红旗数、碎片剥离状态、图片缺口数、简繁通改候选数）。执行者补写「成书过程」一节时，可引用该小节数据，不必手动抄写。预处理发现的红旗项是否处置，由 `check_book.py` 预处理闭环检查自动报告（不阻断）。

### 6.3 `04_改错留痕.md` 规范 → 见 `references/delivery-specs.md`

台账主源 + diff 兜底。五节：**§一 通改总清单**（只列在底本真实命中的改动，按 old→new 聚合）/ **§二 逐页明细**（按 `phys` 分组，是"翻到某页查改了什么"的主体）/ **§三 一致性自校验** / **§四 撤销与人工修订**（含预处理处置登记：00b表格重建/00c碎片剥离/00d图片补嵌/00e简繁通改/00f标题结构复核的处置结果）/ **§五 交付指纹**。`patch_manifest.json` 保护台账完整性（删除标 `deleted`，不物理删）。v2.1.0 起 assemble 自动把预处理审计汇总进 00 §五，check_book 自动检查红旗项是否在 04 有处置登记（报告项，不阻断）。

**§四 撤销与人工修订**记两类事，格式逐条为一行：
- 经核实撤销的补丁：`phys / 原补丁 old→new / 撤销理由 / 核实方式`；
- 修订路径下的人工定点修订：`phys / 原文 / 改为 / 理由`。

**4.4 考据裁定与预处理处置登记**（v2.2.0）：源文件 `work/04_dispositions.md`，存在即由 `gen_correction_ledger.py` 整体并入 §四作为 4.4（走 `safe_write`，LF/原子/备份）——考据裁定（为何某处不修）、预处理红旗项处置、不阻断遗留都记在这里，**无需手工贴 04**（历史上手工贴补每轮被冲掉、文本写盘转 CRLF、描述词形被卫生检查擒，三连坑）。源文件即 4.4 正文：自由 Markdown，**小节标题只用括号编号（如 `#### （一）…`）或三级以下无节号标题，不得使用 `#### 四、`／`#### 五、` 或任何含 `## 四、`／`## 五、` 子串的标题**——04 主结构的 `## 四、`～`## 五、` 是检查器的豁免边界（`check_book.py` 按行首恰好二级节标题识别），并入内容不得仿写；勿写文件级大标题。该节被 `check_book` 豁免占位符扫描与人工修订解析，描述性引用词形安全。规范见 `references/delivery-specs.md` §四。

> 撤销也是改动，与改错同记一本账，才能"翻到某页就查到这页发生过什么"。

### 6.4 图版嵌入工具链 → 见 `references/delivery-specs.md` ＋ `references/figure-pipeline.md`

整页图版（`06_*`）+ 正文内嵌图版（`07_*`）；**路径三（PaddleOCR 三件套）跳过**。
`figure-pipeline.md` 是操作手册：三条路径分流、07_ 链四步顺序、Tier1 复用纪律、常见坑速查。

### 6.5 混淆词典机制（OCR confusion dict）

`scripts/ocr_confusion_dict.py` 提供**独立 OCR 混淆基准**——不依赖 corrections 台账，直接对 03 干净正文扫描已知错形，补上「只查台账就查不出台账没列的错」这一盲区。

**两类条目**：
- `compound`：复合错形 → 正字（≥2 字，串本身即诊断，绝不会是合法正字）。如 `磨宋→唐宋`、`剌史→刺史`、`待臣→侍臣`、`两磨书→两唐书`。闸A 直接 `count(wrong)>0` 即列为疑似片段（安全，因复合串绝不合法）。
- `char_class`：裸单字混淆类（**禁止裸计数！**）。如 `磨→唐`（ctx 正则 `磨(?=宋|语林|书|朝|蕃|长安|方镇|研究|史|两京)`）、`剌→刺`（ctx `剌(?=史)`）。核查侧用 `ctx` 正则扫 03 残留；合法 `磨勘/磨练/秋毫` 不匹配任何 ctx 正则，**永不误伤**。

**归口（2026-10-19 统一）**：词典的调用方是 `check_book.py` 闸A（抽页 × 词典，输出「phys + 疑似片段」交人核）；**两路径 assemble 均不自动做全书词典普查**——assemble 只回答「装不装得出」，书对不对由闸A 独立判定。`scan_confusion_dict(clean_text, book_type)`（`_common.py`）是闸A 复用的扫描实现（单一真相源）；需要全书自查时直接调该库函数（无独立 CLI）。

**独立基准的价值**：`ocr_confusion_dict` 的 `COMPOUND` 表**不依赖台账**，由闸A 对 03 干净正文（抽页）扫已知错形，把「Agent 漏掉的复合错形」报出来。三书实测挖出基层「两《磨书》」、中层「王助成」两处台账漏网真错字并补丁修复——这是打破「账本没列即全闸全盲」的唯一机制。

**种子**：赖瑞和（制度史/职官/通史）书型已预置；按书型分桶（`book_meta.type` 命中才启用 `char_class`）。

**C 类 `GENERAL` 通用桶（跨书·pattern 必填，禁裸串）**：`COMPOUND` 要书名/职官/专名式长串才安全，但大量「2 字错形」形近误读（`自已`→`自己`、`股墟`→`殷墟`）**错形本身可能就是合法词**（文言「自已」＝自止），只能靠正则边界区分。三类条目的存储形态与扫描方式必须对号：

| 类 | 存储 | 扫描 | 为什么 |
|---|---|---|---|
| A `COMPOUND` | `错形 → 正字` | `count()` | ≥2 字串绝不合法，裸计数安全 |
| B `CHAR_CLASS` | 单字 + `ctx` 正则 + `book_types` | `findall(ctx)` | 单字裸计数必误伤（磨勘/磨练/秋毫） |
| C `GENERAL` | `pattern` 正则（负向断言排除合法搭配） | `finditer(pattern)` + 白名单范围跳过 | 2 字错形跨词边界必然高频合法 |

- **入库判据（只收「裸串即错」的高置信条目）**：① 该 2 字串现代汉语与文言中都不是词；② 合法反例能用负向断言（`(?!州|县|郡|府|道)` 排除「攻占代州」）或白名单（`四盘磨`）排除；③ **正例/反例双向断言写进 `test_confusion_general.py` 才算入库**，只写正例等于没验。
- **实测否决清单**（记在 `ocr_confusion_dict.py` 模块 docstring，勿重复试错）：`日的`/`问的`/`面已`/`上要`/`全而`/`因面`/`从面`/`方而` 是正字跨词边界产物（224 本已交付 03 实测：「日的」3055 处/164 本、「问的」807/116、「面已」620/122、「上要」435/125）；`深人`/`出上`/`商入`/`战土`/`工家`/`绝人`/`人型`/`幕地`/`铭日`/`时问`/`工族`/`上室`/`礼会` 合法占比高。**教训：2 字条目一律先到已交付库验合法占比，再决定收不收。**

**验收红线**：任何改造不得误伤 `磨勘/磨练/秋毫`、`墓志(395)/韩昌黎(43)/刺史(374)`——检验「裸单字未裸计数」是否落实的硬指标。

### 6.6 corrections schema 契约（check_ledger.py）

`scripts/check_ledger.py` 承担 schema 校验：assemble **加载补丁之前**以 `--strict` 子进程调用，只拦 `exit(1)` 会让施加器崩溃的脏数据；其余可落地性问题（存在性 / 多命中 / 冲突 / 加字误伤 / 形态三类）一律只报告。本节只讲 **schema 契约本身**：

**[ERROR]（阻断 assemble）**：缺 `old`/`new` 键（删除型须显式 `"new": ""`）；`old`/`new` 非字符串；`old` 空串；per-phys / merge 补丁 `phys` 非整数或 <1；`status` 非法枚举；`systematic`/`regex`/`silent`/`ocr` 非布尔；`regex:true` 但 `old` 不可 `re.compile`。

**[WARN]（不阻断，仅提示）**：`systematic` 但 `phys` 非 `ALL`（系统噪声通改应 `phys=ALL`）；裸单字 `systematic`（须 `--force-systematic` 放行或改复合补丁）；`old` 含描述性文字（可能命不中）。

**字段契约（未知键不得静默）**：`KNOWN_KEYS`（35 个）= 补丁字段全集，取自全库 1705 份 / 54863 条补丁的实测键频次——12 个核心键（`old/new/phys/reason/type/source/systematic/ocr/silent/status/regex/merge`）+ 23 个扩展键（`id/kind/book` / `note/notes/fix_note` / `verified/skipped` / `count/total/group/items` / `date/tail/category` / `doubt/unit/by_conf` / `revision`，以及 `delete_reason/deleted_reason/delete_date/deleted_date` 四种拼写并存的历史遗留删除键）。三条判据：

- **`deleted` 键 = ERROR（不是 WARN）**：工具只认 `status:"deleted"`。带 `deleted:true` 的补丁会被当 **active 正常施加**——对「已核实应删」的补丁而言，这是把废弃意图变成实际改字（全库曾有 125 条用此写法）。正解：改 `"status":"deleted"`（保留 old/new）或整条删除。
- **核心键拼写错误 = ERROR**：未知键过 `difflib.get_close_matches(k, CORE_KEYS, cutoff=0.8)`，命中即报「疑似拼写错误」。理由：未知键被静默忽略，补丁语义随之改变（`sysmatic:true` 的通改降级成单页补丁，是静默少改）。
- **其余未知扩展键 = WARN**：不阻断，只提示「不在契约内（将被忽略）」。

`status=deleted` 的 tombstone 跳过全部 schema 校验（已声明不施加，多余键无害），与补丁可落地性校验（§6.1.3）行为对齐。回归用例：`test_patch_schema_fields.py`（deleted 废弃键 / 拼写错误 / 未知扩展 / tombstone 四向）。

**退出码**：`0` = 通过（仅 WARN 或无问题）；`1` = 存在 ERROR（`--strict` 时须修复再 assemble；不带 `--strict` 的全量体检永远 0，只报告）。**不误伤实测**（字段契约加入后重跑）：三国志 / 三国军事地理与攻防战略 / 三十年战争史 三本共 33 份补丁文件，error=0 / warn=0。

**用法**：`python scripts/check_ledger.py <WORK目录> --strict [--verbose]`（assemble 在 `apply_corrections` 之前自动调用，PDF/EPUB 两路径对称）。

### 6.7 陈述来源分级（四级标签 · A/B/C/D）

> **归口铁律（先分清两层，别混）**：
> **书**的可靠性归**知识库的史料五档**（选书/馆藏层判断，须外部参照——作者背景、成书年代、他家史料互证）；
> **句**的来源归属归**本技能**（精读层判断，只靠这本书本身）。
> 本技能**不给整本书打信源等级**——判「这本书可不可靠」所需的外部参照不在精读技能手里，硬判即臆断。

错字校完 ≠ 内容可信：笔记里还得说清楚**哪句话是原文、哪句话是精读者自己的推断**。一条未标注的推断被后人当原文引用，危害与假引文同级。故对 `notes/*.md`（含汇编后的 `01_章节详解.md`）的每条**非原文层**陈述强制标注：

| 标签 | 含义 | 判据 |
|---|---|---|
| `〔A 原意〕` | 作者原意 / 原文直引 | 可在底本逐字回查到 |
| `〔B 事实〕` | 原文载明的事实或数据 | 转述而非直引，但可回查到出处 |
| `〔C 推断〕` | **精读者（AI）的合理推断** | 原文无直接依据，靠上下文/常识推出 |
| `〔D 未验证〕` | 不可验证 / 待核 | 联网与底本都查不到出处 |

**负向标注原则（精简优先）**：A/B 属「原文层」，是笔记的**默认层，不强制逐条标**；**只有 C/D 这类非原文层陈述必须标**。全篇逐句打标签既无必要也不可读。

**易错点**：原文**作者自己**使用「可能 / 大约 / 恐」等词（如「此事可能出于权宜」），那是作者原意，按 `〔A 原意〕` 处理，**不得**判为精读者推断——扫描工具已对引号整句与引用块跳过。

**工具**：`python scripts/scan_source_tags.py --work <work> [--out <交付目录>] [--strict]`
扫 `work/notes/` 统计四类标签处数，并抓出**「含推断词却无 C/D 标签」**的行（疑似推断未标），报告落 `work/source_tag_report.md`。**报告六节**：标签统计 / 分文件明细 / 疑似推断未标 / 空话套话 / 空动词句 / 引用红线（后两节见 §6.9 与 §0 的引用红线；第六节给出超长单条清单与引文总量占 03 的比例，需 `--out` 才有分母）。`--strict` 时存在疑似未标即退出 1，可作交付前自检。默认**非阻断**（报告项）。

### 6.8 引文自动回查（04_check_citations.py --auto）

引文逐字率是报告项（不进退出码），落点是 00 的成书过程一节；`04_check_citations.py` 是它的工具，**与两路径 assemble 的「引文逐字率」字段同源同函数**（`_common.citation_verbatim_*`）。

`python scripts/04_check_citations.py --auto --work <work> [--raw <fulltext_raw.txt>] [--clean <03>] [--strict]`

**默认 = C 口径：只核「关键原句摘录」小节。** 核什么取决于「笔记里哪句话在声称自己是原书原话」——只有这一小节。引号在正文里还有大量别的用途（强调、术语、反讽、译者按、精读者自造框架名），拿引号当引文清单会把它们一并拉进来核。两本真书实测：全篇引号口径 68% / 74.8%，C 口径 **92.9% / 91.8%**，且未命中项能逐条归因。**两口径数字不可互比**（对象不同，不是同一指标）。

- **抽取**：`**关键原句摘录**：` 小节下的 `>` 引用块，逐条剥出处锚（`（原书页码 N）` / `（phys N）` / `（SEC idx=N）` / `（前言，book=None／phys=4）`）与外层引号。
- **归一化**：去锚块、去 `〔…〕` 元数据（留痕 / 校记 / 存疑——`〔校记：疑「蚁」当为「鱼」〕` 这类精读注不是正文）、去分节号、去全部标点空白。
- **切片**：按省略号（`……` / `…` / `...`）切段，每段 ≥4 字且须逐字命中——容忍节选，不放过虚构。
- **数字容错只在一侧**：03 带页码全文会把页码卷进句内（`并封340为忠王`），故「笔记不含数字、去数字后能在 03 命中」判命中并注明；**反向不容忍**（笔记自己的年份与底本不一致属实质差异，照判未命中）。
- **四类判定**（不是四档宽严，而是四种不同的事实）：
  | 类别 | 含义 | 该怎么处置 |
  |---|---|---|
  | ✅ 03 逐字 | 全部片段在 03 干净正文逐字命中 | 无需动作 |
  | ⚠️ 仅 raw | 03 未命中、原始底本命中：03 与底本此处不同，方向未知 | 对照 04 登记：台账已纠正→同步笔记；03 改坏→修 03 |
  | ⚠️ 03 疑似残留 | 两源都不中，但与 03 某处只差 ≤3 字且高度相似 | 人核：笔记对→补改 03 并在 04 §四 留痕；03 对→改笔记 |
  | ❌ 均无 | 对齐不上：改写 / 加注 / 编造 | 人核；报告会标出「剥圆括号注后逐字命中」以便区分加注与编造 |
- **疑似残留是提示，不是判决**：判定用「净差异 ≤3 字 且（相似度 ≥0.88 或差异占比 ≤1/7）」，短引文差一字也能抓到，长句改写则被净差字数挡住。报出时同时给 03 原文对照，不自动定罪。
- **产出**：`work/citation_verbatim_report.md`（或 `--out`），四栏逐条列出处行号、笔记原文、相似度、03 对照；另设**第五节·异体字差归因**（v2.7.3）。
- **异体字差归因（不是第五档匹配）**：未命中项另做一次异体归一复比（`_common.CITATION_VARIANT_MAP`，初值为实测 6 对 `爲/為`、`旣/既`、`衆/眾`、`鎭/鎮`、`内/內`、`説/說`；可扩展，加新字族须有实测引文样本），折合后逐字命中的在第五节列出差异字对。**不计入四类与逐字率、不写回 03、不生成替换型补丁**——「逐字」必须继续按底本原形判，做成第三档匹配会让该指标失去先验有效性；底本原形一律保留，是否把笔记改成底本字形由人核决定。
- **无对象时明写「未执行」**：全部笔记都没有该小节时报「未执行，无对象可查，不代表通过」，**不写 0%**——0% 会被读成「有对象且全错」。
- **`--all-quotes`（旧口径）**：扫全篇引号句，三档判定（精确 / 标点差异 / `[未能验证]`）。只用于「文中所有引号是否可溯源」这类专项排查，不用于交付报告。
- **`--strict`**：C 口径下存在「03 疑似残留」即退出 1；`--all-quotes` 下存在 `[未能验证]` 即退出 1。
- **两路径通用**：自动模式不依赖锚（对底本做归一化子串匹配），PDF / EPUB 均可用；手工模式仍按页核对、仅限 PDF 锚格式。

---

### 6.9 三项量化核查（闸之外，都只报告）

闸A 测「读得通吗」、闸B 测「账对得上吗」、闸C 测「主张有据吗」。**没有一项测「有没有漏」和「前后自相矛盾」**——01 少写一整节、某章数字前后打架，前三道闸全绿，因为它们都不问这两件事。故另设三项量化核查，全部只报告、不进退出码。

#### 6.9.1 数字一致性（`check_numbers.py`）

`python scripts/check_numbers.py --out <交付目录> [--threshold …]` / `--root <父目录> --summary <汇总.md>`

军史最容易被抓错的就是兵力、里程、编制数：甲章说三万、乙章说五万，各章分开读看不出来，一旦引到讲稿里就是硬伤。

- **口径**：只处理**带明确单位**的数字（人/骑/里/军/师/旅/团/门/艘…），裸数字不猜；**中文数字必须处理**——实测《三国军事地理》「X万」中文写法 44 处、阿拉伯仅 7 处，只认 `\d+` 会把整本书的兵力数漏掉（同一脚本：该书 15 处 vs 军事工程类书 742 处）。中文数字与阿拉伯按数值归一后比较，「三万」≡「30000」。
- **分组键是（实体, 单位）不是（实体, 类别）**：「18 门」与「4 艘」同属装备却不同量纲，混在一组必是假冲突。
- **区间不判冲突**：夹在两数之间的连接词落在 `到/至/~/—/-/或` 里，说明原文自己给的是上下限（「八万到十万之间」），不是矛盾。
- **分布列判优先级**：同一页上同一实体出现多个数，绝大多数是同一句里的**并列分项**（「炮兵 1300 人，步兵 600 人」），不是前后矛盾；**真矛盾通常跨页甚至跨章**。故按「跨页优先」排序。
- **归属列标 ⚠️ 者**：实体取到的是形状词/虚词/单位词/方位词（「长方形」「面积约」「公里」「县西北」），大致可判为抽取误，已排表尾。归属用「数字前 12 字里最长的实体串」，是启发式——每条都附原文片段，可当场判断。
- **面积不混进兵力**：片段带平方/立方/米/尺/丈/亩等尺寸词的，从「兵力」改判「面积/尺寸」。
- **处置三选一**：① 书错 → 走补丁改 03 并留痕；② 口径不同（在编/实有、投入/总数）→ 在 01/02 注明，不改书；③ 抽取误（实体归属判错）→ 本条忽略。裁定写进 04 §四 4.4。

#### 6.9.2 覆盖问答题（`probe_coverage.py`）

`python scripts/probe_coverage.py --out <交付目录> [--per-chap 5] [--threshold 0.5] [--checklist]`

- **出题是机械挖空，不是人出题**：题干取 03 原句，答案即被挖掉的那一段，脚本不知道答案合不合理，只保证「底本原句里写着」——这是防「出题人自带答案」的唯一办法。
- **考什么由统计量定，怎么问由原句定**：核心对象取**跨页出现 ≥3 页**且具专名形态（姓氏 / 地名后缀 / 非抽象尾）的串——真专名在多页反复出现，动宾短语只活在它那一句里，跨页数必然是 1。另出「何时」（本章最晚年份）与「多少」（本章最大带单位数值）各一题。
- **判分是字符串比对，不是语义理解**：数量比数值、专名比子串（含专名库异名，01 写「曹公」也算答出「曹操」）。**本表测的是关键事实在 01 里的可检索覆盖，不是「换个人读 01 能不能答出来」**——覆盖为零的读者一定答不出，覆盖不等于已掌握。
- **双线判定**：绝对线（`--threshold`，默认 0.5）+ 相对线（本书各章中位数 −15pp）。只设绝对线不公平：整本都写得粗时每章都能「达标」，都写得细时稍薄的一章被误判。两条都不过才判「须返工」。
- **阈值取 0.5 的实测依据**：全库已交付件跑下来，汉文书的各章中位数约在 50%（军史 1–4 卷 62/100/75/80%，军事工程 65%，三国军事地理 52%）。**80% 这个数没有实测支持**，用它会让绝大多数合格件判红；0.5 是「低于此即明显偏薄」的分界。
- **不适用情形如实标明，不当达标**：正文汉字占比 <30% 的章（英文书）判「非中文·不适用」——题面抽取依赖汉字切分，另需分词路径；可出题材料不足的章判「跳过」；章号重复（`## 2.` 出现两次）单列告警，那是 01 违反「`## N.` 须全局篇序」的铁律，先改编号再看覆盖率。
- **EPUB 件**：章范围取 01 的 `SEC idx=N` 锚；01 无锚时回退 00 的「篇↔SEC」对照表，区间按相邻起点推。

#### 6.9.3 OCR 页级置信度（`01a_ocr.py`）

原先置信度只用于「低于 `--min-score` 就丢行」，丢完即弃——整本书哪里扫得糊、哪里该优先回看原图，事后无从查起，只能在 04 里翻错字。

- 逐页记识别行数、均分、最低分，落 `work/ocr_page_scores*.tsv`（全量，不删页，下游可再筛）。
- 均分低于 `--low-score-warn`（默认 0.90）的页进 `work/ocr_lowscore_pages*.md`，**派工 brief 自动注入**，让精读组先去这几页核对原图，不必全书逐页平均用力。
- 均分低不等于该页必有错，但错字密度显著更高；净空页 / 纯图页 / 走 `--resume` 缓存的页无分数，如实留空不补 0。

---

#### 6.9.4 全书论证骨架（`_argue.build_skeleton_section`）

02 的第 2 节。这一节是**半自动**的——自动层给底数，骨架本体由人写。**明确划清这条界线，是本节唯一的设计要点**。

**为什么脚本只做一半**：Q9 的原意是「核心命题 → 分论点 → 承担章节 → 证据类型」的论证层级。其中「核心命题是什么」「作者在跟谁争论」是语义判断。Q6 的实践已经把这条路堵死了三次——① 实体集合交集在合成书上聚出 0 簇；② 子串互检 + DF 滤泛词把「诸葛亮断陇道」与「尚书台设立」并成一簇（只因共享「诸葛亮」）；③ 改并查集后《毛泽东文稿·第15册》888 条论点被测成 672 条巨簇（A~B、B~C 则 A~C 同簇的**链式传染**）。结论：**脚本做不出论证层级，硬做只会产出看着成套、实则无意义的表**。

**自动层（可机制化）**：
- **主张密度**：每章主张条数 / 千字。标 ◀ 的章条数不到全书中位数一半——**可能是这章本来以叙述为主，也可能是整章没抽出主张**。两种情况处置完全不同，故本表只点出来、不下结论。
- **主题 × 章节覆盖矩阵**：只列跨 ≥2 章的字面主题，按承担章数排序。这是**筛子不是结论**——跨章多的词往往是人物名或地名（凡讲某事必提到某人），真正的主线要人在骨架里认定。

**人写层（`work/argument_skeleton.md`）**：首次 assemble 自动生成，按章列出「抽出 N 条主张，前 3 条是……」。给人上下文而不是空白页。填三件：核心命题一句话 / 每条分论点的承担章节与证据类型 / 与谁争论（书中无论敌的写「未见明确论敌」，**不要编**）。

**三态如实标注（「不留半拉工程」的落点）**：

| 态 | 02 里的表现 |
|---|---|
| 无主张 | 不出此节（不造假骨架） |
| 模板在、仍是占位 | 出底数 + 矩阵，**显式写「本节尚未填写」**，并说明「不是本书没有主线，是还没人把它读出来」 |
| 已填 | 底数 + 矩阵 + 人写正文（标题降两级嵌入，防与 02 节号撞车） |

判「已填」的规矩：**任意一处正文占位残留即整体判未填**，防「填一半当完成」；引用行（`> `）与 HTML 注释里的占位字样不计——否则模板自己的说明就会卡住判定。

---

### 6.10 图表与征引文献清单（00 第七节）

`python scripts/10_inventory.py --work <work> --out <交付目录>`（assemble 内部自动调用；本命令用于单独重抽或查看全量版）

03 里表格上万行、图引用上万处、数十本书带「引用书目」节，全埋在正文里。写讲稿要查「某战役的兵力表在第几页」「这本书引了哪些一手史料」，翻正文找不动——而这两样恰恰是精读产物里最像**检索工具**的东西。读者要的不是又一次叙述，是索引。

**三张清单，各带页锚**：

| 清单 | 抽什么 | 每行带什么 |
|---|---|---|
| 表 | 连续管道行（有 `\|---\|` 分隔线才认表头）+ HTML `<table>` | 页（phys/原书页）、行×列、表头首几格、表题 |
| 图 | `<img src>` 与 Markdown `![]()` 两种写法 | 页、文件路径、题注 / 邻近文本 |
| 征引文献 | 「参考文献 / 引用书目 / 引用文献 / Bibliography」等标题下的条目 | 书名、作者、出版、年份；解析不出即留整行原文 |

中文条目认**两种起法**：`《书名》，作者，出版` 与 `作者：《书名》，出版`（后者实测于《孙子兵法》「李零：《兵以诈立》，中华书局2006年版」，旧写法漏收）。两种都不是硬要求——古籍书目只有「（唐）姚思廉：《陈书》」、脚注体例只有「…pp.226-259」，这些照样算条目。

**四条边界（是设计的取舍，不是留待优化的缺口）**：

1. **只做抽取，不做判定**。表重建得好不好、书目条目齐不齐，归人核。**猜错的清单比没有清单更坏**——它会被当成书的内容直接引用。
2. **书目解析失败不猜**：认不出作者/出版就留空并保留整行原文，空列不代表原书缺项。中文书目常按拼音分组（`## B`、`## C`），这些**节内小标题不是书目节结束标志**——按「同级标题即结束」划区间，第一节之后的条目会全部丢失（实测《东晋南朝侨州郡县与侨流人口研究》217 条书目全在字母组里）。**正文误入的边界只定在「长句」**：无引用证据（出版项／年份／页码／著编译校）**且**超 55 字**且**带句末标点，三者同时成立才不收。收窄到这个程度是实测逼出来的——初版按「无出版项即不算条目」一刀切，393 本里误杀 374 行，其中大半是真条目（《中国历史地貌与古地图研究》整个引用书目都是「（朝代）作者：《书名》」）。**漏收比误收更难发现，故宁可短句全留**。
3. **形态可疑标出来但不判错**：「⚠️无表头线」= 缺 `|---|` 分隔行，可能不是表而是竖排文本被拉平；「⚠️疑似错列」= 列 ≥8、行 ≤4 且表头单元格超长，多半是合并单元格／竖排被 OCR 拉平成管道表。两者都只报形态事实，**引用前回原图核对**。
4. **三态如实**：三类都抽到 0 时写「未识别到」，**不写「本书没有」**——古籍确实可能没有，但也可能是图没嵌进 03，两者处置完全不同。

**时效**：清单一律从**交付目录的 03** 抽，抽完把 03 的 sha256 记进 `work/inventory.json`。assemble 每次都现算（与本次 03 恒同步）；若在 assemble 之外手改过 03，旧清单的指纹就对不上，00 第七节会加一句「页号可能失准，重跑 `10_inventory.py`」——**不静默沿用旧页号**。

**显示上限**：00 里表最多 120 个、图最多 80 幅（超出给按页分布摘要）、书目最多 600 条；`work/inventory.md` 是全量版，重抽即得。

**回归**：`scripts/test_inventory.py`（11 例：表抽取 / 双标记 / HTML 表头 / 两种图写法 / 拼音分组书目 / 作者冒号式与长句边界 / 英文条目纯度 / 空结果三态 / 竖线转义 / 转义竖线不虚增列 / 现算与过期）。

---

## 7 多卷合订本处理

> **触发条件**：输入的是一本合并 PDF（各卷/册合订），且 `fulltext_struct.txt` 的 phys 页数 > 3000（默认阈值）。
> **全文见 `references/multi-volume.md`**：马克思混合模型 / 边界检测三级（显式 spec → book= 印页重置 → 语义标题）/ 切片与非破坏 / 下游流程与实拆验证。

**要点**：

- 已分卷的 PDF 不走本流程：直接按单本跑、各自独立目录。
- 默认 `--dry-run` 只预览；边界优先靠 book= 印页重置自动判定，连续编码书才用 `--title-pattern`（须 `--apply --confirm`）。
- 每卷按单书流水线出完整五件（00–04）；整套另合成一份总 00（整套合成器仍待建，当前手工）。

---

## 维护边界（改动本技能后必做）

本技能属共享技能库（用户级 junction 真相源，随 OneDrive 同步）。改动本技能任何文件后，按 `_meta/技能维护纲要.md` 执行；本技能另守两条：

**版本双轨（脚本头 v1.x ≠ 技能版本）**：脚本注释 / docstring 里的 v1.x（如「v1.16.2 修复」「v1.28.0 新增」）是**内部沿革标记**，记录该处改动发生于哪次维护，不是脚本版本号。技能版本只守两处——本文件 frontmatter 的 `version` 与 `_meta/SKILLS_REGISTRY.json` 的 `version`；升版本只改这两处，脚本头历史标记不动（改写历史标记只产生大量无意义 diff，且丢失改动时间线）。`_common.py` / `_fig_common.py` 头部分别注有同款说明，代码读者不依赖本节也能看到。

**写文件铁律**：一律 `encoding="utf-8", newline="\n"`，交付件走 `_common.safe_write`（§6.0）。
