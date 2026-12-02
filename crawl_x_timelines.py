"""X timeline çekimi — faz 2 (eğitim metni).

    python3 crawl_x_timelines.py --pilot          # 16 tip x 50 = 800 kullanıcı
    python3 crawl_x_timelines.py                  # tamamı
    python3 crawl_x_timelines.py --shard 1/3      # çoklu makine/hesap

Manifest bazlı resume: data/raw/x/manifest_x.csv. Kullanıcı başına
data/raw/x/timelines/<user_id>.jsonl. Adaptif duruş: >=60 TR tweet ve
>=4500 karakter (faz 3 beyan silme payı) veya 8 sayfa tavanı.
"""

import argparse
import asyncio
import csv
import json
import random
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from twikit import Client, errors

import twikit_patch
try:
    import x_key_patch
except ImportError:
    pass
import discover_x_mbti as disc

BASE = Path(__file__).parent.parent / 'data/raw/x'
TL_DIR = BASE / 'timelines'
MANIFEST = BASE / 'manifest_x.csv'
CLEARANCE = Path(__file__).parent.parent / 'x_clearance.py'
CF_JAR = Path(__file__).parent / 'cf_cookies_x.json'
FIELDS = ['user_id', 'screen_name', 'mbti', 'status', 'orig_tr_tweets',
          'total_chars', 'pages', 'finished_at']


def load_manifest():
    if MANIFEST.exists():
        with MANIFEST.open(encoding='utf-8') as f:
            return {r['user_id']: r for r in csv.DictReader(f)}
    return {}


def save_manifest(rows):
    with MANIFEST.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows.values())


def select_users(per_type, shard, types=None):
    disc.rebuild()
    by_type = {}
    for rec in disc.users.values():
        if disc.THIRD_PERSON.search(rec['source_text']):
            continue
        by_type.setdefault(rec['mbti'], []).append(rec)
    picked = []
    for tip in (types or disc.MBTI):
        group = sorted(by_type.get(tip, []), key=lambda r: r['user_id'])
        if shard:
            idx, total = shard
            group = [r for i, r in enumerate(group) if i % total == idx - 1]
        picked.extend(group[:per_type] if per_type else group)
    return picked


def apply_clearance(client):
    if CF_JAR.exists():
        jar = json.loads(CF_JAR.read_text())
        client.set_cookies({c['name']: c['value'] for c in jar['cookies']})
        client._user_agent = jar['ua']
        client.http.headers['User-Agent'] = jar['ua']


def ensure_clearance(client):
    if CLEARANCE.exists():
        subprocess.run([sys.executable, str(CLEARANCE), 'test'], check=False)
        apply_clearance(client)


async def fetch_timeline(client, uid, cursor, tweet_type='Replies'):
    cooldowns = iter((60, 120, 300, 900, 900))
    clearance_tries = 0
    while True:
        try:
            return await client.get_user_tweets(uid, tweet_type, count=20, cursor=cursor)
        except errors.TooManyRequests as exc:
            wait = max(exc.rate_limit_reset - time.time(), 0) + 5 if exc.rate_limit_reset else 900
            print(f'  429: {wait:.0f} sn soğuma')
            await asyncio.sleep(wait)
        except (errors.NotFound, httpx.TransportError, KeyError, errors.ServerError) as exc:
            wait = next(cooldowns, None)
            if wait is None:
                raise
            print(f'  {type(exc).__name__}: {wait} sn soğuma')
            await asyncio.sleep(wait)
        except errors.Unauthorized:
            raise SystemExit('Cookie eskidi: python3 crawl/firefox_cookies.py çalıştırıp tekrar başlat.')
        except Exception as exc:
            challenge = isinstance(exc, errors.Forbidden) or 'page source' in str(exc).lower()
            clearance_tries += 1
            if not challenge or clearance_tries > 3 or not CLEARANCE.exists():
                raise
            print(f'  challenge ({clearance_tries}/3): clearance yenileniyor')
            ensure_clearance(client)


def keep(tweet, uid):
    if tweet.user is None or tweet.user.id != uid:
        return None
    text = tweet.text or ''
    if text.startswith('RT @') or len(text) < 15:
        return None
    return {'id': tweet.id, 'created_at': tweet.created_at, 'text': text,
            'lang': tweet.lang, 'user_id': tweet.user.id,
            'is_reply': bool(tweet.in_reply_to)}


