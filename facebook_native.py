"""App-owned Facebook extraction and transfer. No yt-dlp or downloader services."""
import html
import json
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urlparse

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36'


def video_id(url):
    p = urlparse(url)
    m = re.search(r'/(?:reels?|videos)/(?:[^/]+/)?(\d+)(?:/|$)', p.path)
    value = m[1] if m else (parse_qs(p.query).get('v') or [None])[0]
    return value if value and value.isdigit() else None


def media_url(value):
    if not isinstance(value, str):
        return None
    value = html.unescape(value)
    p = urlparse(value)
    host = (p.hostname or '').lower()
    if (p.scheme == 'https' and not p.username and not p.password and p.port is None
            and any(host == d or host.endswith('.' + d) for d in ('fbcdn.net', 'facebook.com', 'fbsbx.com'))):
        return value
    return None


def nodes(value):
    stack, count = [value], 0
    while stack and count < 100000:
        value = stack.pop()
        count += 1
        if isinstance(value, dict):
            yield value
            stack.extend(reversed(list(value.values())))
        elif isinstance(value, list):
            stack.extend(reversed(value))
        elif isinstance(value, str) and value.lstrip().startswith(('{', '[')):
            try:
                stack.append(json.loads(value))
            except ValueError:
                pass


def manifest_formats(xml):
    """Parse complete single-file DASH streams; ignore DRM and segment templates."""
    if not isinstance(xml, str) or len(xml) > 4 * 1024 * 1024 or '<!DOCTYPE' in xml.upper():
        return []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    ns = {'m': 'urn:mpeg:dash:schema:mpd:2011'}
    result = []
    for adaptation in root.findall('.//m:AdaptationSet', ns):
        for rep in adaptation.findall('m:Representation', ns):
            if any(parent.find('m:' + tag, ns) is not None for parent in (adaptation, rep)
                   for tag in ('ContentProtection', 'SegmentTemplate', 'SegmentList')):
                continue
            base = rep.find('m:BaseURL', ns)
            url = media_url(base.text) if base is not None else None
            mime = rep.get('mimeType') or adaptation.get('mimeType', '')
            if not url or mime not in ('video/mp4', 'audio/mp4'):
                continue
            audio = mime.startswith('audio/')
            codec = rep.get('codecs') or adaptation.get('codecs') or ('aac' if audio else 'h264')
            result.append(dict(url=url, format_id='dash-' + str(rep.get('id', len(result))),
                ext='m4a' if audio else 'mp4', vcodec='none' if audio else codec,
                acodec=codec if audio else 'none', protocol='https',
                width=int(rep.get('width') or adaptation.get('width') or 0) or None,
                height=int(rep.get('height') or adaptation.get('height') or 0) or None,
                tbr=int(rep.get('bandwidth') or 0) / 1000))
    return result


def parse_documents(documents, ident, source_url, metadata=None):
    matches = [n for doc in documents for n in nodes(doc)
               if str(n.get('id') or n.get('video_id') or n.get('videoId') or '') == ident]
    info = dict(id=ident, title='Facebook ' + ident, formats=[], webpage_url=source_url,
                _facebook_native=True, _extractor='facebook-native',
                http_headers={'User-Agent': UA, 'Referer': source_url})
    seen = set()
    for node in matches:
        # Never collect media recursively from a matching story: its children may
        # include recommendations with completely different video identities.
        title = node.get('title')
        if isinstance(title, dict):
            title = title.get('text')
        if title:
            info['title'] = str(title)
        story = node.get('creation_story') or {}
        message = story.get('message') if isinstance(story, dict) else None
        if isinstance(message, dict) and message.get('text'):
            info['title'] = message['text'][:200]
        owner = node.get('owner') or {}
        if isinstance(owner, dict) and owner.get('name'):
            info['uploader'] = owner['name']
        duration = node.get('playable_duration_in_ms')
        if isinstance(duration, (int, float)):
            info['duration'] = duration / 1000
        elif isinstance(node.get('playable_duration'), (int, float)):
            info['duration'] = node['playable_duration']
        thumb = node.get('preferred_thumbnail') or {}
        image = thumb.get('image') if isinstance(thumb, dict) else None
        if isinstance(image, dict) and media_url(image.get('uri')):
            info['thumbnail'] = image['uri']
        containers = [node] + [node[k] for k in ('videoDeliveryLegacyFields', 'videoDeliveryResponseFragment')
                               if isinstance(node.get(k), dict)]
        for data in containers:
            if data.get('id') and str(data['id']) != ident:
                continue
            formats = manifest_formats(data.get('dash_manifest_xml_string') or data.get('dash_manifest'))
            for key, note in [('browser_native_hd_url', 'HD'), ('playable_url_quality_hd', 'HD'),
                              ('browser_native_sd_url', 'SD'), ('playable_url', 'SD'), ('hd_src', 'HD'), ('sd_src', 'SD')]:
                if url := media_url(data.get(key)):
                    formats.append(dict(url=url, format_id='mp4-' + note.lower(), ext='mp4',
                        vcodec='h264', acodec=None, protocol='https', format_note=note))
            progressive = data.get('progressive_urls') or []
            for item in progressive if isinstance(progressive, list) else []:
                if not isinstance(item, dict) or not (url := media_url(item.get('progressive_url'))):
                    continue
                meta = item.get('metadata') or {}
                formats.append(dict(url=url, format_id='mp4-' + str(meta.get('quality') or len(formats)),
                    ext='mp4', vcodec='h264', acodec=None, protocol='https',
                    width=meta.get('width'), height=meta.get('height')))
            for fmt in formats:
                if fmt['url'] in seen:
                    continue
                seen.add(fmt['url'])
                fmt['format_id'] += '-' + str(len(info['formats']))
                info['formats'].append(fmt)
    if not info['formats']:
        return None
    metadata = metadata or {}
    if info['title'] == 'Facebook ' + ident and metadata.get('og:title'):
        info['title'] = metadata['og:title']
    info.setdefault('thumbnail', media_url(metadata.get('og:image')) or '')
    return info


