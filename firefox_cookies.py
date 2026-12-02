"""Firefox profilindeki x.com cookie'lerini cookies.json'a çıkarır.

Cookie'ler eskidiğinde (Unauthorized hatası) Firefox'ta x.com'a giriş
yapıp bu scripti tekrar çalıştırın.
"""

import configparser
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

FIREFOX_DIR = Path.home() / '.mozilla/firefox'
NAMES = ('auth_token', 'ct0', 'twid', 'guest_id', 'guest_id_ads',
         'guest_id_marketing', 'personalization_id', '__cuid')
OUT = Path(__file__).parent / 'cookies.json'


def profile_dirs():
    config = configparser.ConfigParser()
    config.read(FIREFOX_DIR / 'installs.ini')
    for section in config.sections():
        default = config[section].get('Default')
        if default:
            yield FIREFOX_DIR / default


def extract(db_path):
    with tempfile.NamedTemporaryFile(suffix='.sqlite', delete=False) as tmp:
        shutil.copy(db_path, tmp.name)
    try:
        con = sqlite3.connect(tmp.name)
        rows = con.execute("SELECT name, value FROM moz_cookies WHERE host='.x.com'").fetchall()
        con.close()
    finally:
        os.unlink(tmp.name)
    return {name: value for name, value in rows if name in NAMES}


def main():
    best = {}
    for profile in profile_dirs():
        db_path = profile / 'cookies.sqlite'
        if not db_path.exists():
            continue
        cookies = extract(db_path)
        if 'auth_token' in cookies and 'ct0' in cookies and len(cookies) > len(best):
            best = cookies
    if 'auth_token' not in best:
        raise SystemExit('x.com auth_token bulunamadı; Firefox\'ta x.com\'a giriş yapın.')
    OUT.write_text(json.dumps(best, indent=2))
    os.chmod(OUT, 0o600)
    print(f'{len(best)} cookie -> {OUT}')


if __name__ == '__main__':
    main()