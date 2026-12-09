import json
import os
import secrets
import threading
import uuid
import shutil
import mimetypes
import copy
import zipfile
from urllib.parse import quote
from pathlib import Path
from urllib.parse import urlparse, unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor

from yt_dlp import YoutubeDL
from download import FilenameLengthLimiter
from platforms import PLATFORMS, BY_ID, detect_platform, validate_url, extract_media, public_url, get_response
from channels import ChannelManager

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get('MEDIA_LOCAL_PORT', '8766'))
DEST = ROOT / 'downloads'
DEST.mkdir(exist_ok=True)
TOKEN = secrets.token_urlsafe(32)
STATE = ROOT / 'jobs.json'
try:
    JOBS = {j['id']: j for j in json.loads(STATE.read_text(encoding='utf-8-sig'))}
except (OSError, ValueError):
    JOBS = {}
for job in JOBS.values():
    if job['status'] not in ('done', 'error', 'cancelled'):
        job.update(status='error', detail='Ứng dụng đã khởi động lại. Vui lòng tải lại.')
ANALYSES = {}
CANCEL = {}
LOCK = threading.Lock()
POOL = ThreadPoolExecutor(max_workers=2)
INFO_POOL = ThreadPoolExecutor(max_workers=2)

def save_jobs():
    with LOCK:
        temp = STATE.with_suffix('.tmp')
        temp.write_text(json.dumps(list(JOBS.values()), ensure_ascii=False), encoding='utf-8')
        temp.replace(STATE)

def runtime_options():
    deno = ROOT / 'runtime' / 'deno.exe'
    return {'js_runtimes': {'deno': {'path': str(deno)}}, 'remote_components': ['ejs:github'], 'socket_timeout': 30}

def build_options(info):
    """Build real choices for a single video, carousel, or photo album."""
    pid = info.get('_platform', 'youtube')
    entries = [info] if info.get('formats') else list(info.get('entries') or [])[:100]
    options = []
    for index, entry in enumerate(entries):
        formats = [f for f in entry.get('formats', []) if f.get('url') and not f.get('has_drm')]
        videos = [f for f in formats if f.get('vcodec') != 'none' and f.get('ext') in ('mp4', 'webm', 'mov')]
        if pid in ('tiktok', 'douyin'):
            clean = [f for f in videos if 'watermark' not in str(f.get('format_note', '')).lower() and f.get('format_id') != 'download']
            videos = clean or videos
        audios = [f for f in formats if f.get('vcodec') == 'none' and f.get('acodec') not in (None, 'none')]
        m4as = [f for f in audios if f.get('ext') == 'm4a']
        audio = max(m4as or audios, key=lambda f: f.get('abr') or f.get('tbr') or 0, default=None)
        duration = entry.get('duration') or info.get('duration') or 0
        def size(f):
            return f.get('filesize') or f.get('filesize_approx') or ((f.get('tbr') or 0) * 1000 / 8 * duration) or 0
        def resolution(f):
            h, w = f.get('height') or 0, f.get('width') or 0
            return int(min(w, h) if w and h else h)
        groups = sorted({resolution(f) for f in videos}, reverse=True)
        prefix = f'Video {index+1} · ' if len(entries) > 1 else ''
        for quality in groups:
            candidates = [f for f in videos if resolution(f) == quality]
            f = max(candidates, key=lambda f: (f.get('protocol') == 'https', str(f.get('vcodec', '')).startswith(('avc1', 'h264')), f.get('ext') == 'mp4', f.get('tbr') or 0))
            # Unknown acodec on progressive social MP4s means muxed/unknown, not silent.
            separate = f.get('acodec') == 'none' and audio is not None
            selector = f['format_id'] + '+' + audio['format_id'] if separate else f['format_id']
            options.append(dict(id=f'v{index}_{quality}', mode='mp4', quality=quality, label=prefix+(str(quality)+'p' if quality else 'Video gốc'),
                size=round(size(f)+(size(audio) if separate else 0)), selector=selector, note='MP4 · Dung lượng ước tính',
                _payload=dict(kind='info', info=entry)))
        if index == 0:
            if audio:
                if m4as:
                    options.append(dict(id='m4a', mode='m4a', quality=0, label='M4A', selector=audio['format_id'], size=round(size(audio)),
                        note='Âm thanh gốc', _payload=dict(kind='info', info=entry)))
                selector = audio['format_id']
            elif videos:
                selector = max(videos, key=lambda f: (resolution(f), f.get('tbr') or 0))['format_id']
            else:
                selector = None
            if selector:
                options.append(dict(id='mp3', mode='mp3', quality=0, label='MP3 · 192 kbps', selector=selector,
                    size=round(duration*192000/8), note='Chuyển đổi âm thanh', _payload=dict(kind='info', info=entry)))
    images = info.get('_images') or []
    for i, asset in enumerate(images[:100]):
        public_url(asset['url'])
        options.append(dict(id=f'image{i}', mode='image', quality=0, label=f'Ảnh {i+1:02d}', size=0,
            note='Ảnh từ bài đăng', preview=asset['url'], selector=None, _payload=dict(kind='images', assets=[asset])))
    if len(images) > 1:
        options.append(dict(id='album', mode='album', quality=0, label=f'Tải tất cả {min(100,len(images))} ảnh · ZIP', size=0,
            note='Giữ thứ tự ảnh trong bài đăng', selector=None, _payload=dict(kind='images', assets=images[:100], archive=True)))
    if info.get('_facebook_native'):
        for option in options:
            option['_payload']['kind'] = 'facebook-native'
    return options


