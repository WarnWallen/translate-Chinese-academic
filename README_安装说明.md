# 学术书翻译流水线 Agent（导出包）

> 用于把英文学术书（正文、表格书、脚注、词汇表键位、原书页码）翻译成简体中文并合成 Word
> 的 opencode 技能 + 子代理定义。本包已剔除 OCR API 密钥（.token）。

## 目录结构

```
学术书翻译流水线-agent/
├── skills/academic-book-translator/     ← 技能（装到 ~/.config/opencode/skills/）
│   ├── SKILL.md                          （流程总览、表格书快速通道、脚本用法）
│   └── scripts/
│       ├── ocr_api.py                    PaddleOCR-VL API 逐页 OCR（退避重试，缓存 md+layout）
│       ├── api_assemble.py               正文页按页组装（自动插页锚点，散文书用）
│       ├── assemble_table_book.py        ★表格书源文组装器（样板探测+批量+页底注重建+自检）
│       ├── verify_glossary.py            词汇表键位核对（报告→待核→--apply）
│       ├── check_anchors.py              全书锚点/一致性/DOCX 回归
│       ├── md2docx.py                    译文 MD → Word（页边码=浮动文本框）
│       ├── gen_glossary_json.py          术语表 MD → glossary.json
│       └── capture_figure_pages.py       插图/版式页候选整页截图
├── agents/                               ← 子代理（装到 ~/.config/opencode/agents/）
│   ├── assembler.md                      ★表格书 OCR 源文组装（调试不出子代理上下文）
│   ├── translator.md                     单章翻译（上标/锚点/尾注规范）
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

## 快速验证（无 OCR 密钥也可跑）

```
python skills/academic-book-translator/scripts/assemble_table_book.py --pdf 任意含文本层PDF.pdf --pages 0-1 --probe --api 任意缓存目录
python skills/academic-book-translator/scripts/check_anchors.py --dir 译文
```

## 本次实战沉淀的核心经验（表格书）

- 样板先行：先 OCR 1–2 页出体例卡（页偏移/栏 x0/上标方案），未定体例不批量 OCR；
- 组装下放：结构重建的试错全部在 assembler 子代理内循环，主模型只看最终报告；
- 双栏页底注：左/右栏分别 OCR（裁剪缓存），marker-attach + 跨页 carryover 合并；
- 上标真值：API 的 `$ ^{n} $` 为准，文本层只做结构（y 带片段合并、x0 聚类分栏）；
- 页底注归位：译文注释按"上标所在页"分块（第 k 次出现的同号上标 ↔ 第 k 条同号注，
  兼容原书分节重编的重号）。

## 待改进清单（讨论议题）

1. 全局版 `md2docx.py` 尚无管道表渲染——本次在 `examples/scripts/md2docx_qk.py`
   里加了（Word 真表格 + 页底注分隔线），建议合并回技能全局版；
2. `check_anchors.py` 页码偏移写死 `idx+19`、章页范围表为元代思想史专用 → 参数化；
3. `ocr_api.py` 里 `_LEGACY_PDF` 指向某本具体书 → 应删除；
4. `assemble_table_book.py` 对非五栏分表/散文混合页仍需手工组装
   （`--skip-pages` + 体例卡人工补写）→ 可做 per-page 覆盖配置；
5. translator 子代理读 API 缓存 JSON 较占上下文 → 可预抽取"专名对照表"替代全量 JSON；
6. 页底注目前是"每页注块"而非 Word 原生脚注（后者可自动排页脚，但会丢失原书编号）——
   是否值得做自定义编号映射值得讨论。
