---
name: academic-book-translator
description: 英文学术书（含脚注、词汇表键位、原书页码）翻译成中文并合成 Word 的完整流水线。Use when 用户要翻译学术书籍/论文集、做 OCR、核对词汇表字母键位、合成带页边原书页码的 Word，或运行 verify_glossary/check_anchors/md2docx/ocr_api。
---

# 学术书翻译流水线（全局版）

适用于任意项目。脚本在本技能目录 `scripts/` 下；
约定手册模板见 `scripts/_conventions.md`（新项目请把"项目约定"一段写入项目根的 `work/README_约定.md`）。

## 流程总览

```
原书 PDF（放在项目根目录）
  ├─ 1) scripts/ocr_api.py          逐页 OCR（正文页、词汇表左右栏裁剪；自动归一上标、单存脚注块）
  ├─ 2) scripts/api_assemble.py     按页组装正文（自动插入 <!-- p.N --> 锚点）；
  │    scripts/assemble_footnotes.py 脚注书改用此脚本（文本层真值表驱动，见下）
  ├─ 3) scripts/split_chapter.py    长章按锚点切块（子代理安全阈值内）
  ├─ 4) 翻译：每块一个 translator 子代理并行（注入术语表 + 约定）
  ├─ 5) scripts/merge_chunks.py     合并分块译文 + 锚点/注释验收
  ├─ 6) scripts/verify_glossary.py  词汇表键位自动核对（报告→待核→--apply）
  ├─ 7) scripts/check_anchors.py    全书锚点/一致性/DOCX 回归
  └─ 8) scripts/md2docx.py          合成 Word（全本+分章；页边码=浮动文本框）
```

## 表格类书目快速通道（编年表/附录大表等）

表格书（主体是表格、脚注编号制而非字母词汇表）不用上面的正文流水线，
按下面规则走**样板先行 + 组装下放**，避免主模型在结构调试上烧 token：

1. **样板先行（≤5 分钟）**：先 OCR 1–2 页（整页 300dpi），跑
   `python scripts/assemble_table_book.py --pdf 书.pdf --pages 0-1 --probe --api <api> --out work/src`
   生成体例卡（页偏移/表头底/表底/栏 x0 聚类/上标方案）。主模型只核实体例卡
   （栏数、offset、脚注方案），当场定案，禁止未定体例就批量 OCR。
2. **OCR 一次到位**：整页 300dpi + 页底左右栏裁剪（供脚注补缺，`--tag _BL/_BR`、
   裁剪 y0 默认 520pt），一轮提交，不再补轮。
3. **组装下放**：把组装迭代整体交给 **assembler** 子代理
   （`.opencode/agents/assembler.md`）——跑 batch、修问题清单、循环自检到通过；
   主模型触点只有一次：看最终报告并抽查 1–2 页。
4. **手改限额**：主模型手改 ≤3 处/文件；其余全部进问题清单交翻译/校对子代理。
5. **页底注**：译文里注释按"上标所在页"分块（页锚点之间，`---` 分隔线之后），
   用 `scripts/move_notes.py` 这类脚本自动归位（上标第 k 次出现 ↔ 同号注第 k 条，
   支持原书分节重编的重号）；Word 里渲染为页底注块。
6. **交付**：`md2docx.py` 支持管道表渲染（项目工作副本或技能脚本皆可）。

批量组装用法：
```bash
python scripts/assemble_table_book.py --pdf 书.pdf --pages 0-30 --offset 627 \
    --api work/api_qk --out work/src --chunks 0-4,5-15,16-27 \
    [--note-marker mark|leadnum] [--skip-pages 28-30]
```
输出 `work/src/chunk*.md` + `issues.md`（行数不一致/列错位清单）+ `selfcheck.md`。