def analyze(key, url):
    warnings = []
    class Logger:
        def debug(self, message): pass
        def warning(self, message): warnings.append(message)
        def error(self, message): pass
    try:
        options = {**runtime_options(), 'quiet': True, 'noplaylist': True, 'logger': Logger(), 'retries': 2}
        info = extract_media(url, options)
        platform = BY_ID[info['_platform']]
        options = build_options(info)
        if not options:
            raise ValueError(platform['name'] + ' chưa cung cấp tệp tải được cho bài này. Hãy dùng link Chia sẻ mới của bài công khai.')
        thumbnail = info.get('thumbnail') or ''
        try:
            public_url(thumbnail)
        except ValueError:
            thumbnail = ''
        with LOCK:
            ANALYSES[key].update(status='done', title=info.get('title', ''), channel=info.get('uploader', ''),
                duration=info.get('duration') or 0, thumbnail=thumbnail, options=options,
                platform=platform['id'], platform_name=platform['name'], image_count=len(info.get('_images') or []),
                description=(info.get('description') or '')[:1200],
                views=info.get('view_count'), comments=info.get('comment_count'),
                warning=info.get('_provider_warning') or ('YouTube có thể đang giới hạn một số chất lượng. Danh sách dưới đây là các lựa chọn bộ tải nhận được.' if any('challenge' in w for w in warnings) else ''))
    except Exception as exc:
        with LOCK:
            ANALYSES[key].update(status='error', detail=str(exc))

def update(key, **values):
    with LOCK:
        JOBS[key].update(values)

