"""Local cookie store so yt-dlp can use the user's own logged-in session.

Only cookies for the platform's own domains are kept, so they are never sent elsewhere.
The file stays on this machine (cookies/<platform>.txt) and can be removed from the UI.
"""
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / 'cookies'

SUPPORTED = {
    'facebook': dict(name='Facebook', domains=('facebook.com',), login=('c_user', 'xs')),
}


def path(platform):
    return FOLDER / f'{platform}.txt'


def _domain_ok(domain, allowed):
    d = domain.lower().lstrip('.')
    if d.startswith('#httponly_'):
        d = d[len('#httponly_'):].lstrip('.')
    return any(d == a or d.endswith('.' + a) for a in allowed)


def save(platform, text):
    """Validate a Netscape cookies.txt export and keep only the platform's cookies."""
    spec = SUPPORTED.get(platform)
    if not spec:
        raise ValueError('Nền tảng này chưa hỗ trợ nạp cookies.')
    if not isinstance(text, str) or not text.strip():
        raise ValueError('File cookies trống.')
    kept, names = [], set()
    for line in text.splitlines():
        line = line.rstrip('\r')
        if not line or (line.startswith('#') and not line.lower().startswith('#httponly_')):
            continue
        parts = line.split('\t')
        if len(parts) != 7:
            continue
        if _domain_ok(parts[0], spec['domains']):
            kept.append(line)
            names.add(parts[5])
    if not kept:
        raise ValueError('Không thấy cookies của ' + spec['name'] + ' trong file. Hãy xuất cookies ở định dạng Netscape (cookies.txt) khi đang mở ' + spec['name'] + '.')
    missing = [n for n in spec['login'] if n not in names]
    if missing:
        raise ValueError('File chưa có phiên đăng nhập ' + spec['name'] + '. Hãy đăng nhập ' + spec['name'] + ' trên trình duyệt rồi xuất lại cookies.')
    FOLDER.mkdir(exist_ok=True)
    target = path(platform)
    temp = target.with_suffix('.tmp')
    temp.write_text('# Netscape HTTP Cookie File\n' + '\n'.join(kept) + '\n', encoding='utf-8')
    temp.replace(target)
    return status()


def clear(platform):
    if platform not in SUPPORTED:
        raise ValueError('Nền tảng không hợp lệ.')
    path(platform).unlink(missing_ok=True)
    return status()


def status():
    out = {}
    for pid, spec in SUPPORTED.items():
        p = path(pid)
        out[pid] = dict(name=spec['name'], active=p.is_file(),
                        updated=time.strftime('%d/%m/%Y %H:%M', time.localtime(p.stat().st_mtime)) if p.is_file() else None)
    return out


def file_for(url_or_platform):
    """Cookie file to use for a URL / platform id, or None."""
    s = str(url_or_platform or '').lower()
    for pid, spec in SUPPORTED.items():
        if (s == pid or any(d in s for d in spec['domains']) or (pid == 'facebook' and 'fb.watch' in s)) and path(pid).is_file():
            return str(path(pid))
    return None