所有脚本默认以**当前工作目录**为项目根：
- 译文放在 `<项目>/译文/*.md`；OCR 缓存放在 `<项目>/work/api/<章>/`；
- 原书 PDF 放在项目根（或对 ocr_api/check_anchors 用 `--pdf` 指定）。

## 通用约定（任何项目都适用）

- 原书印刷页 = OCR 缓存 0 基页号 + 19（即 printed = 0idx − 19）——每本书的偏移
  可能不同，先抽 2–3 页用页眉页码核对一次；
- 译文锚点 `<!-- p.N -->` 写原书印刷页；前言用罗马数字；
- 词汇表双栏阅读顺序：左栏→右栏→下一页；字母序 a–z, aa–az, ba–bz…；
- 键位核对三原则：**正文上标是真值 → 词汇表栏补缺 → 尾注交叉验证**；
  严禁按出现顺序自行编号（会系统性错位）；
- 译文：简体中文，专名还原中文+首次标原书转写；词汇表/索引原文照录（繁体）；
- OCR 左右栏裁剪 x0 都 ≤200，自动后缀会撞名，**必须用 `--tag _L`/`--tag _R`**。

## 脚本用法

### OCR（带退避重试）
```bash
python "<技能目录>/scripts/ocr_api.py" --pages 392-393 --out work/api_chX \
    --dpi 300 --crop 15,40,180,600 --tag _L
python "<技能目录>/scripts/ocr_api.py" --pages 392-393 --out work/api_chX \
    --dpi 300 --crop 185,40,375,600 --tag _R
```
（页幅若非 376×607pt，先量一下再定裁剪坐标。）

### 脚注重建组装（脚注书用）
```bash
# 印刷页 = 0基页号 - offset（必填，先抽2-3页核对）；--roman-front 指定罗马页数
python "<技能目录>/scripts/assemble_footnotes.py" --pdf 书.pdf --api work/api_ch3 \
    --pages 95-122 --offset 22 --roman-front 22 --out work/src/第3章_src.md
# 报告"缺号注释/真值注未找到文本"时，对相关页重扫页底补扫缓存后补入：
python "<技能目录>/scripts/ocr_api.py" --pages 128,152 --out work/api_fnb \
    --dpi 300 --crop 0,350,432,616 --tag _B
python "<技能目录>/scripts/assemble_footnotes.py" ... --api-aux work/api_fnb
```
- 原理：脚注注号在文本层为 ≤6.5pt 小字（正文上标为 7pt），可精确提取每页真值注号；
  PaddleOCR-VL 的 markdown 输出会吞掉脚注块，但 layout 的 parsing_res_list 有留存。
- 分配规则：带标记片段按号入位 → 无标记片段按页首真值号/前页尾注归位 → 缺号时
  真值锚定拆分粘连（"…did. 78 Hope…"）→ 仍缺则报"缺号注释"供人工处置。

### 分块翻译（长章必用）
```bash
# 1) 切块：每块 ≤ 约 11KB 源文（translator 子代理大任务会静默失败，实测安全阈值）
python "<技能目录>/scripts/split_chapter.py" --src work/src/第3章_src.md --out work/chunks/ch3
# 2) 逐块并行派 translator 子代理（读 manifest 取块文件与注范围）
# 3) 合并 + 验收：
python "<技能目录>/scripts/merge_chunks.py" --parts 块1.md,块2.md,块3.md \
    --out 译文/第3章.md --expect-anchors 28 --expect-notes 122
```

### 词汇表键位核对
```bash
python "<技能目录>/scripts/verify_glossary.py" --md 译文/第7章.md \
    --gloss work/api_chX --pages 392-393 \
    --report work/verify/07_report.md --remap work/verify/07_remap.json
# 处理完待核清单后（只改高置信度）：
python "<技能目录>/scripts/verify_glossary.py" ... --apply
```

