"""从 术语表.md 生成机器可读的术语表 JSON（供翻译引擎/子代理注入）。

用法：python scripts/gen_glossary_json.py [--out glossary.json]
输出格式：[{"src": "原文", "dst": "译名", "info": "分类"}]
"""
import sys, io, os, re, json, argparse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

BASE = os.getcwd()
MD = os.path.join(BASE, '术语表.md')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--md', default=None, help='术语表 MD（缺省 <cwd>/术语表.md）')
    ap.add_argument('--out', default=None, help='输出 JSON（缺省 <cwd>/glossary.json）')
    args = ap.parse_args()

    t = open(args.md or MD, encoding='utf-8').read()
    entries = []
    section = ''
    for line in t.split('\n'):
        s = line.strip()
        m = re.match(r'^## (.+)$', s)
        if m:
            section = m.group(1).strip()
            continue
        if not s.startswith('|') or '---' in s:
            continue
        cells = [c.strip() for c in s.strip('|').split('|')]
        if len(cells) < 2 or not cells[0] or cells[0] in ('原名', '原文', '项目'):
            continue
        src, dst = cells[0], cells[1]
        info = cells[2] if len(cells) > 2 and cells[2] else section
        if not src or not dst:
            continue
        entries.append({'src': src, 'dst': dst, 'info': info})

    # 去重（同名取首个译法）
    seen = set()
    out = []
    for e in entries:
        if e['src'] in seen:
            continue
        seen.add(e['src'])
        out.append(e)

    out_path = args.out or os.path.join(BASE, 'glossary.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('已生成 %s：%d 条（来自 %d 个分类）' % (out_path, len(out), len(set(e['info'] for e in out))))


if __name__ == '__main__':
    main()
