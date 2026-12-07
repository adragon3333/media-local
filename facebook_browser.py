"""Collect Facebook public playback data in an isolated anonymous browser."""
import json
import threading
from urllib.parse import quote

LOCK = threading.Lock()


def extract_public_facebook(url, ident):
    from playwright.sync_api import sync_playwright
    from facebook_native import UA, parse_page, parse_documents
    with LOCK, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        gated = False
        try:
            context = browser.new_context(locale='en-US', viewport={'width':1280, 'height':900}, user_agent=UA)
            page = context.new_page()
            documents = []
            def receive(response):
                if '/api/graphql/' not in response.url:
                    return
                try:
                    text = response.text()
                    if len(text) > 16 * 1024 * 1024:
                        return
                    for line in text.removeprefix('for (;;);').splitlines():
                        try:
                            documents.append(json.loads(line))
                        except ValueError:
                            pass
                except Exception:
                    pass
            page.on('response', receive)
            routes = [url, 'https://www.facebook.com/plugins/video.php?href=' + quote('https://www.facebook.com/reel/' + ident, safe='')]
            for route in routes:
                documents.clear()
                try:
                    page.goto(route, wait_until='domcontentloaded', timeout=25000)
                    for _ in range(8):
                        page.wait_for_timeout(500)
                        text = page.content()
                        info = parse_page(text, ident, url) or parse_documents(documents, ident, url)
                        if info:
                            return info
                        gated |= '"is_age_gated":true' in text or 'Log in to view this 18+' in text
                except Exception:
                    continue
            reason = 'Phiên truy cập hiện nhận màn hình yêu cầu đăng nhập từ Facebook.' if gated else 'Chưa tìm thấy dữ liệu phát của đúng video trong phản hồi Facebook.'
            raise ValueError('Bộ tải Facebook trực tiếp chưa lấy được luồng video này. ' + reason)
        finally:
            browser.close()
