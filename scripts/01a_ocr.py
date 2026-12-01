#!/usr/bin/env python3
# 01a_ocr.py —— Stage 1：用 RapidOCR 对 PDF 重 OCR，产出法医底本
#
# 适用场景（两种）：
#   1. 原 PDF 无文字层（纯扫描图像）—— 01a_raw.py 的 get_text() 取不到任何字；
#   2. 原 PDF 文字层质量太差（字形混淆成规模，如「載車↔戰車」「問↔間」「讓↔护」），
#      需要换更强引擎重 OCR，从源头根治，而不是在脏文字层上逐条打补丁。
#
# 产出与 01a_raw.py **完全同构**：fulltext_raw.txt（`<<<PAGE phys=N>>>` + 逐页文本）
# 与 page_index.json。下游直接接 `01b_struct.py --from-raw`，流程不变。
#
# ⚠ 抽样跑（带 --start 或 --limit，且范围不等于全书）产出的是
#   fulltext_raw.partial.txt / page_index.partial.json，**不会覆盖**正式底本。
#   事故：2026-10 东方主义用 --start/--limit 试引擎，把 167 页底本覆盖成十几页，
#   下游全链建立在残本上。要正式产出就别带这两个参数。
#
# ── 引擎选择（关键！决定成败，2026-09-23 实测立）────────────────────────────
#   --engine v6（默认，推荐）：det=PP-OCRv5_server + rec=PP-OCRv6_medium
#   --engine v5            ：det=PP-OCRv5_server + rec=PP-OCRv5_server
#   --engine v3            ：rapidocr 自带 PP-OCRv3（旧默认，繁体/长行均差，仅作兜底）
#   --engine v5m           ：全 mobile（快，但长行会被截断，只适合短行/预览）
#
#   三条硬经验（换书同样适用）：
#   ① **检测必须用 server 模型**：mobile 检测对小字漏行（整行丢失，比错字更致命）。
#   ② **识别不能用 mobile**：mobile rec 有输出长度上限，书页行宽 ~30+ 字会被截尾
#      （实例：`無法行動`→`無法動`、`再度易手`→`再度易`）。长行书页一律 server/medium。
#   ③ **检测分辨率不能用默认**：默认 `limit_type=min, limit_side_len=736` 会把整页强缩
#      到 736px，小字整行漏检。必须 `--det-limit-type max --det-limit-side-len >=页面长边`
#      （默认 2000，即"原分辨率检测"，无论是否 --scale 放大）。
#
#   模型自动下载：从 ModelScope 的 RapidAI/RapidOCR 仓库取 ONNX 权重（含内嵌字典），
#   缓存到 --model-dir（默认探测序列 $OCR_MODEL_DIR → 技能目录/models → ~/.cache/ocr_models，
#   详见 default_model_dir()，不硬编码任何本机盘符路径）。
#
# 用法：
#   python 01a_ocr.py <book.pdf> <WORK目录> [--backend auto] [--engine v6] [--workers 6] [--resume]
#                     [--scale 1.0] [--dpi 300] [--det-limit-type max] [--det-limit-side-len 2000]
#                     [--model-dir DIR] [--min-score 0.0] [--start N] [--limit N]
#
# 后端选择（2026-10-25 新增）：`--backend auto|paddle|rapidocr`。
#   auto（默认）：检测到 GPU + paddleocr 可用时走 paddle（PP-OCRv5 server det + PP-OCRv6 medium rec，
#     质量与 rapidocr v6 同级、GPU 更快），否则回退 rapidocr（ONNX，CPU 可用）。
#   paddle：固定 PP-OCRv5 server det + PP-OCRv6 medium rec（det 取 server 保检测质量、rec 取 v6-medium 求效率，
#     跨族实测可混用；2026-10-25 经老陈裁定为效率/质量最优解），需本机 venv 含
#     paddle/paddleocr 且 CUDA 可用——paddle 3.x + oneDNN 在 CPU 上有 PIR 属性转换 bug 会崩，
#     故 CPU 环境务必回退 rapidocr（auto 已自动处理）。
#   rapidocr：沿用下方 --engine 预设（v6 等），CPU/GPU(ort) 皆可。
#
# 依赖：pymupdf、rapidocr-onnxruntime（onnxruntime + opencv + numpy）；
#       paddle 后端另需 paddle/paddleocr（可选，GPU 机器上已装）。
# 说明：优先取页面内嵌图像（原生分辨率，快）；无内嵌图则按 --dpi 渲染。
#       逐页结果缓存于 <WORK>/_ocr_cache/p<phys>.txt，--resume 可断点续跑。
#       多进程并行：每进程独立加载引擎与 PDF，--workers 建议 ≤ CPU 核数/2。

