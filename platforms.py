"""Public single-post adapters. No account credentials or browser cookies are read."""
import html
import ipaddress
import json
import re
import socket
import subprocess
import sys
from urllib.parse import urlparse, urljoin, unquote, parse_qs
from html.parser import HTMLParser

import requests
from yt_dlp import YoutubeDL

PLATFORMS = [
    dict(id='youtube', name='YouTube', domains=['youtube.com', 'youtu.be'], types='Video · Shorts · MP3', status='Đã kiểm thử', note='Giữ luồng chọn chất lượng hiện tại.'),
    dict(id='tiktok', name='TikTok', domains=['tiktok.com'], types='Video · Ảnh / slideshow', status='Video đã kiểm thử', note='Đã kiểm thử video 1080p. Album ảnh chưa kiểm thử bằng link thực tế; ưu tiên nguồn phát không có watermark nền tảng.'),
    dict(id='douyin', name='Douyin', domains=['douyin.com', 'iesdouyin.com'], types='Video · Album ảnh', status='Video đã kiểm thử', note='Đã tải thử video 1080p. Nhận link video, link Chia sẻ và modal_id; album ảnh chưa kiểm thử bằng bài thật.'),
    dict(id='rednote', name='RedNote', domains=['xiaohongshu.com', 'xhslink.com'], types='Video · Album ảnh', status='Thử nghiệm', note='Dùng link Chia sẻ đầy đủ, giữ nguyên xsec_token nếu có.'),
    dict(id='bilibili', name='Bilibili', domains=['bilibili.com', 'b23.tv'], types='Video', status='Chưa kiểm thử', note='Chất lượng công khai; các mức yêu cầu tài khoản có thể không có.'),
    dict(id='kuaishou', name='Kuaishou', domains=['kuaishou.com', 'chenzhongtech.com', 'gifshow.com'], types='Video', status='Thử nghiệm', note='Ưu tiên link Chia sẻ mới từ ứng dụng.'),
    dict(id='weibo', name='Weibo', domains=['weibo.com', 'weibo.cn'], types='Video', status='Chưa kiểm thử', note='Chỉ bài / video công khai.'),
    dict(id='instagram', name='Instagram', domains=['instagram.com', 'instagr.am'], types='Reel · Video · Ảnh / album', status='Thử nghiệm', note='Bài công khai; Instagram thường giới hạn truy cập không đăng nhập.'),
    dict(id='threads', name='Threads', domains=['threads.com', 'threads.net'], types='Video · Ảnh / album', status='Thử nghiệm', note='Chỉ tệp đính kèm của đúng bài công khai, không lấy bài gợi ý.'),
    dict(id='facebook', name='Facebook', domains=['facebook.com', 'fb.watch', 'fb.com'], types='Reel · Video', status='Đã kiểm thử', note='Dán link để lấy các lựa chọn tải ngay. Khả năng tải tùy thuộc video Facebook trả về.'),
    dict(id='shopee', name='Shopee', domains=['shopee.vn', 'shp.ee'], types='Video sản phẩm', status='Thử nghiệm', note='Best effort; giữ nguyên logo nếu logo đã nằm trong video gốc.'),
]
BY_ID = {p['id']: p for p in PLATFORMS}
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'


def detect_platform(url):
    p = urlparse(url)
    host = (p.hostname or '').lower().rstrip('.')
    if p.scheme not in ('https', 'http') or p.username or p.password or p.port:
        raise ValueError('Hãy dán link http(s) hợp lệ từ một nền tảng trong danh sách.')
    for platform in PLATFORMS:
        if any(host == d or host.endswith('.' + d) for d in platform['domains']):
            if p.path in ('', '/') and not p.query:
                raise ValueError('Hãy dán link một bài đăng / video cụ thể, không phải trang chủ.')
            pid = platform['id']
            if ((pid == 'instagram' and not re.search(r'/(?:p|tv|reels?|share)/', p.path))
                    or (pid == 'tiktok' and p.path.startswith('/@') and not re.search(r'/(?:video|photo)/\d+', p.path))
                    or (pid == 'douyin' and p.path.startswith('/user/'))
                    or (pid == 'weibo' and p.path.startswith(('/u/', '/n/')))
                    or (pid == 'bilibili' and host.startswith('space.'))):
                raise ValueError('Hãy dán link một bài đăng / video cụ thể, không phải trang cá nhân.')
            return platform
    raise ValueError('Chưa nhận diện được nền tảng. Hãy dùng link bài đăng gốc hoặc link Chia sẻ chính thức.')