def run_job(key, url, mode, quality, batch, selector=None, payload=None):
    folder = DEST / key
    folder.mkdir()
    def progress(d):
        if CANCEL.get(key) and CANCEL[key].is_set():
            raise RuntimeError('Đã dừng theo yêu cầu.')
        info = d.get('info_dict', {})
        total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
        percent = min(100, round(d.get('downloaded_bytes', 0) * 100 / total, 1)) if total else 0
        update(key, title=info.get('title', url), percent=percent,
               status='processing' if d['status'] == 'finished' else 'downloading',
               stage='Đã tải luồng, đang chuẩn bị ghép' if d['status'] == 'finished' else ('Đang tải âm thanh' if info.get('vcodec') == 'none' else 'Đang tải video'))
    def post(d):
        update(key, status='processing', stage='Đang ghép / chuyển đổi file')
    class Logger:
        def debug(self, message):
            pass
        def warning(self, message):
            update(key, warning=message)
        def error(self, message):
            update(key, detail=message)
    opts = {
        'format': selector or ('bestaudio/best' if mode in ('mp3', 'm4a') else f'bestvideo[height<={quality}]+bestaudio/best[height<={quality}]'),
        'outtmpl': str(folder / '%(playlist_title|Video)s' / '%(title)s [%(id)s].%(ext)s'),
        'noplaylist': not batch, 'windowsfilenames': True,
        'progress_hooks': [progress], 'postprocessor_hooks': [post],
        'logger': Logger(), 'retries': 3, 'fragment_retries': 3,
        'socket_timeout': 30, 'remote_components': ['ejs:github'],
        'merge_output_format': 'mp4',
        'postprocessors': ([{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'}]
                           if mode == 'mp3' else ([{'key': 'FFmpegVideoRemuxer', 'preferedformat': 'mp4'}] if mode == 'mp4' else [])),
    }
    deno = ROOT / 'runtime' / 'deno.exe'
    if deno.exists():
        opts['js_runtimes'] = {'deno': {'path': str(deno)}}
    try:
        if CANCEL.get(key) and CANCEL[key].is_set():
            raise RuntimeError('Đã dừng theo yêu cầu.')
        update(key, status='downloading', stage='Đang kết nối nguồn tải')
        if not payload and detect_platform(url)['id'] == 'facebook':
            from facebook_native import extract_facebook
            info = extract_facebook(url)
            choices = [o for o in build_options(info) if o['mode'] == mode]
            if mode == 'mp4':
                allowed = [o for o in choices if o['quality'] <= quality]
                choices = allowed or choices
            if not choices:
                raise ValueError('Facebook chưa trả được định dạng tải này.')
            choice = max(choices, key=lambda o: o['quality'])
            selector, payload = choice['selector'], choice['_payload']
        result = 0
        if payload and payload['kind'] == 'images':
            image_files = []
            assets = payload['assets']
            for i, asset in enumerate(assets):
                if CANCEL.get(key) and CANCEL[key].is_set():
                    raise RuntimeError('Đã dừng theo yêu cầu.')
                update(key, stage=f'Đang tải ảnh {i+1}/{len(assets)}', percent=round(i*100/len(assets)))
                with get_response(asset['url'], asset.get('headers'), stream=True) as response:
                    ct = response.headers.get('Content-Type', '').split(';')[0].lower()
                    extensions = {'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp','image/avif':'.avif','image/gif':'.gif'}
                    if ct not in extensions:
                        raise ValueError('Nguồn không trả về ảnh. Link tệp có thể đã hết hạn; hãy phân tích lại bài đăng.')
                    path = folder / f'image-{i+1:03d}{extensions[ct]}'
                    temp = path.with_suffix(path.suffix+'.part')
                    length = 0
                    with temp.open('wb') as stream:
                        for chunk in response.iter_content(65536):
                            if CANCEL.get(key) and CANCEL[key].is_set():
                                raise RuntimeError('Đã dừng theo yêu cầu.')
                            length += len(chunk)
                            if length > 100*1024*1024:
                                raise ValueError('Ảnh vượt quá giới hạn 100 MB / tệp.')
                            stream.write(chunk)
                    if not length:
                        raise ValueError('Nguồn trả về ảnh rỗng.')
                    temp.replace(path)
                    image_files.append(path)
            if payload.get('archive'):
                update(key, status='processing', stage='Đang đóng gói album ZIP')
                archive = folder / 'album.zip'
                with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_STORED) as z:
                    for p in image_files:
                        z.write(p,p.name)
                paths = [archive]
            else:
                paths = image_files
            files = [str(p.relative_to(DEST)).replace('\\', '/') for p in paths]
        elif payload and payload['kind'] == 'facebook-native':
            from facebook_native import download as download_facebook
            paths = download_facebook(payload['info'], selector, folder, mode,
                lambda **values: update(key, **values),
                lambda: bool(CANCEL.get(key) and CANCEL[key].is_set()))
            files = [str(p.relative_to(DEST)).replace('\\', '/') for p in paths]
        else:
            with YoutubeDL(opts) as ydl:
                ydl.add_post_processor(FilenameLengthLimiter(), when='pre_process')
                if payload and payload['kind'] == 'info':
                    ydl.process_ie_result(copy.deepcopy(payload['info']), download=True)
                else:
                    result = ydl.download([url])
            files = [str(p.relative_to(DEST)).replace('\\', '/') for p in folder.rglob('*') if p.suffix.lower() in ('.mp4', '.mp3', '.m4a', '.webm', '.mkv')]
        if result or not files:
            raise RuntimeError('Không tải được nội dung. Video có thể bị giới hạn hoặc yêu cầu đăng nhập.')
        if CANCEL.get(key) and CANCEL[key].is_set():
            raise RuntimeError('Đã dừng theo yêu cầu.')
        update(key, status='done', percent=100, files=files, stage='File đã sẵn sàng')
    except Exception as exc:
        cancelled = CANCEL.get(key) and CANCEL[key].is_set()
        update(key, status='cancelled' if cancelled else 'error', detail='Đã dừng theo yêu cầu.' if cancelled else str(exc))
    finally:
        save_jobs()

CHANNELS = ChannelManager(ROOT, JOBS, CANCEL, LOCK, run_job, build_options, extract_media, runtime_options, save_jobs)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def send_json(self, value, code=200):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host') not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}'):
            return self.send_json({'error': 'Invalid host'}, 403)
        path = unquote(urlparse(self.path).path)
        if path == '/':
            data = (ROOT / 'index.html').read_text(encoding='utf-8').replace('__TOKEN__', TOKEN).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path.startswith('/assets/'):
            file = (ROOT / path.lstrip('/')).resolve()
            if not file.is_relative_to((ROOT / 'assets').resolve()) or not file.is_file():
                return self.send_json({'error': 'Not found'}, 404)
            data = file.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(data)
        elif path == '/api/jobs':
            with LOCK:
                snapshot = list(JOBS.values())
            self.send_json(snapshot)
        elif path == '/api/platforms':
            self.send_json(PLATFORMS)
        elif path.startswith('/api/channel/'):
            try:
                self.send_json(CHANNELS.snapshot(path.rsplit('/',1)[-1]))
            except ValueError as exc:
                self.send_json({'error':str(exc)},404)
        elif path.startswith('/api/analysis/'):
            with LOCK:
                item = ANALYSES.get(path.rsplit('/', 1)[-1])
                item = {**item, 'options': [{k:v for k,v in o.items() if not k.startswith('_')} for o in item.get('options', [])]} if item else None
            self.send_json(item or {'error': 'Không tìm thấy lượt phân tích.'}, 200 if item else 404)
        elif path.startswith('/files/'):
            try:
                _, _, key, index = path.split('/')
                with LOCK:
                    job = JOBS[key]
                    if job['status'] != 'done':
                        raise ValueError()
                    file = (DEST / job['files'][int(index)]).resolve()
                if not file.is_relative_to(DEST.resolve()) or not file.is_file():
                    raise ValueError()
            except (ValueError, KeyError, IndexError, OSError):
                return self.send_json({'error': 'File không còn tồn tại.'}, 404)
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(file.name))
            self.send_header('Content-Length', str(file.stat().st_size))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            try:
                with file.open('rb') as stream:
                    shutil.copyfileobj(stream, self.wfile)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
        else:
            self.send_json({'error': 'Not found'}, 404)
    def do_POST(self):
        if self.headers.get('X-App-Token') != TOKEN:
            return self.send_json({'error': 'Unauthorized'}, 403)
        if self.path == '/api/open-folder':
            os.startfile(str(DEST))
            return self.send_json({'ok': True})
        if self.path not in ('/api/jobs', '/api/analyze', '/api/prepare', '/api/cancel', '/api/channel-scan', '/api/channel-download', '/api/channel-stop', '/api/history-clear', '/api/channel-clear'):
            return self.send_json({'error': 'Not found'}, 404)
        try:
            length = int(self.headers.get('Content-Length', 0))
            limit = 1048576 if self.path == '/api/channel-download' else 16384
            if not 0 < length <= limit:
                raise ValueError('Dữ liệu quá lớn hoặc trống.')
            data = json.loads(self.rfile.read(length))
            if self.path == '/api/channel-scan':
                return self.send_json({'id':CHANNELS.start(str(data.get('url','')))})
            if self.path == '/api/channel-download':
                CHANNELS.download(data.get('id'),data.get('ids'))
                return self.send_json({'ok':True})
            if self.path == '/api/history-clear':
                # Hides finished jobs from "Gần đây"; files on disk and channel progress are kept.
                target = data.get('id')
                with LOCK:
                    hidden = 0
                    for job in JOBS.values():
                        if (target is None or job['id'] == target) and job['status'] in ('done', 'error', 'cancelled') and not job.get('hidden'):
                            job['hidden'] = True
                            hidden += 1
                save_jobs()
                return self.send_json({'ok': True, 'hidden': hidden})
            if self.path == '/api/channel-clear':
                CHANNELS.remove(str(data.get('id', '')))
                return self.send_json({'ok': True})
            if self.path == '/api/channel-stop':
                CHANNELS.stop(data.get('id'))
                return self.send_json({'ok':True})
            if self.path == '/api/cancel':
                key = data.get('id')
                with LOCK:
                    if key not in CANCEL or JOBS[key]['status'] in ('done', 'error', 'cancelled'):
                        raise ValueError('Lượt tải đã kết thúc hoặc không tồn tại.')
                    CANCEL[key].set()
                    JOBS[key]['stage'] = 'Đang dừng… Nếu đang ghép file, vui lòng chờ bước này kết thúc.'
                return self.send_json({'ok': True})
            if self.path == '/api/analyze':
                url = validate_url(str(data.get('url', '')).strip())
                with LOCK:
                    if sum(a['status'] == 'loading' for a in ANALYSES.values()) >= 4:
                        raise ValueError('Đang phân tích các link khác, vui lòng chờ một chút.')
                    key = uuid.uuid4().hex[:12]
                    ANALYSES[key] = dict(id=key, url=url, status='loading')
                INFO_POOL.submit(analyze, key, url)
                return self.send_json({'id': key})
            if self.path == '/api/prepare':
                with LOCK:
                    item = ANALYSES.get(data.get('analysis'))
                    if not item or item['status'] != 'done':
                        raise ValueError('Hãy phân tích lại link video.')
                    option = next((o for o in item['options'] if o['id'] == data.get('option')), None)
                    if not option:
                        raise ValueError('Lựa chọn tải không hợp lệ.')
                    if sum(j['status'] in ('queued', 'downloading', 'processing') for j in JOBS.values()) >= 10:
                        raise ValueError('Hàng đợi đầy. Vui lòng chờ.')
                    key = uuid.uuid4().hex[:12]
                    JOBS[key] = dict(id=key, url=item['url'], title=item['title'], mode=option['mode'],
                        quality=option['quality'], label=option['label'], platform=item.get('platform','youtube'), status='queued', percent=0, files=[], stage='Đang chờ')
                    CANCEL[key] = threading.Event()
                POOL.submit(run_job, key, item['url'], option['mode'], option['quality'], False, option['selector'], option.get('_payload'))
                save_jobs()
                return self.send_json({'id': key})
            urls = [s.strip() for s in data.get('urls', '').replace(',', '\n').splitlines() if s.strip()]
            if not 1 <= len(urls) <= 20:
                raise ValueError('Nhập từ 1 đến 20 link YouTube.')
            for url in urls:
                validate_url(url)
            mode = data.get('mode', 'mp4')
            quality = int(data.get('quality', 1080))
            if mode not in ('mp3', 'mp4') or quality not in (720, 1080, 1440, 2160):
                raise ValueError('Định dạng hoặc chất lượng không hợp lệ.')
            with LOCK:
                if sum(j['status'] in ('queued', 'downloading', 'processing') for j in JOBS.values()) + len(urls) > 30:
                    raise ValueError('Hàng đợi đầy, vui lòng chờ các lượt tải hiện tại.')
            for url in urls:
                key = uuid.uuid4().hex[:12]
                with LOCK:
                    JOBS[key] = dict(id=key, url=url, title=url, mode=mode, status='queued', percent=0, files=[])
                POOL.submit(run_job, key, url, mode, quality, bool(data.get('batch')))
            self.send_json({'ok': True})
        except (ValueError, TypeError, KeyError) as exc:
            self.send_json({'error': str(exc)}, 400)

if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
