import sys, io, re, os, argparse
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import docx
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import qn

BASE = os.getcwd()
DEFAULT_FILES = None

PG_X = -540000          # 页边码框左缘（相对页边距，EMU）：-0.59 英寸，整体落在左页边内
PG_W = 504000           # 框宽 0.55 英寸
PG_H = 180000           # 框高 0.2 英寸

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"')

def setup_styles(doc):
    style = doc.styles['Normal']
    style.font.name = 'Times New Roman'
    style.font.size = Pt(11)
    style._element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    for name, sz in [('Heading 1', 16), ('Heading 2', 13), ('Heading 3', 12), ('Heading 4', 11)]:
        st = doc.styles[name]
        st.font.name = 'Times New Roman'
        st.font.size = Pt(sz)
        st.font.bold = True
        st.font.color.rgb = RGBColor(0, 0, 0)
        st._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')

def set_ea(run, ea='宋体'):
    r = run._element
    rPr = r.get_or_add_rPr()
    rf = rPr.find(qn('w:rFonts'))
    if rf is None:
        rf = rPr.makeelement(qn('w:rFonts'), {})
        rPr.append(rf)
    rf.set(qn('w:eastAsia'), ea)

def add_runs(par, text):
    pattern = re.compile(r'(\*\*.+?\*\*|\*[^*]+?\*|<sup>[a-z0-9]{1,3}</sup>|\[\^\d+\])')
    pos = 0
    for m in pattern.finditer(text):
        if m.start() > pos:
            r = par.add_run(text[pos:m.start()])
            set_ea(r)
        tok = m.group(0)
        if tok.startswith('**'):
            r = par.add_run(tok[2:-2]); r.bold = True; set_ea(r)
        elif tok.startswith('<sup>'):
            r = par.add_run(tok[6:-7]); r.font.superscript = True; r.font.size = Pt(8); set_ea(r)
        elif tok.startswith('[^'):
            r = par.add_run(tok[2:-1]); r.font.superscript = True; r.font.size = Pt(8); set_ea(r)
        else:
            r = par.add_run(tok[1:-1]); r.italic = True; set_ea(r)
        pos = m.end()
    if pos < len(text):
        r = par.add_run(text[pos:])
        set_ea(r)

def make_pagenum_run(num, doc_id, rel_height):
    xml = f'''<w:r {NS}>
      <w:drawing>
        <wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="{rel_height}" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">
          <wp:simplePos x="0" y="0"/>
          <wp:positionH relativeFrom="margin"><wp:posOffset>{PG_X}</wp:posOffset></wp:positionH>
          <wp:positionV relativeFrom="line"><wp:posOffset>0</wp:posOffset></wp:positionV>
          <wp:extent cx="{PG_W}" cy="{PG_H}"/>
          <wp:effectExtent l="0" t="0" r="0" b="0"/>
          <wp:wrapSquare wrapText="bothSides"/>
          <wp:docPr id="{doc_id}" name="pgmark-{doc_id}"/>
          <wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>
          <a:graphic>
            <a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">
              <wps:wsp>
                <wps:cNvSpPr txBox="1"/>
                <wps:spPr>
                  <a:xfrm><a:off x="0" y="0"/><a:ext cx="{PG_W}" cy="{PG_H}"/></a:xfrm>
                  <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
                  <a:noFill/>
                  <a:ln w="0"><a:noFill/></a:ln>
                </wps:spPr>
                <wps:txbx>
                  <w:txbxContent>
                    <w:p>
                      <w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="right"/></w:pPr>
                      <w:r>
                        <w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/><w:color w:val="7F7F7F"/><w:sz w:val="16"/></w:rPr>
                        <w:t xml:space="preserve">{num}</w:t>
                      </w:r>
                    </w:p>
                  </w:txbxContent>
                </wps:txbx>
                <wps:bodyPr rot="0" vert="horz" wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t" anchorCtr="0"><a:noAutofit/></wps:bodyPr>
              </wps:wsp>
            </a:graphicData>
          </a:graphic>
        </wp:anchor>
      </w:drawing>
    </w:r>'''
    return parse_xml(xml)

