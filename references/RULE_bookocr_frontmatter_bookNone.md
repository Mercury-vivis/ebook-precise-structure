# 规则提示 · book_ocr 三件套 ingest 前置页锚

**适用**：`ebook-precise-structure` 技能路径三（`00_ingest_bookocr.py` 接入 `<名>.md` + `_raw.md` + `_版式区块.md` 三件套，无 imgs 的纯文本书）。

## 现象
ingest 按全局众数偏移推导 `book = phys - offset`，对**前置页（封面 / 版权 / 目录）**也套用该式，得到**负值 book**（例：phys1→book=-10 … phys11→book=-1，乃至 book=0）。

## 根因
全局偏移假设「全文每页都有原书印页」。前置页在实体书上无印页（或其印页不适用于内容页体系），套用偏移即失真。

## 正确做法（依库规）
- **前置页（无原书印页）的锚一律写 `book=None`**，不写负值、不写 0。
- 库规出处：本库 `AGENTS.md` 锚体系「无印页处写 `book=None`」。
- 执行点：在 `fulltext_struct.txt` **源头**改（phys1–N 的 `book=负值` → `book=None`），重跑 `pipeline_assemble.py` 自动继承；同步更新 `pagemap_desc` 与 `book_map_log.md` 注明。

## 危害（为何不能留负值）
- 原书印页在语义上不可为负；负值锚会误导引用映射与跨书取页（`anchor_parse.py` 按 book 反查可能落到非法区间）。
- 读者 / 下游脚本见到 `book=-5` 无法还原为合法原书页，丧失溯源意义。

## 判定前置页的稳健办法
- ingest 日志 `book_map_log.md` 已标 `front_matter` 区间（phys1–N）；以该区间为准，而非肉眼看偏移。
- 若底本未显式标 front_matter，用「目录 OCR 自带印页号 + 正文短串反查」确定内容页起始 phys，其前者即为前置页。
