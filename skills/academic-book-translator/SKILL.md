---
name: academic-book-translator
description: 英文学术书（含脚注、词汇表键位、原书页码）翻译成中文并合成 Word 的完整流水线。Use when 用户要翻译学术书籍/论文集、做 OCR、核对词汇表字母键位、合成带页边原书页码的 Word，或运行 verify_glossary/check_anchors/md2docx/ocr_api。
---

# 学术书翻译流水线（全局版）

适用于任意项目。脚本在本技能目录 `scripts/` 下；
约定手册模板见 `examples/README_约定_辽代示例.md`（新项目请把"项目约定"一段写入项目根的 `work/README_约定.md`）。

## 流程总览

```
原书 PDF（放在项目根目录）
  ├─ 1) scripts/ocr_api.py          逐页 OCR（正文页、词汇表左右栏裁剪）
  ├─ 2) scripts/api_assemble.py     按页组装正文（自动插入 <!-- p.N --> 锚点）
  ├─ 3) 翻译：每章一个 translator 子代理并行（注入术语表 + 约定）
  ├─ 4) scripts/verify_glossary.py  词汇表键位自动核对（报告→待核→--apply）
  ├─ 5) scripts/check_anchors.py    全书锚点/一致性/DOCX 回归
  └─ 6) scripts/md2docx.py          合成 Word（全本+分章；页边码=浮动文本框）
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
   用 `examples/scripts/move_notes.py` 这类脚本自动归位（上标第 k 次出现 ↔ 同号注第 k 条，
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
- **translator**（`.opencode/agents/translator.md`）：单章翻译，遵守上标/锚点/尾注规范；
- **verifier**（`.opencode/agents/verifier.md`）：跑 verify/check，处理待核清单，不润色译文。

## 注意事项

- 每章修完键位后跑一次 check_anchors（第 2 项：正文上标⊆词汇表字母）；
- verify 对旧缓存（无字母右栏/行内混排）噪声较多——首选新鲜左右栏裁剪目录；
- 低置信度条目永远只进"待核清单"，`--apply` 不会碰它们。
