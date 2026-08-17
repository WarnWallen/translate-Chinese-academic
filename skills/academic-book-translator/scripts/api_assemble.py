import sys, io, os, json, re, argparse
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

WORK = os.path.join(os.getcwd(), 'work')


def load_api_text(name, pdfpage, crop=None):
    tag = f'p{pdfpage}' + ('_R' if crop and crop[0] > 200 else '_L')
    fp = os.path.join(WORK, 'api', name, f'{tag}.json')
    if not os.path.exists(fp):
        return None
    with open(fp, encoding='utf-8') as f:
        res = json.load(f)
    parts = []
    for b in res:
        if 'md' in b:
            parts.append(b['md'])
    return '\n'.join(parts).strip()


def assemble(name, pages, outfile):
    out = []
    for p in pages:
        t = load_api_text(name, p)
        if t is None:
            out.append(f'<!-- p.{p - 19} [MISSING API OCR] -->')
            continue
        out.append(f'<!-- p.{p - 19} -->')
        out.append(t)
        out.append('')
    with open(outfile, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print('written', outfile)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    ap.add_argument('--pages', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--work', default=None, help='API 缓存根目录（缺省 <cwd>/work）')
    args = ap.parse_args()
    if args.work:
        WORK = args.work
    pages = []
    for part in args.pages.split(','):
        if '-' in part:
            a, b = part.split('-')
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(part))
    assemble(args.name, pages, args.out)