def attach_pagenum(par, num, state):
    state['pgid'] += 1
    run_el = make_pagenum_run(num, state['pgid'], 251658240 + state['pgid'])
    par._p.insert(1, run_el)   # 放在 pPr 之后、正文 run 之前，锚定本段首行

def new_par(doc, style=None):
    """创建段落；若上一锚点悬置，则把页边码挂到本段。"""
    par = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    if state_holder['pending'] is not None:
        attach_pagenum(par, state_holder['pending'], state_holder['state'])
        state_holder['pending'] = None
    return par

state_holder = {'pending': None, 'state': None}

ANCHOR_RE = re.compile(r'<!-- p\.([0-9ivxlcdmIVXLCDM]+) -->')
ANCHOR_SPLIT = re.compile(r'(<!-- p\.(?:[0-9ivxlcdmIVXLCDM]+) -->)')

CELL_SPLIT = re.compile(r'(?<!\\)\|')

def parse_table_row(s):
    s = s.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|'):
        s = s[:-1]
    return [c.replace('\\|', '|').strip() for c in CELL_SPLIT.split(s)]

def is_sep_row(s):
    cells = parse_table_row(s)
    return bool(cells) and all(re.fullmatch(r':?-{3,}:?', c.strip()) for c in cells)

def render_table(doc, table_lines):
    rows = [parse_table_row(l) for l in table_lines if not is_sep_row(l)]
    if not rows:
        return
    ncols = max(len(r) for r in rows)
    tbl = doc.add_table(rows=len(rows), cols=ncols)
    tbl.style = doc.styles['Table Grid']
    if state_holder['pending'] is not None:
        attach_pagenum(tbl.cell(0, 0).paragraphs[0], state_holder['pending'], state_holder['state'])
        state_holder['pending'] = None
    for ri, row in enumerate(rows):
        for ci in range(ncols):
            cell = tbl.cell(ri, ci)
            par = cell.paragraphs[0]
            text = row[ci] if ci < len(row) else ''
            add_runs(par, text)
            for run in par.runs:
                run.font.size = Pt(9)
                if ri == 0:
                    run.bold = True
                set_ea(run)
            par.paragraph_format.space_before = Pt(1)
            par.paragraph_format.space_after = Pt(1)
    # 表后空段
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)

def render_markdown(doc, text, state):
    state_holder['state'] = state
    state_holder['pending'] = None
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        s = line.strip()
        if s.startswith('|'):
            block = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                block.append(lines[i].strip())
                i += 1
            render_table(doc, block)
            continue
        if not s:
            i += 1
            continue
        # 行内嵌锚点（断点在一行文字中间）
        if '<!-- p.' in s and not s.startswith('<!-- p.'):
            parts = ANCHOR_SPLIT.split(s)
            for part in parts:
                if not part.strip():
                    continue
                if ANCHOR_RE.fullmatch(part):
                    state_holder['pending'] = ANCHOR_RE.fullmatch(part).group(1)
                elif part.startswith('>'):
                    par = new_par(doc)
                    par.paragraph_format.left_indent = Cm(1)
                    add_runs(par, part[1:].strip())
                else:
                    par = new_par(doc)
                    add_runs(par, part)
            i += 1
            continue
        m = ANCHOR_RE.fullmatch(s)
        if m:
            state_holder['pending'] = m.group(1)
            i += 1
            continue
        if s.startswith('<!--') and s.endswith('-->'):
            i += 1
            continue
        if s.startswith('# '):
            par = new_par(doc)
            par.style = doc.styles['Heading 1']
            add_runs(par, s[2:].strip())
        elif s.startswith('## '):
            par = new_par(doc)
            par.style = doc.styles['Heading 2']
            add_runs(par, s[3:].strip())
        elif s.startswith('### '):
            par = new_par(doc)
            par.style = doc.styles['Heading 3']
            add_runs(par, s[4:].strip())
        elif s.startswith('#### '):
            par = new_par(doc)
            par.style = doc.styles['Heading 4']
            add_runs(par, s[5:].strip())
        elif s.startswith('>'):
            par = new_par(doc)
            par.paragraph_format.left_indent = Cm(1)
            add_runs(par, s[1:].strip())
        elif s.startswith('- '):
            par = new_par(doc, style='List Bullet')
            add_runs(par, s[2:].strip())
        elif re.match(r'^\d+\.\s', s):
            par = new_par(doc, style='List Number')
            add_runs(par, re.sub(r'^\d+\.\s', '', s))
        elif re.match(r'^\[\^\d+\]:', s):
            m2 = re.match(r'^\[\^(\d+)\]:\s?(.*)$', s)
            par = new_par(doc)
            par.paragraph_format.left_indent = Cm(0.75)
            r = par.add_run(m2.group(1) + '. ')
            r.bold = True
            r.font.size = Pt(10)
            set_ea(r)
            add_runs(par, m2.group(2))
            for r2 in par.runs[1:]:
                r2.font.size = Pt(10)
        elif s == '---':
            par = new_par(doc)
            par.paragraph_format.space_before = Pt(4)
            par.paragraph_format.space_after = Pt(2)
            ppr = par._p.get_or_add_pPr()
            pbdr = ppr.makeelement(qn('w:pBdr'), {})
            bottom = ppr.makeelement(qn('w:bottom'), {})
            bottom.set(qn('w:val'), 'single')
            bottom.set(qn('w:sz'), '6')
            bottom.set(qn('w:space'), '2')
            bottom.set(qn('w:color'), '808080')
            pbdr.append(bottom)
            ppr.append(pbdr)
        else:
            par = new_par(doc)
            add_runs(par, s)
        i += 1