def parse_page(text, ident, url):
    from platforms import Page, json_documents
    page = Page(text)
    return parse_documents(json_documents(page), ident, url, page.meta)


def extract_facebook(url):
    from platforms import get_response
    from facebook_browser import extract_public_facebook
    ident = video_id(url)
    if not ident:
        response = get_response(url, {'User-Agent': UA})
        ident = video_id(response.url)
        if not ident:
            from platforms import Page
            page = Page(response.text)
            ident = video_id(page.meta.get('canonical') or page.meta.get('og:url') or '')
        if ident and (info := parse_page(response.text, ident, url)):
            return info
    if not ident:
        raise ValueError('Chưa xác định được video từ link chia sẻ Facebook. Hãy dùng link Reel/video gốc.')
    canonical = 'https://www.facebook.com/watch/?v=' + ident
    try:
        response = get_response(canonical, {'User-Agent': UA})
        if info := parse_page(response.text, ident, canonical):
            return info
    except Exception:
        pass  # Browser playback data may be missing from initial HTML.
    try:
        return extract_public_facebook(canonical, ident)
    except Exception as native_error:
        from facebook_provider import extract_fdown
        try:
            return extract_fdown('https://www.facebook.com/reel/' + ident, ident)
        except Exception as provider_error:
            raise ValueError(str(native_error) + ' ' + str(provider_error)) from provider_error


def download(info, selector, folder, mode, report, cancelled):
    from platforms import get_response
    formats = {f['format_id']: f for f in info['formats']}
    selected = [formats[key] for key in selector.split('+')]
    paths = []
    staging = folder / ('Facebook-' + info['id'] + '.processing.' + mode)
    try:
        for i, fmt in enumerate(selected):
            if cancelled():
                raise RuntimeError('Đã dừng theo yêu cầu.')
            from facebook_provider import provider_url
            is_provider = info.get('_provider') == 'fdown'
            url = provider_url(fmt['url']) if is_provider else media_url(fmt['url'])
            if not url:
                raise ValueError('Luồng tải không thuộc Facebook/CDN.')
            path = folder / ('stream-' + str(i) + '.' + fmt['ext'])
            temp = path.with_suffix(path.suffix + '.part')
            paths.append(path)
            with get_response(url, info.get('http_headers'), stream=True) as response:
                if media_url(response.url) is None and not (is_provider and provider_url(response.url, redirected=True)):
                    raise ValueError('Nguồn tải chuyển hướng ra ngoài Facebook/CDN.')
                ct = response.headers.get('Content-Type', '').lower()
                if 'text/' in ct or 'json' in ct or 'html' in ct:
                    raise ValueError('Facebook trả trang lỗi thay vì video. Hãy phân tích lại link.')
                total, length = int(response.headers.get('Content-Length') or 0), 0
                with temp.open('wb') as out:
                    for chunk in response.iter_content(256 * 1024):
                        if cancelled():
                            raise RuntimeError('Đã dừng theo yêu cầu.')
                        if not chunk:
                            continue
                        out.write(chunk)
                        length += len(chunk)
                        percent = (i + (min(length / total, 1) if total else 0)) * 90 / len(selected)
                        report(status='downloading', percent=round(percent, 1),
                            stage='Đang tải qua FDown dự phòng' if is_provider else 'Đang tải trực tiếp ' + ('âm thanh' if fmt.get('vcodec') == 'none' else 'video') + ' từ Facebook')
                if not length or (total and length != total):
                    raise ValueError('Luồng Facebook tải chưa đầy đủ. Hãy thử lại.')
            temp.replace(path)
        report(status='processing', percent=92, stage='Đang ghép / chuyển đổi bằng FFmpeg')
        args = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y']
        for path in paths:
            args += ['-i', str(path)]
        if mode == 'mp3':
            audio = next((i for i, f in enumerate(selected) if f.get('vcodec') == 'none'), 0)
            args += ['-map', str(audio) + ':a:0', '-vn', '-c:a', 'libmp3lame', '-b:a', '192k']
        elif mode == 'm4a':
            args += ['-map', '0:a:0', '-vn', '-c:a', 'copy']
        elif len(paths) > 1:
            args += ['-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', '-movflags', '+faststart']
        else:
            args += ['-map', '0:v:0', '-map', '0:a:0?', '-c', 'copy', '-movflags', '+faststart']
        args.append(str(staging))
        with (folder / 'ffmpeg-error.txt').open('w', encoding='utf-8') as log:
            proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=log,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                deadline = time.monotonic() + 1800
                while proc.poll() is None:
                    if cancelled() or time.monotonic() > deadline:
                        raise RuntimeError('Đã dừng theo yêu cầu.' if cancelled() else 'Ghép video quá thời gian cho phép.')
                    time.sleep(.2)
                if proc.returncode:
                    raise RuntimeError('Không ghép được luồng Facebook. Hãy phân tích lại link và thử lại.')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if not staging.is_file() or not staging.stat().st_size:
            raise RuntimeError('Facebook chưa trả về tệp phát được.')
        output = folder / ('Facebook-' + info['id'] + '.' + mode)
        staging.replace(output)
        return [output]
    finally:
        for path in paths:
            path.unlink(missing_ok=True)
            path.with_suffix(path.suffix + '.part').unlink(missing_ok=True)
        staging.unlink(missing_ok=True)