def validate_url(url):
    detect_platform(url)
    if len(url) > 8000:
        raise ValueError('Link quá dài.')
    return url


def public_url(url, resolve=False):
    """Guard manually fetched media and redirects against local/private targets."""
    p = urlparse(url)
    host = (p.hostname or '').lower()
    if p.scheme not in ('https', 'http') or not host or p.username or p.password or p.port not in (None, 80, 443):
        raise ValueError('Địa chỉ tệp không hợp lệ.')
    if host == 'localhost' or host.endswith(('.localhost', '.local', '.internal')) or '.' not in host:
        raise ValueError('Địa chỉ tệp không hợp lệ.')
    try:
        if not ipaddress.ip_address(host).is_global:
            raise ValueError('Địa chỉ nội bộ không được chấp nhận.')
    except ValueError as exc:
        if 'nội bộ' in str(exc):
            raise
    if resolve:
        addresses = socket.getaddrinfo(host, p.port or (443 if p.scheme == 'https' else 80), type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Địa chỉ nội bộ không được chấp nhận.')
    return url


def get_response(url, headers=None, *, stream=False):
    headers = {'User-Agent': UA, **(headers or {})}
    for _ in range(6):
        public_url(url, resolve=True)
        response = requests.get(url, headers=headers, timeout=(12, 30), stream=True, allow_redirects=False)
        if response.is_redirect:
            target = urljoin(url, response.headers.get('Location', ''))
            response.close()
            url = target
            continue
        response.raise_for_status()
        if stream:
            return response
        chunks, length = [], 0
        try:
            for chunk in response.iter_content(65536):
                length += len(chunk)
                if length > 16 * 1024 * 1024:
                    raise ValueError('Trang trả về quá nhiều dữ liệu.')
                chunks.append(chunk)
            response._content = b''.join(chunks)
            response._content_consumed = True
            return response
        finally:
            response.close()
    raise ValueError('Link chuyển hướng quá nhiều lần. Hãy dùng link bài gốc.')


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.scripts, self.meta, self.current, self.parts = [], {}, None, []
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script':
            self.current, self.parts = attrs, []
        elif tag == 'meta':
            self.meta[attrs.get('property') or attrs.get('name')] = attrs.get('content', '')
        elif tag == 'link' and attrs.get('rel') == 'canonical':
            self.meta['canonical'] = attrs.get('href', '')
    def handle_data(self, text):
        if self.current is not None:
            self.parts.append(text)
    def handle_endtag(self, tag):
        if tag == 'script' and self.current is not None:
            self.scripts.append((self.current, ''.join(self.parts)))
            self.current = None


def json_documents(page):
    for attrs, text in page.scripts:
        if attrs.get('id') == 'RENDER_DATA':
            text = unquote(text)
        candidates = [text]
        for m in re.finditer(r'(?:window\.)?(?:__INITIAL_STATE__|__APOLLO_STATE__|APOLLO_STATE|__INIT_STATE__|INIT_STATE|_ROUTER_DATA|SSR_HYDRATED_DATA|_SSR_DATA)\s*=\s*', text):
            candidates.append(text[m.end():])
        for candidate in candidates:
            candidate = re.sub(r'("(?:\\.|[^"\\])*")|\b(?:undefined|NaN|Infinity)\b', lambda m: m[1] or 'null', candidate)
            try:
                value, _ = json.JSONDecoder().raw_decode(candidate.lstrip())
                if isinstance(value, (dict, list)):
                    yield value
            except ValueError:
                continue


def walk(value):
    # Iterative traversal with a bound; never evaluate page JavaScript.
    stack, count = [value], 0
    while stack and count < 100000:
        node = stack.pop()
        count += 1
        if isinstance(node, dict):
            yield node
            stack.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            stack.extend(reversed(node))


def first_url(value):
    if isinstance(value, str):
        return value if value.startswith(('https://', 'http://')) else None
    if isinstance(value, list):
        return next((u for v in value if (u := first_url(v))), None)
    if isinstance(value, dict):
        for key in ('url_list', 'urlList', 'url', 'src', 'masterUrl', 'photoUrl'):
            if u := first_url(value.get(key)):
                return u
    return None


def video_entry(url, ident, title, *, width=None, height=None, duration=None, headers=None):
    public_url(url)
    return dict(id=str(ident), title=title, duration=duration, formats=[dict(
        url=url, format_id='source', ext='mp4', vcodec='h264', acodec=None,
        width=width, height=height, http_headers=headers or {})])


def fetch_page(url, crawler=False):
    headers = {'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'} if crawler else None
    response = get_response(url, headers)
    return response.url, Page(response.text)


def threads(url):
    resolved, page = fetch_page(url, crawler=True)
    code = None
    for candidate in (page.meta.get('og:url', ''), page.meta.get('canonical', ''), resolved, url):
        m = re.search(r'/(?:post|t)/([\w-]+)', candidate)
        if m:
            code = m[1]
            break
    if not code:
        raise ValueError('Hãy dùng link Threads đầy đủ dạng @tên/post/mã_bài để xác định đúng bài.')
    posts = [p for document in json_documents(page) for p in walk(document)
             if p.get('code') == code and any(k in p for k in ('video_versions', 'image_versions2', 'carousel_media'))]
    if not posts:
        raise ValueError('Threads chưa trả dữ liệu bài công khai này. Bài có thể yêu cầu đăng nhập hoặc link đã hết hiệu lực.')
    post = max(posts, key=lambda p: len(p.get('carousel_media') or p.get('video_versions') or []))
    caption = (post.get('caption') or {}).get('text') or ''
    info = dict(id=code, title=caption.split('\n')[0][:180] or 'Bài Threads ' + code,
                uploader=(post.get('user') or {}).get('username', ''), description=caption, _images=[], entries=[])
    for i, media in enumerate(post.get('carousel_media') or [post], 1):
        versions = [v for v in media.get('video_versions', []) if first_url(v)]
        images = (media.get('image_versions2') or {}).get('candidates') or []
        cover = max(images, key=lambda f: (f.get('width') or 0) * (f.get('height') or 0), default={})
        if not info.get('thumbnail'):
            info['thumbnail'] = first_url(cover)
        if versions:
            formats = [dict(url=first_url(v), format_id=str(j), ext='mp4', vcodec='h264', acodec=None,
                            width=v.get('width') or media.get('original_width'), height=v.get('height') or media.get('original_height'),
                            http_headers={'Referer': 'https://www.threads.com/'}) for j, v in enumerate(versions)]
            info['entries'].append(dict(id=f'{code}_{i}', title=info['title'], formats=formats))
        elif first_url(cover):
            info['_images'].append(dict(url=first_url(cover), headers={'Referer': 'https://www.threads.com/'}))
    return info


def rednote(url):
    resolved, page = fetch_page(url)
    m = re.search(r'/(?:explore|discovery/item)/([a-fA-F0-9]+)', resolved)
    if not m:
        raise ValueError('Hãy dùng link Chia sẻ mới của đúng bài RedNote, giữ nguyên tham số của link.')
    ident = m[1]
    note = next((n for d in json_documents(page) for n in walk(d) if str(n.get('noteId')) == ident and ('imageList' in n or 'video' in n)), None)
    if not note:
        raise ValueError('RedNote không trả dữ liệu công khai. Hãy lấy link Chia sẻ mới có xsec_token; một số bài cần đăng nhập.')
    info = dict(id=ident, title=note.get('title') or note.get('desc', '')[:100] or 'RedNote ' + ident,
                uploader=(note.get('user') or {}).get('nickname', ''), description=note.get('desc', ''), _images=[], entries=[])
    for image in note.get('imageList') or []:
        candidates = image.get('infoList') or []
        u = first_url(next((c for c in candidates if c.get('imageScene') == 'WB_DFT'), {})) or first_url(image.get('urlDefault')) or first_url(image.get('url'))
        if u:
            if not info.get('thumbnail'):
                info['thumbnail'] = u
            if note.get('type') != 'video':
                info['_images'].append(dict(url=u, headers={'Referer': 'https://www.xiaohongshu.com/'}))
    if note.get('type') == 'video' or note.get('video'):
        formats = []
        for item in walk((note.get('video') or {}).get('media', {})):
            if u := first_url(item.get('masterUrl')):
                formats.append(dict(url=u, format_id=str(len(formats)), ext='mp4', vcodec='h264', acodec=None,
                                    width=item.get('width'), height=item.get('height'), filesize=item.get('size'),
                                    http_headers={'Referer': 'https://www.xiaohongshu.com/'}))
        if formats:
            info['entries'].append(dict(id=ident, title=info['title'], formats=formats))
    return info


def douyin(url):
    resolved, page = fetch_page(url)
    m = re.search(r'/(?:video|note)/(\d+)', resolved)
    ident = m[1] if m else (parse_qs(urlparse(resolved).query).get('modal_id') or parse_qs(urlparse(url).query).get('modal_id') or [None])[0]
    if not ident:
        raise ValueError('Hãy dùng link Chia sẻ một video hoặc album Douyin cụ thể.')
    nodes = [n for d in json_documents(page) for n in walk(d)]
    post = next((n for n in nodes if str(n.get('aweme_id') or n.get('awemeId')) == ident and ('video' in n or 'images' in n)), None)
    if not post:
        # Public official endpoint only; no generated signatures or imported login state.
        endpoint = 'https://www.douyin.com/aweme/v1/web/aweme/detail/?aweme_id=' + ident + '&device_platform=webapp&aid=6383'
        try:
            post = get_response(endpoint, {'Referer': resolved}).json().get('aweme_detail')
        except (ValueError, requests.RequestException):
            post = None
    if not post or str(post.get('aweme_id') or post.get('awemeId')) != ident:
        from douyin_browser import read_public_post
        post = read_public_post(ident)
    info = dict(id=ident, title=post.get('desc') or 'Douyin ' + ident, description=post.get('desc', ''),
                uploader=(post.get('author') or post.get('authorInfo') or {}).get('nickname', ''), _images=[], entries=[])
    for image in post.get('images') or []:
        if u := first_url(image.get('url_list') or image.get('urlList')):
            info['_images'].append(dict(url=u, headers={'Referer': 'https://www.douyin.com/'}))
    video = post.get('video') or {}
    info['duration'] = (video.get('duration') or 0) / 1000
    if not info['_images']:
        formats = []
        for item in video.get('bit_rate') or video.get('bitRateList') or []:
            addr = item.get('play_addr') or item.get('playAddr') or {}
            if u := first_url(addr):
                dimensions = addr if isinstance(addr,dict) else {}
                formats.append(dict(url=u, format_id=str(len(formats)), ext='mp4', vcodec='hevc' if item.get('isH265') else 'h264', acodec=None,
                                    width=dimensions.get('width') or item.get('width'), height=dimensions.get('height') or item.get('height'), tbr=(item.get('bit_rate') or item.get('bitRate') or 0) / 1000,
                                    filesize=item.get('dataSize'),
                                    http_headers={'Referer': 'https://www.douyin.com/'}))
        if not formats and (u := first_url(video.get('play_addr') or video.get('playAddr'))):
            formats = video_entry(u, ident, info['title'],width=video.get('width'),height=video.get('height'))['formats']
        if formats:
            info['entries'].append(dict(id=ident, title=info['title'], duration=(video.get('duration') or 0) / 1000, formats=formats))
    info['thumbnail'] = first_url(video.get('cover')) or first_url(video.get('coverUrlList')) or next((a['url'] for a in info['_images']), '')
    return info


def kuaishou(url):
    resolved, page = fetch_page(url)
    m = re.search(r'/(?:short-video|photo|f)/(\w+)', resolved)
    ident = m[1] if m else (parse_qs(urlparse(resolved).query).get('photoId') or [None])[0]
    if not ident:
        raise ValueError('Hãy dùng link Chia sẻ mới của một video Kuaishou.')
    nodes = [n for d in json_documents(page) for n in walk(d)]
    photo = next((n for n in nodes if str(n.get('id') or n.get('photoId')) == ident and n.get('photoUrl')), None)
    if not photo:
        raise ValueError('Kuaishou không cung cấp luồng video trong trang công khai này. Hãy thử link Chia sẻ mới từ ứng dụng.')
    title = photo.get('caption') or 'Kuaishou ' + ident
    entry = video_entry(photo['photoUrl'], ident, title, width=photo.get('width'), height=photo.get('height'), headers={'Referer': 'https://www.kuaishou.com/'})
    return dict(id=ident, title=title, thumbnail=photo.get('coverUrl'), entries=[entry])


def shopee(url):
    resolved, page = fetch_page(url)
    q = parse_qs(urlparse(resolved).query)
    m = re.search(r'(?:-i\.|/product/)(\d+)[./](\d+)', resolved)
    shop = m[1] if m else (q.get('shopid') or [None])[0]
    item = m[2] if m else (q.get('itemid') or [None])[0]
    if not shop or not item:
        raise ValueError('Hãy dùng link video sản phẩm Shopee hoặc trang sản phẩm đầy đủ.')
    documents = list(json_documents(page))
    try:
        data = get_response(f'https://shopee.vn/api/v4/item/get?itemid={item}&shopid={shop}', {'Referer': resolved}).json()
        product = data.get('data') or {}
        if isinstance(product, dict) and str(product.get('itemid')) == item:
            documents.append(product)
    except (requests.RequestException, ValueError):
        pass
    product = next((n for d in documents for n in walk(d) if str(n.get('itemid') or n.get('item_id')) == item and (n.get('video_info_list') or n.get('video_info'))), None)
    if not product:
        raise ValueError('Shopee chưa trả video công khai của sản phẩm. Kênh này là best effort; hãy thử link Chia sẻ sản phẩm đầy đủ.')
    entries = []
    for video in product.get('video_info_list') or [product.get('video_info') or {}]:
        for node in walk(video):
            if u := first_url(node.get('url') or node.get('video_url')):
                entries.append(video_entry(u, f'{item}_{len(entries)+1}', product.get('name') or 'Shopee ' + item,
                                           width=node.get('width'), height=node.get('height'), headers={'Referer': 'https://shopee.vn/'}))
                break
    return dict(id=item, title=product.get('name') or 'Shopee ' + item, entries=entries)


def gallery(url):
    result = subprocess.run([sys.executable, '-m', 'gallery_dl', '--config-ignore', '--dump-json',
        '--range', '1-100', '--http-timeout', '15', '-o', 'retries=1', '-o', 'sleep-request=0',
        '-o', 'tiktok.audio=false', url], capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=75, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        messages = json.loads(result.stdout)
    except ValueError:
        raise ValueError('Không đọc được album công khai từ nền tảng. Bài có thể yêu cầu đăng nhập.')
    info = dict(id='post', title='', _images=[], entries=[])
    for message in messages:
        if message[0] != 3:
            continue
        u, meta = message[1], message[2]
        if not u.startswith(('https://', 'http://')):
            continue
        info['id'] = str(meta.get('post_id') or meta.get('id') or meta.get('media_id') or info['id'])
        info['title'] = info['title'] or meta.get('title') or meta.get('description') or meta.get('caption') or 'Bài đăng ' + info['id']
        info['uploader'] = meta.get('username') or meta.get('user') or ''
        if not isinstance(info['uploader'], str):
            info['uploader'] = str(info['uploader'].get('username', ''))
        ext = str(meta.get('extension', '')).lower()
        headers = {'Referer': url}
        if meta.get('type') == 'image' or ext in ('jpg', 'jpeg', 'png', 'webp', 'avif'):
            info['_images'].append(dict(url=u, headers=headers))
            info.setdefault('thumbnail', u)
        elif meta.get('type') == 'video' or ext in ('mp4', 'webm'):
            info['entries'].append(video_entry(u, str(len(info['entries']) + 1), str(info['title'])[:200],
                                               width=meta.get('width'), height=meta.get('height'), headers=headers))
    return info


def extract_media(url, options):
    platform = detect_platform(url)
    pid = platform['id']
    if pid == 'facebook':
        from facebook_native import extract_facebook
        info = extract_facebook(url)
        info['_platform'] = pid
        return info
    errors = []
    # Prefer platform data for photo posts and platforms lacking yt-dlp extractors.
    custom = {'threads': threads, 'rednote': rednote, 'kuaishou': kuaishou, 'shopee': shopee}
    attempts = []
    if pid in custom:
        attempts.append(lambda: custom[pid](url))
    if pid == 'douyin':
        attempts.append(lambda: douyin(url))
    if pid == 'tiktok' and '/photo/' in url:
        attempts.append(lambda: gallery(url))
    def ytdlp():
        with YoutubeDL(options) as ydl:
            return ydl.extract_info(url, download=False)
    if pid not in ('threads', 'kuaishou', 'shopee'):
        attempts.append(ytdlp)
    if pid in ('tiktok', 'instagram', 'weibo'):
        attempts.append(lambda: gallery(url))
    for attempt in attempts:
        try:
            info = attempt()
            if not info:
                continue
            if info.get('_type') in ('playlist', 'multi_video') and pid not in ('instagram', 'threads'):
                raise ValueError('Hãy dán link một bài / video cụ thể, không phải trang cá nhân hay playlist.')
            if info.get('formats') or info.get('entries') or info.get('_images'):
                info['_platform'] = pid
                return info
        except Exception as exc:
            errors.append(str(exc))
    if pid == 'youtube' and errors:
        raise ValueError(errors[0])
    if pid == 'douyin' and errors:
        raise ValueError(errors[0])
    # Name the real cause when the extractor reported one, instead of a generic message.
    joined = ' '.join(errors).lower()
    reasons = [
        (('age-restricted', 'age restricted', 'confirm your age', 'inappropriate for some users'),
         'bài này bị giới hạn độ tuổi (18+), nền tảng yêu cầu đăng nhập mới xem được nên ứng dụng không tải được.'),
        (('private', 'only available for registered', 'login required', 'log in', 'requires authentication', 'cookies'),
         'bài này riêng tư hoặc yêu cầu đăng nhập, ứng dụng chỉ tải được nội dung công khai.'),
        (('not available in your country', 'geo restrict', 'geo-restrict', 'not available in your region'),
         'bài này bị chặn theo khu vực.'),
        (('removed', 'deleted', 'no longer available', 'does not exist', 'not found', 'http error 404'),
         'bài này đã bị xóa hoặc link không còn tồn tại.'),
    ]
    for i, (keys, text) in enumerate(reasons):
        if any(k in joined for k in keys):
            raise ValueError(f"{platform['name']}: {text}")
    hint = platform['note']
    raise ValueError(f"{platform['name']}: chưa lấy được nội dung công khai từ link này. {hint}")