import os, json, argparse, time, hashlib

# ---- 解释器守卫（v1.30.0）：先切到 EBOOK_PY 指定的 venv，再 import 第三方库 ----
# 本脚本的 pymupdf / rapidocr / cv2 / numpy 均为函数内延迟 import，文件头切换即可全覆盖。
# 详见 _interp_guard.py。
from _interp_guard import ensure_interpreter  # noqa: E402
from _work_guard import ensure_work_dir  # noqa: E402

ensure_interpreter()

MODELSCOPE_BASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/"

# 权重 sha256 登记（v2.7.4 基础设施）：
# 空表 = 命中/下载后打印实际 sha256 供人工登记；填表后做严格校验，不匹配即 SystemExit。
EXPECTED_MODEL_SHA256 = {}


def _sha256_of(path):
    """计算文件 sha256（分块读取，支持大权重）。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def _verify_model_hash(name, dst):
    """校验权重 sha256：已登记则严格比对，未登记则打印实际值供人工核对。"""
    if name not in EXPECTED_MODEL_SHA256:
        try:
            print(f"[model] sha256 {name} = {_sha256_of(dst)} （未登记，仅供参考）", flush=True)
        except Exception:
            pass
        return
    actual = _sha256_of(dst)
    if actual != EXPECTED_MODEL_SHA256[name]:
        raise SystemExit(
            f"[model] 校验失败：{name}\n"
            f"        期望 {EXPECTED_MODEL_SHA256[name]}\n"
            f"        实际 {actual}\n"
            f"        权重可能被篡改或版本漂移，请人工核实后更新 EXPECTED_MODEL_SHA256 或重新下载。")
    print(f"[model] sha256 校验通过 {name}", flush=True)


# 引擎预设：名称 -> (det 相对路径|None 表示用自带, rec 相对路径|None)
ENGINES = {
    "v3":  (None, None),                                                    # 自带 PP-OCRv3
    "v5":  ("onnx/PP-OCRv5/det/ch_PP-OCRv5_det_server.onnx",
            "onnx/PP-OCRv5/rec/ch_PP-OCRv5_rec_server.onnx"),
    "v6":  ("onnx/PP-OCRv5/det/ch_PP-OCRv5_det_server.onnx",
            "onnx/PP-OCRv6/rec/PP-OCRv6_rec_medium.onnx"),
    "v5m": ("onnx/PP-OCRv5/det/ch_PP-OCRv5_det_mobile.onnx",
            "onnx/PP-OCRv5/rec/ch_PP-OCRv5_rec_mobile.onnx"),
}


def default_model_dir():
    # P1-11（2026-10-04 审查）：去掉硬编码本机路径兜底，改探测序列。
    # 优先 OCR_MODEL_DIR → 技能目录/models → ~/.cache/ocr_models；都不存在时落到
    # ~/.cache/ocr_models（由 ensure_model 自动下载权重，避免硬编码本机路径泄漏）。
    _sd = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.environ.get("OCR_MODEL_DIR"),
                 os.path.join(os.path.dirname(_sd), "models"),
                 os.path.join(os.path.expanduser("~"), ".cache", "ocr_models")):
        if cand and os.path.isdir(cand):
            return cand
    return os.environ.get("OCR_MODEL_DIR") or os.path.join(os.path.expanduser("~"), ".cache", "ocr_models")


def ensure_model(model_dir, rel):
    """确保模型存在；缺失则从 ModelScope 下载并校验 sha256。返回本地路径。"""
    name = rel.rsplit("/", 1)[-1]
    dst = os.path.join(model_dir, name)
    if os.path.exists(dst) and os.path.getsize(dst) > 1000:
        _verify_model_hash(name, dst)
        return dst
    os.makedirs(model_dir, exist_ok=True)
    url = MODELSCOPE_BASE + rel
    print(f"[model] 下载 {name} ...", flush=True)
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        tmp = dst + ".part"
        with urllib.request.urlopen(req, timeout=180) as r, open(tmp, "wb") as w:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                w.write(chunk)
        os.replace(tmp, dst)
    except Exception as e:
        raise SystemExit(f"[model] 下载失败：{name}（{type(e).__name__}）\n"
                         f"        可手动下载 {url}\n"
                         f"        放到 {model_dir}/ 后重跑，或改用 --engine v3（自带模型，质量较低）。")
    _verify_model_hash(name, dst)
    print(f"[model] OK {name} {os.path.getsize(dst)} bytes", flush=True)
    return dst


def load_page_image(doc, phys, dpi, scale):
    """返回 BGR ndarray：优先内嵌图（原生分辨率），否则渲染；scale 可放大。"""
    import cv2
    import numpy as np
    page = doc[phys - 1]
    arr = None
    imgs = page.get_images(full=True)
    if imgs:
        parea = abs(page.rect.width * page.rect.height) or 1
        best = None
        for im in imgs:
            try:
                info = page.parent.extract_image(im[0])
            except Exception:
                continue
            w, h = info.get("width", 0), info.get("height", 0)
            if w * h > (best[1] if best else 0):
                best = (info, w * h)
        if best and best[1] >= 0.35 * parea * (72.0 / 96.0):
            info = best[0]
            arr = cv2.imdecode(np.frombuffer(info["image"], np.uint8), cv2.IMREAD_COLOR)
    if arr is None:
        pix = page.get_pixmap(dpi=dpi)
        arr = cv2.imdecode(np.frombuffer(pix.tobytes("png"), np.uint8), cv2.IMREAD_COLOR)
    if scale and abs(scale - 1.0) > 1e-6:
        arr = cv2.resize(arr, None, fx=scale, fy=scale,
                         interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    return arr


def make_engine(args):
    from rapidocr_onnxruntime import RapidOCR
    kw = {}
    det_rel, rec_rel = ENGINES[args.engine]
    if det_rel:
        kw["det_model_path"] = ensure_model(args.model_dir, det_rel)
        kw["rec_model_path"] = ensure_model(args.model_dir, rec_rel)
    kw["det_limit_type"] = args.det_limit_type
    kw["det_limit_side_len"] = args.det_limit_side_len
    return RapidOCR(**kw)


# ---- paddle 后端（2026-10-25 新增）：PP-OCRv5 server det + PP-OCRv6 medium rec，GPU ----
# 与 rapidocr 同构产出 fulltext_raw.txt / page_index.json；下游无需改动。
# 默认 det 取 server（检测质量优先）、rec 取 v6-medium（识别效率优先），跨族实测可混用；
# 模型解析走 PADDLE_PDX_CACHE_HOME（默认 ~/.paddlex），或探测技能外 models/paddlex，
# 不硬编码本机盘符；权重需本机已落地（见 PADDLE_PDX_CACHE_HOME 指向目录）。
PADDLE_DET = "PP-OCRv5_server_det"
PADDLE_REC = "PP-OCRv6_medium_rec"


def _paddlex_cache_root():
    cr = os.environ.get("PADDLE_PDX_CACHE_HOME")
    if cr and os.path.isdir(cr):
        return cr
    for cand in (
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "models", "paddlex"),
        os.path.join(os.path.expanduser("~"), ".paddlex"),
    ):
        if os.path.isdir(cand):
            return cand
    return None


def make_engine_paddle(args):
    from paddleocr import PaddleOCR
    import paddle
    root = _paddlex_cache_root()
    if root and not os.environ.get("PADDLE_PDX_CACHE_HOME"):
        os.environ["PADDLE_PDX_CACHE_HOME"] = root  # 让 name-based 解析落到已落地缓存，避免重下
    device = "gpu" if paddle.device.cuda.device_count() > 0 else "cpu"
    if device == "cpu":
        print("[paddle] 警告：未检测到 GPU；paddle 3.x + oneDNN 在 CPU 上推理可能崩溃，"
              "建议改用 --backend rapidocr。", flush=True)
    return PaddleOCR(
        text_detection_model_name=PADDLE_DET,
        text_recognition_model_name=PADDLE_REC,
        use_textline_orientation=False,
        text_det_limit_type="max",
        text_det_limit_side_len=2000,
        device=device,
    )


def _paddle_page(arr, args):
    """paddle 后端单页：返回 (text, dropped, scores)。scores = 入选行的置信度。"""
    out = _G["eng"].predict(arr)
    rec_texts = (out[0].get("rec_texts") or []) if out else []
    rec_scores = (out[0].get("rec_scores") or []) if out else []
    lines, kept, dropped = [], [], 0
    for txt, score in zip(rec_texts, rec_scores):
        txt = (txt or "").strip()
        if not txt:
            continue
        try:
            s = float(score)
        except (TypeError, ValueError):
            s = 1.0
        if s < args.min_score:
            dropped += 1
            continue
        lines.append(txt)
        kept.append(s)
    return "\n".join(lines), dropped, kept


def _resolve_backend():
    """auto：有 paddleocr 且 CUDA 可用 → paddle；否则 rapidocr。"""
    try:
        import importlib.util as _u
        if _u.find_spec("paddleocr") is None:
            return "rapidocr"
        import paddle
        if paddle.device.cuda.device_count() > 0:
            return "paddle"
    except Exception:
        pass
    return "rapidocr"


# 每进程全局（fork/spawn 后重新初始化）
_G = {}


def _init_worker(args):
    import warnings
    warnings.filterwarnings("ignore")
    import pymupdf
    _G["doc"] = pymupdf.open(args.pdf)
    _G["args"] = args
    _G["backend"] = args.backend
    _G["eng"] = make_engine_paddle(args) if args.backend == "paddle" else make_engine(args)


def _do_page(phys):
    """单页 OCR，返回 (phys, text, dropped, n_lines, avg_score, min_score)。

    页级均分是 Q4 的关键产物：原先置信度只用于「低于 min_score 就丢行」，丢完即弃，
    于是整本书哪里扫得糊、哪里该优先回看原图，事后无从查起——只能在 04 里翻错字。
    avg_score / min_score 为 None 表示本页走了缓存或没识别出行，不参与统计。
    """
    args = _G["args"]
    cfp = os.path.join(args.cache, f"p{phys}.txt")
    if args.resume and os.path.exists(cfp):
        return phys, open(cfp, encoding="utf-8").read(), 0, None, None, None
    arr = load_page_image(_G["doc"], phys, args.dpi, args.scale)
    scores = []
    if _G.get("backend") == "paddle":
        text, dropped, scores = _paddle_page(arr, args)
    else:
        res, _el = _G["eng"](arr)
        lines = []
        dropped = 0
        for item in (res or []):
            txt = (item[1] or "").strip()
            if not txt:
                continue
            try:
                score = float(item[2])
            except (IndexError, TypeError, ValueError):
                score = 1.0
            if score < args.min_score:
                dropped += 1
                continue
            lines.append(txt)
            scores.append(score)
        text = "\n".join(lines)
    with open(cfp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    avg = sum(scores) / len(scores) if scores else None
    mn = min(scores) if scores else None
    return phys, text, dropped, len(scores), avg, mn


def _write_quality(work, page_scores, warn, suffix=""):
    """落 OCR 页级置信度台账 + 低分页清单，返回低分页数。

    两份产物分工：
      - `ocr_page_scores{suffix}.tsv`：逐页机器可读台账，全量、不删页（下游可再筛）；
      - `ocr_lowscore_pages{suffix}.md`：**给人看**的低分页清单，派工 brief 直接注入，
        让精读组先去这几页核对原图，而不是全书逐页平均用力。
    """
    if not page_scores:
        return 0
    tsv = os.path.join(work, f"ocr_page_scores{suffix}.tsv")
    with open(tsv, "w", encoding="utf-8", newline="\n") as f:
        f.write("phys\tn_lines\tdropped\tavg_score\tmin_score\tlow\n")
        for p in sorted(page_scores):
            n, avg, mn, d = page_scores[p]
            low = 1 if (avg is not None and avg < warn) else 0
            f.write(f"{p}\t{n if n is not None else ''}\t{d}\t"
                    f"{'' if avg is None else f'{avg:.4f}'}\t"
                    f"{'' if mn is None else f'{mn:.4f}'}\t{low}\n")
    scored = {p: v for p, v in page_scores.items() if v[1] is not None}
    lows = sorted([(v[1], p, v[0], v[2]) for p, v in scored.items() if v[1] < warn])
    md = [f"# OCR 页级置信度（阈值 {warn:.2f}）", "",
          f"> 全书 {len(scored)} 页有置信度数据，其中 **{len(lows)} 页均分低于 {warn:.2f}**。",
          "> 均分低不等于该页必有错，但**错字密度显著更高**：请优先回看这几页原图再定稿，",
          "> 逐页台账见同目录 `ocr_page_scores" + suffix + ".tsv`。",
          "> 说明：净空页/纯图页无识别行，不进统计；走过 --resume 缓存的页也无分数（当时未记录）。", ""]
    if lows:
        md += ["| 序 | phys | 行数 | 均分 | 最低分 |", "|---|---|---|---|---|"]
        for i, (avg, p, n, mn) in enumerate(lows[:40], 1):
            md.append(f"| {i} | {p} | {n} | {avg:.3f} | {mn:.3f} |")
        if len(lows) > 40:
            md.append(f"\n（另有 {len(lows) - 40} 页未列，见 tsv）")
    else:
        md.append("✅ 无低于阈值的页。")
    with open(os.path.join(work, f"ocr_lowscore_pages{suffix}.md"),
              "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")
    return len(lows)


def main():
    ap = argparse.ArgumentParser(description="Stage 1：RapidOCR 重 OCR 产出法医底本")
    ap.add_argument("pdf")
    ap.add_argument("work")
    ap.add_argument("--backend", default="auto", choices=["auto", "paddle", "rapidocr"],
                    help="OCR 后端：auto（默认，有 GPU+paddleocr 走 paddle，否则 rapidocr）/ "
                         "paddle（PP-OCRv5 server det+rec，需 GPU）/ rapidocr（ONNX，CPU/GPU 皆可）")
    ap.add_argument("--engine", default="v6", choices=sorted(ENGINES),
                    help="rapidocr 引擎预设（仅 --backend rapidocr 生效；默认 v6：det v5_server + rec v6_medium，推荐）")
    ap.add_argument("--model-dir", default=None, help="ONNX 模型缓存目录")
    ap.add_argument("--det-limit-type", default="max", choices=["max", "min"],
                    help="检测缩放基准（默认 max：保证不被强缩）")
    ap.add_argument("--det-limit-side-len", type=float, default=2000,
                    help="检测边长上限（默认 2000，≥页面长边即原分辨率检测）")
    ap.add_argument("--scale", type=float, default=1.0, help="图像放大倍数（默认 1.0 原生）")
    ap.add_argument("--dpi", type=int, default=300, help="无内嵌图时的渲染 DPI")
    ap.add_argument("--workers", type=int, default=1, help="并行进程数（默认 1）")
    ap.add_argument("--start", type=int, default=1, help="从第 N 物理页开始")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 页（调试用）")
    ap.add_argument("--resume", action="store_true", help="跳过已缓存页")
    ap.add_argument("--min-score", type=float, default=0.0, help="丢弃置信度低于此值的行")
    ap.add_argument("--low-score-warn", type=float, default=0.90,
                    help="页级均分低于此值即进低分页清单（默认 0.90；只进清单、不丢内容）")
    args = ap.parse_args()

    if args.backend == "auto":
        args.backend = _resolve_backend()
    print(f"[backend] {args.backend}"
          + ("" if args.backend == "rapidocr" else f"（det={PADDLE_DET} rec={PADDLE_REC}）"),
          flush=True)

    import pymupdf
    args.model_dir = args.model_dir or default_model_dir()
    ensure_work_dir(args.work, "01a_ocr")
    args.cache = os.path.join(args.work, "_ocr_cache")
    os.makedirs(args.cache, exist_ok=True)

    doc = pymupdf.open(args.pdf)
    TOTAL = len(doc)
    doc.close()
    end = TOTAL if not args.limit else min(TOTAL, args.start - 1 + args.limit)
    targets = list(range(args.start, end + 1))

    t0 = time.time()
    results = {}
    page_scores = {}
    total_dropped = 0
    if args.workers and args.workers > 1:
        import multiprocessing as mp
        with mp.Pool(args.workers, initializer=_init_worker, initargs=(args,)) as pool:
            done = 0
            for phys, text, d, n, avg, mn in pool.imap_unordered(_do_page, targets, chunksize=1):
                results[phys] = text
                page_scores[phys] = (n, avg, mn, d)
                total_dropped += d
                done += 1
                print(f"[{done}/{len(targets)}] phys={phys} chars={len(text)}", flush=True)
    else:
        _init_worker(args)
        for i, phys in enumerate(targets, 1):
            phys, text, d, n, avg, mn = _do_page(phys)
            results[phys] = text
            page_scores[phys] = (n, avg, mn, d)
            total_dropped += d
            print(f"[{i}/{len(targets)}] phys={phys} chars={len(text)}", flush=True)

    blocks = [f"<<<PAGE phys={p}>>>\n{results[p]}" for p in sorted(results)]
    # 抽样命名判定拆到 _ocr_partial_naming（无解释器守卫，可独立测试）。
    from _ocr_partial_naming import build_output_paths, decide_output_suffix

    # 抽样跑（--start/--limit）写 .partial 文件名，绝不落到正式底本上。
    # 事故：2026-10 东方主义用 --start/--limit 试引擎，把 167 页的法医底本 fulltext_raw.txt
    # 覆盖成十几页抽样结果，下游 01b/02 全链建立在残本上，只能从备份还原。
    # 判据取「本次处理范围 ≠ 全书」，而非只看 --limit：--start 20 不带 limit 同样是抽样。
    suffix = decide_output_suffix(args.start, args.limit, TOTAL)
    out, idx_path = build_output_paths(args.work, args.start, args.limit, TOTAL)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(blocks))
    idx = [{"phys": p, "book": None} for p in sorted(results)]
    with open(idx_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(idx, f, ensure_ascii=False, indent=2)
    print(f"01a_ocr 完成：{len(blocks)} 页 -> {out}"
          f"（backend={args.backend}，{time.time()-t0:.0f}s，原样未剥书眉/页脚）")
    if suffix:
        print(f"⚠ 抽样模式：本次只处理 phys {args.start}–{end}（共 {TOTAL} 页），产出写入 "
              f"*{suffix}.txt/*{suffix}.json，**未覆盖**正式底本 fulltext_raw.txt。"
              f"要用这批结果请显式改名，或去掉 --start/--limit 全书重跑。")
    if args.min_score > 0:
        print(f"⚠ 低分丢弃行数：{total_dropped}（min_score={args.min_score}，这些行未进入底本；"
              f"若占比偏高说明引擎对该页置信度低，建议降低 min_score 或换引擎重跑）")
    n_low = _write_quality(args.work, page_scores, args.low_score_warn, suffix)
    if page_scores:
        print(f"OCR 页级置信度：{len([1 for v in page_scores.values() if v[1] is not None])} 页有分，"
              f"低于 {args.low_score_warn:.2f} 的 {n_low} 页已列 work/ocr_lowscore_pages{suffix}.md"
              f"（派工 brief 会带上这份清单）")


if __name__ == "__main__":
    main()
