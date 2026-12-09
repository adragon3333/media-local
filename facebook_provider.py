"""User-authorized FDown fallback for Facebook links the native adapter cannot read."""
import re
import threading
from urllib.parse import urlparse

LOCK = threading.Lock()


def provider_url(url, *, redirected=False):
    if not isinstance(url, str):
        return None
    p = urlparse(url)
    allowed = (p.hostname == 'fdown.vn' and p.path.startswith('/media/stream/')) or (
        redirected and p.hostname == 'dl.fdown.vn' and p.path.startswith('/s/'))
    if (p.scheme == 'https' and allowed and p.port is None and not p.username and not p.password):
        return url
    return None


def extract_fdown(url, ident):
    from playwright.sync_api import sync_playwright
    from facebook_native import UA
    with LOCK, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        try:
            context = browser.new_context(user_agent=UA)
            page = context.new_page()
            page.goto('https://fdown.vn', wait_until='domcontentloaded', timeout=30000)
            page.locator('#fb-url').fill(url)
            page.locator('#btn-download').click()
            page.locator('.media-item a.btn-download').first.wait_for(timeout=45000)
            rows = page.locator('.media-item').evaluate_all('rows => rows.map(r => ({text:r.innerText, url:r.querySelector("a.btn-download")?.href}))')
            formats = []
            for row in rows:
                if not provider_url(row.get('url')):
                    continue
                match = re.search(r'(\d+)P', row['text'], re.I)
                if not match:
                    continue
                quality = int(match[1])
                formats.append(dict(format_id='fdown-' + str(quality), url=row['url'], ext='mp4',
                    vcodec='h264', acodec=None, protocol='https', height=quality,
                    format_note='FDown dự phòng'))
            if not formats:
                raise ValueError('FDown chưa cung cấp tệp tải trực tiếp cho link này.')
            return dict(id=ident, title='Facebook ' + ident, formats=formats, webpage_url=url,
                _facebook_native=True, _provider='fdown',
                _provider_warning='Đang dùng FDown dự phòng vì bộ tải Facebook trực tiếp chưa lấy được luồng. Link đã được gửi tới FDown để xử lý.',
                http_headers={'User-Agent': UA, 'Referer': 'https://fdown.vn/'})
        except Exception as exc:
            raise ValueError('FDown dự phòng chưa xử lý được link này. Hãy thử lại sau.') from exc
        finally:
            browser.close()