### 交付前回归
```bash
python "<技能目录>/scripts/check_anchors.py" [--docx 中译本.docx] [--pdf 原书.pdf]
```
- 内置各章页数范围表只对《元代思想》的书名生效；其他项目的 MD 只做
  "锚点存在+递增+上标⊆词汇表"检查（范围表可自行在脚本 CHAPTER_PAGES 中登记）。

### 合成 Word
```bash
python "<技能目录>/scripts/md2docx.py" [--dir 译文] [--title 书名] [--subtitle 副题]
```
输出：全本 `<cwd>/中译本.docx` + 分章 `<cwd>/译文_分章Word/*.docx`；
页边码为锚定断点行的灰色浮动文本框，不打断正文。

### 术语表
```bash
python "<技能目录>/scripts/gen_glossary_json.py" [--md 术语表.md] [--out glossary.json]
```
生成 `[{"src","dst","info"}]` 格式，供翻译引擎（如 LinguaGacha）或子代理注入。

### 插图/版式页处理（笨办法：整页截图交用户手动裁图）
OCR 时 `ocr_api.py` 已顺带保存版面块（layout 字段，仅新缓存有）。OCR 全部完成后：
```bash
python "<技能目录>/scripts/capture_figure_pages.py" --mode auto --dry-run  # 先看候选
python "<技能目录>/scripts/capture_figure_pages.py" --mode auto            # 渲染整页截图
```
- **auto**：挑字数 < 全书每页字数**中位数×0.5** 的页（高召回低精度，噪声多时 `--ratio` 调小）；
- **layout**：新书（缓存有 layout 字段）挑含 image 块的页，排除整页背景/页眉页脚；
- **blank --min-len N**：固定阈值，专找整页无字页；
- 输出 `work/figure_pages/p{0基}_printed{N}.png` + 清单 `figure_pages.md`；
  纯本地渲染（300dpi），用户在该目录手动裁图后自行插入 Word——流程不自动裁切/嵌入。

## 子代理分工

- **assembler**（`.opencode/agents/assembler.md`）：表格类书目 OCR 源文组装（体例卡+批量+自检），
  调试过程不出子代理上下文，只回传结论与问题清单；
- **translator**（`.opencode/agents/translator.md`）：单块翻译，遵守上标/锚点/尾注规范与落盘契约
  （必须写盘并返回路径+锚点数+注释条数；大任务需更小分块时如实报告）；
- **verifier**（`.opencode/agents/verifier.md`）：跑 verify/check，处理待核清单，不润色译文。

## 主模型工作铁律

- **主模型不迭代调试组装**：体例卡/报告核实后，试错循环全部交给 assembler/verifier
  子代理；主模型触点只在验收报告与抽查（1–2 页）。
- **主模型不整章手译**：翻译一律 split_chapter.py 分块 → translator 子代理并行 →
  merge_chunks.py 验收；子代理空跑/超限时应报告"需更小分块"，主模型只处置残余
  （缺号注释、粘连待核等报告条目）。
- **源文单文件 ≤ 45KB**：Read 工具有 50KB 截断；超长章节先切块再读。

## 成本管控

- 项目根建 `进度.md`，分阶段记耗时/费用（勘测/OCR/组装/翻译/校对/合成），
  开工前先读、收工后更新——重跑时据此复用缓存与已译章。
- 翻译两档：初稿用 fast 模型并行跑 translator 子代理（量大便宜）；merge_chunks
  结构校验通过后，每章抽 1–2 块用强模型通读润色；全书抽校导论+结论+每章首尾页。

## 注意事项

- 每章修完键位后跑一次 check_anchors（第 2 项：正文上标⊆词汇表字母）；
- verify 对旧缓存（无字母右栏/行内混排）噪声较多——首选新鲜左右栏裁剪目录；
- 低置信度条目永远只进"待核清单"，`--apply` 不会碰它们；
- check_anchors / api_assemble / md2docx 会自动读 `work/book_config.json`
  （offset、roman_front、章页表、书名）；无配置文件时才回退旧版内置表（可能误报）。
