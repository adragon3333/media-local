"""Read public Douyin page data in an isolated, anonymous browser context."""
import json
import threading
import time

LOCK = threading.Lock()


def read_public_post(ident):
    from playwright.sync_api import sync_playwright
    from platforms import Page, json_documents, walk
    def find(doc):
        return next((n for n in walk(doc) if str(n.get('aweme_id') or n.get('awemeId') or '') == ident
                     and (n.get('video') or n.get('images'))), None)
    with LOCK, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        try:
            context = browser.new_context(locale='zh-CN', viewport={'width':1280,'height':900}, user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36')
            page = context.new_page()
            found = []
            def on_response(response):
                if '/aweme/v1/web/aweme/detail/' in response.url and response.status == 200:
                    try:
                        post = find(response.json())
                        if post:
                            found.append(post)
                    except Exception:
                        pass
            page.on('response',on_response)
            page.goto('https://www.douyin.com/jingxuan?modal_id='+ident, wait_until='domcontentloaded', timeout=30000)
            until = time.monotonic()+35
            while time.monotonic()<until:
                if found:
                    return found[-1]
                for doc in json_documents(Page(page.content())):
                    if post := find(doc):
                        return post
                text=page.locator('body').inner_text(timeout=5000)
                if any(marker in text for marker in ('请完成安全验证','拖动滑块','滑动验证','验证后继续访问')):
                    raise ValueError('Douyin yêu cầu xác minh người dùng. Hãy mở video trong trình duyệt và thử lại bằng link Chia sẻ mới.')
                page.wait_for_timeout(1000)
            raise ValueError('Douyin chưa trả dữ liệu video trong phiên công khai. Video có thể yêu cầu đăng nhập hoặc bị giới hạn truy cập.')
        finally:
            browser.close()
