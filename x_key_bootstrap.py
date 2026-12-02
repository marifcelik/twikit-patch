#!/usr/bin/env python3
"""X client-transaction anahtar malzemesini YEREL makinede üretir.

X, veri merkezi IP'lerine ana sayfayı budanmış (~46 KB, ondemand.s ve
loading-x-anim SVG'leri yok) servis ediyor; bu yüzden twikit'in
ClientTransaction.init'i sunucuda "Couldn't get key from the page source"
ile ölüyor. Yerel konut IP'sinde tam sayfa (~317 KB) geldiği için init
burada çalışır. Bu betik init'i tek bir zararsız istekle tetikler ve
sonucu crawl/x_key.json'a (chmod 600) yazar. Sunucu tarafı
scripts/x_key_patch.py bu dosyayı ağ isteği yerine yükler.

Kullanım:
    python3 crawl/x_key_bootstrap.py [--cookies crawl/cookies.json]
                                     [--out crawl/x_key.json]

Cookie ve anahtar DEĞERLERİ asla ekrana basılmaz; sadece şekil/uzunluk.
"""
import argparse
import asyncio
import base64
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import twikit
import twikit_patch  # noqa: F401  (KEY_BYTE indeksleri: güncel iki-eşlemeli webpack biçimi)
from twikit import Client
from twikit.x_client_transaction import transaction


def dump_state(ct):
    if not (ct.key and ct.animation_key
            and ct.DEFAULT_ROW_INDEX is not None
            and ct.DEFAULT_KEY_BYTES_INDICES):
        raise SystemExit('HATA: init anahtar malzemesi üretmedi (budanmış sayfa?)')
    indices = ct.DEFAULT_KEY_BYTES_INDICES
    if isinstance(indices, dict):  # JSON için int anahtarlar string'e
        indices = {str(k): int(v) for k, v in indices.items()}
    else:
        indices = [int(i) for i in indices]
    key_bytes = [int(b) for b in ct.key_bytes]
    if key_bytes != list(base64.b64decode(ct.key)):
        raise SystemExit('HATA: key_bytes, key ile tutarsız')
    return {
        'ts': int(time.time()),
        'twikit_version': getattr(twikit, '__version__', 'unknown'),
        'DEFAULT_ROW_INDEX': int(ct.DEFAULT_ROW_INDEX),
        'DEFAULT_KEY_BYTES_INDICES': indices,
        'key': ct.key,
        'key_bytes': key_bytes,
        'animation_key': ct.animation_key,
    }


def roundtrip_check(state):
    """Yazılan JSON'ın twikit nesnesine geri yüklenebildiğini doğrula."""
    ct = transaction.ClientTransaction()
    ct.DEFAULT_ROW_INDEX = state['DEFAULT_ROW_INDEX']
    idx = state['DEFAULT_KEY_BYTES_INDICES']
    ct.DEFAULT_KEY_BYTES_INDICES = (
        [int(k) for k in sorted(idx, key=int)] if isinstance(idx, dict)
        else [int(i) for i in idx])
    ct.key = state['key']
    ct.key_bytes = state['key_bytes']
    ct.animation_key = state['animation_key']
    tid = ct.generate_transaction_id(method='GET', path='/i/api/graphql/test/UserByScreenName')
    if not tid:
        raise SystemExit('HATA: geri yüklenen durum transaction-id üretemedi')


async def run(cookies_path, out_path):
    client = Client('tr-TR')
    client.set_cookies(json.loads(Path(cookies_path).read_text()))
    # Tek zararsız istek: Client.request, home_page_response boş olduğu için
    # ClientTransaction.init'i (ana sayfa + ondemand.s) çalıştırır.
    user = await client.get_user_by_screen_name('elonmusk')
    print(f'doğrulama isteği OK: @{user.screen_name} id={user.id} '
          f'followers={user.followers_count}')
    state = dump_state(client.client_transaction)
    roundtrip_check(state)
    fd = os.open(str(out_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(state, f, indent=2)
        f.write('\n')
    os.chmod(out_path, 0o600)
    idx = state['DEFAULT_KEY_BYTES_INDICES']
    print(f'yazıldı: {out_path} (600)')
    print(f'  twikit={state["twikit_version"]} ts={state["ts"]}')
    print(f'  DEFAULT_ROW_INDEX={state["DEFAULT_ROW_INDEX"]} '
          f'DEFAULT_KEY_BYTES_INDICES={idx}')
    print(f'  key: {len(state["key"])} chars, key_bytes: {len(state["key_bytes"])} bytes, '
          f'animation_key: {len(state["animation_key"])} chars')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cookies', default=str(HERE / 'cookies.json'))
    ap.add_argument('--out', default=str(HERE / 'x_key.json'))
    args = ap.parse_args()
    asyncio.run(run(args.cookies, args.out))


if __name__ == '__main__':
    main()