async def crawl_user(client, rec, max_pages, min_tr, min_chars, tweet_type='Replies'):
    uid = rec['user_id']
    path = TL_DIR / f'{uid}.jsonl'
    path.write_text('', encoding='utf-8')
    tr = chars = orig = pages = 0
    seen_ids = set()
    cursor = None
    while pages < max_pages:
        result = await fetch_timeline(client, uid, cursor, tweet_type)
        rows = []
        for tweet in result:
            if tweet.id in seen_ids:
                continue
            row = keep(tweet, uid)
            if row is None:
                continue
            seen_ids.add(tweet.id)
            orig += 1
            if row['lang'] == 'tr':
                tr += 1
                chars += len(row['text'])
            rows.append(row)
        with path.open('a', encoding='utf-8') as out:
            for row in rows:
                out.write(json.dumps(row, ensure_ascii=False) + '\n')
        pages += 1
        cursor = result.next_cursor
        if (tr >= min_tr and chars >= min_chars) or not cursor:
            break
        await asyncio.sleep(random.uniform(1.0, 1.8))
    ratio = tr / orig if orig else 0
    status = 'ok' if (tr >= 40 and chars >= 3000 and ratio >= 0.7) else 'insufficient'
    return {'user_id': uid, 'screen_name': rec['screen_name'], 'mbti': rec['mbti'],
            'status': status, 'orig_tr_tweets': tr, 'total_chars': chars,
            'pages': pages, 'finished_at': datetime.now(timezone.utc).isoformat()}


async def main(args):
    TL_DIR.mkdir(parents=True, exist_ok=True)
    shard = None
    if args.shard:
        idx, total = args.shard.split('/')
        shard = (int(idx), int(total))
    users = select_users(args.per_type, shard, args.types)
    manifest = load_manifest()
    todo = [r for r in users if manifest.get(r['user_id'], {}).get('status') not in ('ok', 'insufficient')]
    print(f'{len(users)} seçili, {len(todo)} çekilecek (resume: {len(users) - len(todo)} bitti)')
    cookie_path = str(Path(args.cookies))
    client = Client('tr-TR')
    client.load_cookies(cookie_path)
    done = ok = 0
    started = time.time()
    for rec in todo:
        try:
            row = await crawl_user(client, rec, args.max_pages, args.min_tr, args.min_chars, args.tweet_type)
        except Exception as exc:
            print(f'  HATA @{rec["screen_name"]} ({type(exc).__name__}: {exc}) -> atlandı')
            continue
        manifest[row['user_id']] = row
        save_manifest(manifest)
        done += 1
        ok += row['status'] == 'ok'
        rate = done / max(time.time() - started, 1) * 3600
        eta = (len(todo) - done) / max(rate, 1)
        print(f'{done}/{len(todo)} @{rec["screen_name"]} {rec["mbti"]} {row["status"]} '
              f'tr={row["orig_tr_tweets"]} chr={row["total_chars"]} s={row["pages"]} '
              f'| {rate:.0f} kul/sa, eta {eta:.1f} sa')
        client.save_cookies(cookie_path)
    print(f'BİTTİ: {done} kullanıcı, {ok} ok, {done - ok} insufficient')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pilot', action='store_true', help='tip başına 50 kullanıcı')
    parser.add_argument('--per-type', type=int, default=0)
    parser.add_argument('--types', nargs='*', choices=disc.MBTI, help='yalnızca seçili MBTI tipleri')
    parser.add_argument('--shard', help='i/n, ör. 1/3')
    parser.add_argument('--cookies', default=str(Path(__file__).parent / 'cookies.json'))
    parser.add_argument('--tweet-type', choices=['Tweets', 'Replies'], default='Replies')
    parser.add_argument('--max-pages', type=int, default=8)
    parser.add_argument('--min-tr', type=int, default=60)
    parser.add_argument('--min-chars', type=int, default=4500)
    args = parser.parse_args()
    if args.pilot:
        args.per_type = 50
    asyncio.run(main(args))