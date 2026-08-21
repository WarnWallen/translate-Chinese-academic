import sys, io, os, json, time, argparse, glob, re
import requests
import fitz

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

JOB_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
MODEL = "PaddleOCR-VL-1.6"
# PDF 优先取 --pdf 参数；否则取当前目录下的 *.pdf；都没有时回退到本书默认路径
_LEGACY_PDF = r'D:\小图书馆\Softs\大翻译工作流\Yüan thought Chinese thought and religion under the Mongols -- Chan, Hok-lam; De Bary, Wm_ Theodore, 1919-2017; American -- Neo-Confucian studies, New -- isbn13 9780231053242 -- 7dbe9a3717ff462343142e8f57d5bf7a -- .pdf'
_PDF_OVERRIDE = None


def resolve_pdf():
    if _PDF_OVERRIDE:
        return _PDF_OVERRIDE
    cand = glob.glob('*.pdf')
    if cand:
        return cand[0]
    if os.path.exists(_LEGACY_PDF):
        return _LEGACY_PDF
    raise RuntimeError('未找到 PDF：请用 --pdf 指定，或在当前目录放置一个 *.pdf')


def pdf():
    return resolve_pdf()


WORK = r'D:\小图书馆\Softs\大翻译工作流\work'

OPT = {"useDocOrientationClassify": False, "useDocUnwarping": False, "useChartRecognition": False}


def token():
    with open(os.path.join(os.path.dirname(__file__), '.token'), encoding='utf-8') as f:
        return f.read().strip()


def headers():
    return {"Authorization": f"bearer {token()}"}


def submit_page(pdfpage, dpi=200, crop=None, max_retries=5, backoff=30):
    last_err = None
    for attempt in range(max_retries + 1):
        try:
            d = fitz.open(pdf())
            pix = d[pdfpage].get_pixmap(dpi=dpi)
            png = pix.tobytes('png')
            if crop:
                from PIL import Image
                img = Image.open(io.BytesIO(png))
                x0, y0, x1, y1 = [int(v * dpi / 72) for v in crop]
                img = img.crop((x0, y0, min(x1, img.width), min(y1, img.height)))
                buf = io.BytesIO()
                img.save(buf, format='PNG')
                png = buf.getvalue()
            data = {"model": MODEL, "optionalPayload": json.dumps(OPT)}
            files = {"file": (f"p{pdfpage}.png", io.BytesIO(png), "image/png")}
            r = requests.post(JOB_URL, headers=headers(), data=data, files=files, timeout=120)
            if r.status_code == 200:
                job = r.json()
                if 'data' in job and 'jobId' in job.get('data', {}):
                    return job['data']['jobId']
                last_err = RuntimeError(f"bad submit response: {json.dumps(job)[:300]}")
            else:
                try:
                    code = r.json().get('code')
                except Exception:
                    code = None
                if r.status_code == 400 and code == 10010:
                    last_err = RuntimeError('queue full (10010)')
                    print(f'queue full, retry in {backoff}s ({attempt}/{max_retries})', flush=True)
                else:
                    last_err = RuntimeError(f"submit failed: {r.status_code} {r.text[:300]}")
        except (requests.exceptions.ConnectionError, requests.exceptions.SSLError) as e:
            last_err = e
            print(f'submit conn error, retry in {backoff}s ({attempt}/{max_retries}): {type(e).__name__}', flush=True)
        except Exception as e:
            last_err = e
        if attempt < max_retries:
            time.sleep(backoff * (attempt + 1))
    raise RuntimeError(f'submit gave up: {last_err}')


def poll_job(job_id):
    while True:
        r = requests.get(f"{JOB_URL}/{job_id}", headers=headers(), timeout=60)
        if r.status_code != 200:
            raise RuntimeError(f"poll failed: {r.status_code}")
        d = r.json()['data']
        state = d['state']
        if state == 'done':
            return d['resultUrl']['jsonUrl']
        if state == 'failed':
            raise RuntimeError(f"job failed: {d.get('errorMsg')}")
        time.sleep(4)


# 上标标记归一化：$ ^{n} $ / $ ^{[n]} $ / $ ^{{[n]}} $ / $ ^{{n}} $ 等变体 → $ ^{n} $
SUP_CANON = re.compile(r'\$\s*\^\s*\{?\{?\[?(\d+)\]?\}?\}?\s*\$')


