"""TikTok profile discovery and sequential channel downloads."""
import copy
import json
import re
import threading
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor

from yt_dlp import YoutubeDL


def profile_url(url):
    p = urlparse(url.strip())
    if p.scheme not in ('https', 'http') or (p.hostname or '').lower() not in ('tiktok.com', 'www.tiktok.com') or p.username or p.password or p.port:
        raise ValueError('Dán link kênh TikTok dạng https://www.tiktok.com/@tenkenh')
    match = re.fullmatch(r'/@([\w.-]+)/?', p.path)
    if not match:
        raise ValueError('Dán link kênh TikTok, không phải link một video.')
    return 'https://www.tiktok.com/@' + match[1], match[1]


class ChannelManager:
    def __init__(self, root, jobs, cancels, job_lock, run_job, build_options, extract_media, runtime_options, save_jobs):
        self.root, self.jobs, self.cancels, self.job_lock = root, jobs, cancels, job_lock
        self.run_job, self.build_options, self.extract_media = run_job, build_options, extract_media
        self.runtime_options, self.save_jobs = runtime_options, save_jobs
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.events = {}
        self.file = root / 'channels.json'
        try:
            self.scans = {s['id']: s for s in json.loads(self.file.read_text(encoding='utf-8'))}
        except (OSError, ValueError):
            self.scans = {}
        for s in self.scans.values():
            if s['status'] in ('scanning', 'downloading', 'packing'):
                s.update(status='partial', detail='Ứng dụng đã khởi động lại. Có thể quét lại hoặc tải tiếp các video chưa xong.')

    def persist(self):
        with self.lock:
            temp = self.file.with_suffix('.tmp')
            temp.write_text(json.dumps(list(self.scans.values()), ensure_ascii=False), encoding='utf-8')
            temp.replace(self.file)

    def snapshot(self, key):
        with self.lock:
            s = copy.deepcopy(self.scans.get(key))
        if not s:
            raise ValueError('Không tìm thấy lượt quét kênh.')
        with self.job_lock:
            for e in s['entries']:
                j = self.jobs.get(e.get('job'))
                if j:
                    e.update(status=j['status'], percent=j.get('percent', 0), detail=j.get('detail',''))
        return s

    def start(self, url):
        url, user = profile_url(url)
        with self.lock:
            if any(s['status'] == 'scanning' for s in self.scans.values()):
                raise ValueError('Đang quét một kênh khác. Hãy chờ hoặc dừng lượt quét đó.')
            key = uuid.uuid4().hex[:12]
            self.scans[key] = dict(id=key, url=url, user=user, status='scanning', entries=[], detail='Đang đọc kênh TikTok…', complete=False, warnings=[], archives=[])
            self.events[key] = threading.Event()
        self.persist()
        self.pool.submit(self.scan, key)
        return key

    def scan(self, key):
        manager = self
        class Logger:
            def debug(self, text):
                if manager.events[key].is_set():
                    raise RuntimeError('Đã dừng quét.')
                if 'Downloading page' in text:
                    with manager.lock:
                        manager.scans[key]['detail'] = 'Đang quét các trang video…'
            def warning(self, text):
                if 'impersonat' not in text:
                    with manager.lock:
                        manager.scans[key]['warnings'].append(text)
            def error(self, text):
                self.warning(text)
        seen = set()
        try:
            with YoutubeDL({**self.runtime_options(), 'quiet':True,'extract_flat':True,'lazy_playlist':True,
                            'socket_timeout':20,'retries':1,'extractor_retries':1,'logger':Logger()}) as y:
                data = y.extract_info(self.scans[key]['url'], download=False, process=False)
                for e in data.get('entries') or []:
                    if self.events[key].is_set():
                        raise RuntimeError('Đã dừng quét.')
                    ident = str(e.get('id') or '')
                    if not ident.isdigit() or ident in seen:
                        continue
                    seen.add(ident)
                    thumbs = [t.get('url') for t in (e.get('thumbnails') or []) if isinstance(t, dict) and t.get('url')]
                    thumb = e.get('thumbnail') or (thumbs[-1] if thumbs else None)
                    with self.lock:
                        self.scans[key]['entries'].append(dict(id=ident, title=e.get('title') or ident,
                            url=f"{self.scans[key]['url']}/video/{ident}", duration=e.get('duration'), status='ready',
                            thumbnail=thumb if isinstance(thumb, str) and thumb.startswith('https://') else None,
                            views=e.get('view_count'), timestamp=e.get('timestamp')))
                    if len(seen) % 25 == 0:
                        self.persist()
            with self.lock:
                s = self.scans[key]
                clean = bool(seen) and not s['warnings']
                s.update(status='ready' if clean else 'partial', complete=clean,
                    detail=f'Đã tìm thấy {len(seen)} bài. TikTok đã kết thúc danh sách trả về.' if clean else f'Đã tìm thấy {len(seen)} bài; chưa xác nhận quét đủ. TikTok có thể giới hạn danh sách.')
        except Exception as exc:
            with self.lock:
                self.scans[key].update(status='partial' if seen else 'error', complete=False,
                    detail=('Đã dừng quét. ' if self.events[key].is_set() else 'Quét bị gián đoạn. ') + str(exc))
        finally:
            self.persist()

    def remove(self, key):
        """Forget a scan result. Downloaded files and ZIPs stay on disk."""
        with self.lock:
            s = self.scans.get(key)
            if not s:
                return
            if s['status'] in ('scanning', 'downloading', 'packing'):
                raise ValueError('Kênh đang quét / tải. Hãy dừng trước khi xóa.')
            del self.scans[key]
            self.events.pop(key, None)
        self.persist()

    def stop(self, key):
        with self.lock:
            s = self.scans.get(key)
            if not s or s['status'] not in ('scanning','downloading','packing'):
                raise ValueError('Kênh không có tác vụ đang chạy.')
            self.events[key].set()
            current = s.get('current_job')
            s['detail'] = 'Đang dừng; chờ bước tải / ghép hiện tại kết thúc…'
        with self.job_lock:
            if current in self.cancels:
                self.cancels[current].set()

    def download(self, key, ids):
        with self.lock:
            s = self.scans.get(key)
            if not s or s['status'] in ('scanning','downloading','packing'):
                raise ValueError('Hãy chờ quét xong hoặc dừng quét trước khi tải.')
            if not isinstance(ids, list) or not ids or any(not isinstance(i,str) for i in ids):
                raise ValueError('Hãy chọn ít nhất một video.')
            wanted = set(ids)
            entries = [e for e in s['entries'] if e['id'] in wanted]
            if len(entries) != len(wanted):
                raise ValueError('Danh sách chọn không hợp lệ.')
            with self.job_lock:
                pending = [e['id'] for e in entries if self.jobs.get(e.get('job'),{}).get('status') != 'done']
            if not pending:
                raise ValueError('Các video đã chọn đều đã tải xong. Dùng nút mở thư mục hoặc tải ZIP.')
            s.update(status='downloading', detail='Đang bắt đầu tải lần lượt…', selected=[e['id'] for e in entries], archives=[])
            self.events[key] = threading.Event()
        self.persist()
        self.pool.submit(self.download_worker,key,pending)

    def download_worker(self,key,ids):
        try:
            for index, ident in enumerate(ids):
                if self.events[key].is_set():
                    break
                with self.lock:
                    s = self.scans[key]
                    entry = next(e for e in s['entries'] if e['id']==ident)
                    s['detail'] = f'Đang tải video {index+1}/{len(ids)}: '+entry['title']
                    jobid = uuid.uuid4().hex[:12]
                    entry['job'] = jobid
                    s['current_job'] = jobid
                with self.job_lock:
                    self.jobs[jobid] = dict(id=jobid, url=entry['url'], title=entry['title'], platform='tiktok',mode='mp4',label='Video kênh TikTok',status='queued',percent=0,files=[],channel=key)
                    self.cancels[jobid] = self.events[key]
                try:
                    info = self.extract_media(entry['url'], {**self.runtime_options(),'quiet':True,'noplaylist':True,'retries':2})
                    choices = [o for o in self.build_options(info) if o['mode']=='mp4']
                    if not choices:
                        raise ValueError('Bài ảnh / nội dung không có video; đã bỏ qua.')
                    choice = max(choices,key=lambda c:c['quality'])
                    self.run_job(jobid,entry['url'],'mp4',choice['quality'],False,choice['selector'],choice['_payload'])
                except Exception as exc:
                    with self.job_lock:
                        self.jobs[jobid].update(status='cancelled' if self.events[key].is_set() else 'error',detail=str(exc))
                self.save_jobs()
                self.persist()
                # A short interruptible delay reduces bursts against TikTok.
                if index < len(ids)-1 and self.events[key].wait(2):
                    break
            with self.lock:
                self.scans[key].update(status='packing',detail='Đang đóng gói các file đã tải…')
            self.pack(key)
            with self.lock:
                self.scans[key].update(status='stopped' if self.events[key].is_set() else 'done', current_job=None,
                    detail='Đã dừng. Các video tải xong vẫn được giữ lại.' if self.events[key].is_set() else 'Đã xử lý xong lượt chọn. Xem số thành công / thất bại bên dưới.')
        except Exception as exc:
            with self.lock:
                self.scans[key].update(status='partial',detail='Tác vụ bị gián đoạn: '+str(exc))
        finally:
            self.persist()

    def pack(self,key):
        with self.lock:
            selected=set(self.scans[key].get('selected') or [])
            entries=[copy.deepcopy(e) for e in self.scans[key]['entries'] if e['id'] in selected]
        files=[]
        with self.job_lock:
            for e in entries:
                j=self.jobs.get(e.get('job'),{})
                if j.get('status')=='done':
                    files.extend((self.root/'downloads'/p) for p in j.get('files',[]))
        # Split every 100 videos. Original files remain intact.
        destination=self.root/'downloads'/('channel-'+key)
        destination.mkdir(exist_ok=True)
        archives=[]
        for index in range(0,len(files),100):
            archive=destination/f'videos-{len(archives)+1:03d}.zip'
            with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
                for file in files[index:index+100]:
                    if file.is_file():
                        z.write(file,file.name)
            archives.append(str(archive.relative_to(self.root/'downloads')).replace('\\','/'))
        if archives:
            archivejob='channel-'+key
            with self.job_lock:
                self.jobs[archivejob]=dict(id=archivejob,title='Kênh @'+self.scans[key]['user'],mode='album',status='done',files=archives,percent=100)
            self.save_jobs()
            with self.lock:
                self.scans[key]['archives']=[f'/files/{archivejob}/{i}' for i in range(len(archives))]