def add_title_page(doc, title, subtitle):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title); r.bold = True; r.font.size = Pt(28); set_ea(r)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(subtitle); r.font.size = Pt(18); set_ea(r)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('中译稿（页边数字为原书页码）'); r.font.size = Pt(12); set_ea(r)
    doc.add_page_break()

def main():
    ap = argparse.ArgumentParser(description='译文 MD → Word（页边码=锚定断点行的浮动文本框；支持管道表）')
    ap.add_argument('--dir', default=None, help='MD 目录（缺省 <cwd>/译文）')
    ap.add_argument('--out', default=None, help='全本输出（缺省 <cwd>/辽代社会史节选_中译本.docx）')
    ap.add_argument('--chapters-dir', default=None, help='分章输出目录（缺省 <cwd>/译文_分章Word）')
    ap.add_argument('--title', default='辽代社会史·附录五 西辽（节选）', help='全本标题页书名')
    ap.add_argument('--subtitle', default='History of Chinese Society: Liao (907–1125), Appendix V: QARA-KHITAY (pp. 627–657) — 魏特夫、冯家昇 著', help='全本标题页副题')
    ap.add_argument('--no-combined', action='store_true', help='只输出分章，不输出全本')
    args = ap.parse_args()

    md_dir = args.dir or os.path.join(BASE, '译文')
    if not os.path.isdir(md_dir):
        print('MD 目录不存在：', md_dir)
        sys.exit(1)
    FILES = sorted(f for f in os.listdir(md_dir) if f.endswith('.md'))

    # 合成全本
    if not args.no_combined:
        doc = Document()
        setup_styles(doc)
        add_title_page(doc, args.title, args.subtitle)
        state = {'pgid': 0}
        for fn in FILES:
            t = open(os.path.join(md_dir, fn), encoding='utf-8').read()
            render_markdown(doc, t, state)
        out = args.out or os.path.join(BASE, '辽代社会史节选_中译本.docx')
        doc.save(out)
        print('saved', out, 'page markers:', state['pgid'])

    # 分章文件
    outdir = args.chapters_dir or os.path.join(BASE, '译文_分章Word')
    os.makedirs(outdir, exist_ok=True)
    for fn in FILES:
        d = Document()
        setup_styles(d)
        t = open(os.path.join(md_dir, fn), encoding='utf-8').read()
        render_markdown(d, t, {'pgid': 0})
        fp = os.path.join(outdir, fn[:-3] + '.docx')
        d.save(fp)
        print('saved', fp)

if __name__ == '__main__':
    main()