def fetch_jsonl(json_url):
    r = requests.get(json_url, timeout=120)
    r.raise_for_status()
    out = []
    for line in r.text.strip().split('\n'):
        line = line.strip()
        if not line:
            continue
        try:
            res = json.loads(line)['result']
            for lpr in res['layoutParsingResults']:
                md = lpr['markdown']['text']
                md = SUP_CANON.sub(r'$ ^{\1} $', md)
                rec = {'md': md}
                # 顺带保存版面块信息（类型/坐标等），供插图检测用；旧缓存无此字段
                layout = {k: v for k, v in lpr.items() if k != 'markdown'}
                if layout:
                    rec['layout'] = layout
                # 脚注块单独保存：markdown 输出会忽略 footnote 块，但 parsing_res_list 里有
                fns = []
                for blk in (lpr.get('parsing_res_list') or []):
                    if blk.get('block_label') == 'footnote':
                        bbox = blk.get('block_bbox') or [0, 0]
                        fns.append({'y': bbox[1], 'text': blk.get('block_content', '').strip()})
                if fns:
                    rec['footnotes'] = fns
                out.append(rec)
        except Exception as e:
            out.append({'error': str(e), 'raw': line[:200]})
    return out


def run_page(pdfpage, dpi=200):
    job = submit_page(pdfpage, dpi)
    url = poll_job(job)
    return fetch_jsonl(url)


def run_batch(pages, outdir, dpi=200, name='batch', crop=None, tag=None,
              max_retries=5, backoff=30):
    os.makedirs(outdir, exist_ok=True)
    pending = {}
    for p in pages:
        f_tag = tag or ('_R' if crop and crop[0] > 200 else '_L')
        fp = os.path.join(outdir, f'p{p}{f_tag}.json')
        if os.path.exists(fp):
            print('cached', f'p{p}{f_tag}')
            continue
        try:
            job = submit_page(p, dpi, crop, max_retries=max_retries, backoff=backoff)
            pending[job] = (f'p{p}{f_tag}', fp)
            print('submitted', f'p{p}{f_tag}', '->', job, flush=True)
        except Exception as e:
            print('submit error', f'p{p}{f_tag}', e, flush=True)
    while pending:
        time.sleep(4)
        for job in list(pending):
            tag, fp = pending[job]
            try:
                r = requests.get(f"{JOB_URL}/{job}", headers=headers(), timeout=60)
                if r.status_code != 200:
                    print('poll err', tag, r.status_code, flush=True)
                    continue
                d = r.json()['data']
                state = d['state']
                if state == 'failed':
                    print('FAILED', tag, d.get('errorMsg'), flush=True)
                    del pending[job]
                elif state == 'done':
                    url = d['resultUrl']['jsonUrl']
                    try:
                        result = fetch_jsonl(url)
                        with open(fp, 'w', encoding='utf-8') as f:
                            json.dump(result, f, ensure_ascii=False, indent=1)
                        print('done', tag, len(result), 'blocks', flush=True)
                    except Exception as e:
                        print('fetch error', tag, e, flush=True)
                    del pending[job]
            except (requests.exceptions.ConnectionError, requests.exceptions.SSLError) as e:
                print('poll conn error (will retry)', tag, type(e).__name__, flush=True)
            except Exception as e:
                print('poll exception', tag, e, flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--dpi', type=int, default=200)
    ap.add_argument('--crop', default=None, help='x0,y0,x1,y1 in points, e.g. 220,40,396,600 for right half')
    ap.add_argument('--tag', default=None, help='文件名后缀（如 _L/_R），缺省按 crop x0 推断')
    ap.add_argument('--max-retries', type=int, default=5, help='提交失败最大重试次数（队列满/网络错）')
    ap.add_argument('--backoff', type=int, default=30, help='首次退避秒数（逐次翻倍）')
    ap.add_argument('--pdf', default=None, help='原书 PDF 路径（缺省用当前目录 *.pdf）')
    args = ap.parse_args()
    if args.pdf:
        _PDF_OVERRIDE = args.pdf
    pages = []
    for part in args.pages.split(','):
        if '-' in part:
            a, b = part.split('-')
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(part))
    crop = None
    if args.crop:
        crop = tuple(float(v) for v in args.crop.split(','))
    run_batch(pages, args.out, dpi=args.dpi, crop=crop, tag=args.tag,
              max_retries=args.max_retries, backoff=args.backoff)
