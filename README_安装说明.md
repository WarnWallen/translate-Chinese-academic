# 学术书翻译流水线 Agent（导出包）

> 用于把英文学术书（正文、表格书、脚注、词汇表键位、原书页码）翻译成简体中文并合成 Word
> 的 opencode 技能 + 子代理定义。本包已剔除 OCR API 密钥（.token）。

## 目录结构

```
学术书翻译流水线-agent/
├── skills/academic-book-translator/     ← 技能（装到 ~/.config/opencode/skills/）
│   ├── SKILL.md                          （流程总览、表格书快速通道、主模型铁律、成本管控）
│   └── scripts/
│       ├── ocr_api.py                    PaddleOCR-VL API 逐页 OCR（退避重试；自动归一上标格式、
│       │                                 单存 footnote 块，缓存 md+layout）
│       ├── api_assemble.py               正文页按页组装（自动插页锚点；表格 HTML 自动转 markdown；
│       │                                 图片转 [图表页] 占位；offset 从 book_config 读）
│       ├── assemble_footnotes.py         ★脚注书组装器：文本层真值表（≤6.5pt 注号）驱动重建
│       │                                 逐页脚注（标记/顺序/粘连拆分三级规则，缺号报告）
│       ├── assemble_table_book.py        ★表格书源文组装器（样板探测+批量+页底注重建+自检）
│       ├── split_chapter.py              长章按页锚点切块（translator 子代理安全阈值内）
│       ├── merge_chunks.py               合并分块译文 + 锚点/注释验收
│       ├── verify_glossary.py            词汇表键位核对（报告→待核→--apply）
│       ├── check_anchors.py              全书锚点/一致性/DOCX 回归（读 work/book_config.json）
│       ├── md2docx.py                    译文 MD → Word（页边码=浮动文本框；插图占位提醒）
│       ├── gen_glossary_json.py          术语表 MD → glossary.json
│       ├── capture_figure_pages.py       插图/版式页候选整页截图
│       └── bookcfg.py                    项目图书常数读取（work/book_config.json）
├── agents/                               ← 子代理（装到 ~/.config/opencode/agents/）
│   ├── assembler.md                      ★表格书 OCR 源文组装（调试不出子代理上下文）
│   ├── translator.md                     单块翻译（上标/锚点/尾注规范 + 落盘契约）
│   └── verifier.md                       校对：跑 verify/check，处理待核清单
└── examples/                             ← 辽代社会史节选实战示例（供讨论参考）
    ├── scripts/
    │   ├── assemble_qk.py                实战组装脚本（assemble_table_book.py 的原型）
    │   ├── md2docx_qk.py                 ★带管道表渲染的 md2docx 工作副本
    │   ├── move_notes.py                 ★页底注归位（上标按页分组→页锚点之间）
    │   └── merge_notes.py                跨分块注释续文合并/术语登记剥离
    ├── README_约定_辽代示例.md           项目约定手册实例
    ├── 术语表_辽代示例.md                 术语表实例（人名/族群/官制/文献缩写）
    └── 术语登记_汇总.md                   翻译子代理新增术语登记示例
```

## 安装

1. 解压后把 `skills/academic-book-translator/` 放到 `~/.config/opencode/skills/`；
2. 把 `agents/*.md` 放到 `~/.config/opencode/agents/`；
3. 自备 OCR 密钥：在 `skills/academic-book-translator/scripts/.token` 写一行
   PaddleOCR-VL（paddleocr.aistudio-app.com）的 bearer token（本包已剔除，勿在讨论中泄露）；
4. 依赖：python + pymupdf / requests / python-docx / lxml / Pillow。

## 项目初始化

每本书在项目根建 `work/book_config.json`（脚本自动读取；不建则部分功能回退旧默认）：

```json
{
  "offset": 22, "roman_front": 22,
  "title": "书名", "subtitle": "副题", "docx": "中译本.docx",
  "chapters": { "00_前言.md": ["vii", "xxii"], "01_导论.md": [1, 8] }
}
```

## 快速验证（无 OCR 密钥也可跑）

```
python skills/academic-book-translator/scripts/assemble_table_book.py --pdf 任意含文本层PDF.pdf --pages 0-1 --probe --api 任意缓存目录
python skills/academic-book-translator/scripts/check_anchors.py --dir 译文
python skills/academic-book-translator/scripts/split_chapter.py --src 某章_src.md --out 分块目录
```

## 实战沉淀的核心经验

### 散文书（《元代思想》576 页、《蒙古帝国女性》360 页）

- **脚注重建**：PaddleOCR-VL 的 markdown 输出会吞脚注块，但 layout 里有留存；
  脚注注号在文本层为 ≤6.5pt 小字（正文上标 7pt）→ 真值表精确提取每页注号，
  标记/顺序/粘连拆分三级分配，缺号明确报告页码+注号。
- **分块翻译**：translator 子代理对超过 ~35KB 的任务会静默空跑（不落盘），
  ≤12KB 正常——长章必须 split_chapter 切块、并行翻译、merge_chunks 验收。
- **落盘契约**：子代理必须写盘并返回"路径+锚点数+注释条数"，主模型据此验收、失败重试。

### 表格书（辽代社会史节选）

- 样板先行：先 OCR 1–2 页出体例卡（页偏移/栏 x0/上标方案），未定体例不批量 OCR；
- 组装下放：结构重建的试错全部在 assembler 子代理内循环，主模型只看最终报告；
- 双栏页底注：左/右栏分别 OCR（裁剪缓存），marker-attach + 跨页 carryover 合并；
- 上标真值：API 的 `$ ^{n} $` 为准，文本层只做结构（y 带片段合并、x0 聚类分栏）；
- 页底注归位：译文注释按"上标所在页"分块（第 k 次出现的同号上标 ↔ 第 k 条同号注，
  兼容原书分节重编的重号）。

## 待改进清单（讨论议题）

1. 全局版 `md2docx.py` 尚无管道表渲染——`examples/scripts/md2docx_qk.py`
   里有（Word 真表格 + 页底注分隔线），建议合并回技能全局版；
2. `assemble_table_book.py` 对非五栏分表/散文混合页仍需手工组装
   （`--skip-pages` + 体例卡人工补写）→ 可做 per-page 覆盖配置；
3. 脚注书残余 ~1–2 条/书的粘连缺失注（如"…did. 78 Hope…"同句粘连）依赖人工处置，
   可考虑加文本层兜底抽取 + 变音修复；
4. 页底注目前是"每页注块"而非 Word 原生脚注（后者可自动排页脚，但会丢失原书编号）——
   是否值得做自定义编号映射值得讨论；
5. 两档翻译（fast 初稿 + 强模型抽校）目前是流程约定，可进一步做成脚本自动抽校。

## 变更记录

- v1：初始导出（表格书通道 + 元代思想史工具链）
- v2：脚注重建固化（assemble_footnotes.py）、分块翻译（split/merge）、
  配置外置（bookcfg + book_config.json）、表格自动转 markdown、
  主模型铁律与成本管控写入 SKILL.md
