"""X'te 16 MBTI tipinden dengeli Türkçe yazar keşfi.

    python discover_x_mbti.py                          # tam: tip başına 180 aday
    python discover_x_mbti.py --types istp --quota 30  # smoke test

Kaldığı yerden devam eder: data/raw/x/search_state.json (cursor) +
labels_x_raw.jsonl (adaylar). Cookie eskirse firefox_cookies.py çalıştır.
"""

import argparse
import asyncio
import csv
import json
import random
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
from twikit import Client, errors

import twikit_patch

MBTI = ['intj', 'intp', 'entj', 'entp', 'infj', 'infp', 'enfj', 'enfp',
        'istj', 'isfj', 'estj', 'esfj', 'istp', 'isfp', 'estp', 'esfp']
CODE = re.compile(r'\b([ie][ns][tf][jp])(?:-[ta])?\b', re.I)
CODE_NORMALIZE = str.maketrans('İıſK', 'iisk')
QUERIES = [
    '"sonucum {t}" OR "mbti {t}" lang:tr -is:retweet',
    '"{t} çıktım" lang:tr -is:retweet',
    '"{t} çıkıyorum" lang:tr -is:retweet',
    '"{t}-t çıktım" OR "{t}-a çıktım" lang:tr -is:retweet',
    '"{t} kişilik" lang:tr -is:retweet',
    '"{t} olduğum" OR "{t} oldugum" lang:tr -is:retweet',
    '"{t} biriyim" OR "{t} biri" lang:tr -is:retweet',
    '"kişiliğim {t}" lang:tr -is:retweet',
    '"{t} olarak" lang:tr -is:retweet',
    '"16personalities {t}" lang:tr -is:retweet',
]
THIRD_PERSON = re.compile(r"\w+['’]?(?:nın|nin|nun|nün|ın|in|un|ün)\s+(?:mbti|kişilik)", re.I)
BASE = Path(__file__).parent.parent / 'data/raw/x'
RAW = BASE / 'labels_x_raw.jsonl'
BANNED = BASE / 'banned_x.jsonl'
STATE = BASE / 'search_state.json'
OUT_CSV = BASE / 'labels_x.csv'
CHECK = BASE / 'manual_check_x.md'
FIELDS = ['user_id', 'screen_name', 'mbti', 'statuses_count', 'followers_count',
          'source_tweet_id', 'source_text', 'platform']

users = {}
declarations = {}
banned = set()
state = {}


def save_state():
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))


def declare(uid, code, screen_name):
    if uid in banned:
        return False
    seen = declarations.setdefault(uid, set())
    if seen and code not in seen:
        banned.add(uid)
        if uid in users:
            del users[uid]
            print(f'  çelişki: @{screen_name} {sorted(seen)} vs {code} -> elendi')
        with BANNED.open('a', encoding='utf-8') as out:
            out.write(json.dumps({'user_id': uid, 'screen_name': screen_name,
                                  'codes': sorted(seen | {code})}, ensure_ascii=False) + '\n')
        return False
    seen.add(code)
    return True


def rebuild():
    if BANNED.exists():
        for line in BANNED.read_text(encoding='utf-8').splitlines():
            rec = json.loads(line)
            banned.add(rec['user_id'])
            declarations.setdefault(rec['user_id'], set()).update(rec['codes'])
    if RAW.exists():
        for line in RAW.read_text(encoding='utf-8').splitlines():
            rec = json.loads(line)
            if declare(rec['user_id'], rec['mbti'], rec['screen_name']):
                users.setdefault(rec['user_id'], rec)
    if STATE.exists():
        state.update(json.loads(STATE.read_text(encoding='utf-8')))


def process_tweet(tweet):
    if tweet.user is None or tweet.text.startswith('RT @'):
        return
    if THIRD_PERSON.search(tweet.text):
        return
    codes = {m.group(1).translate(CODE_NORMALIZE).lower() for m in CODE.finditer(tweet.text)}
    if len(codes) != 1:
        return
    uid, code = tweet.user.id, codes.pop()
    if not declare(uid, code, tweet.user.screen_name):
        return
    if tweet.user.statuses_count < 100 or tweet.user.followers_count > 25000:
        return
    if uid in users:
        return
    rec = {'user_id': uid, 'screen_name': tweet.user.screen_name, 'mbti': code,
           'statuses_count': tweet.user.statuses_count,
           'followers_count': tweet.user.followers_count,
           'source_tweet_id': tweet.id, 'source_text': tweet.text,
           'platform': 'x',
           'found_at': datetime.now(timezone.utc).isoformat()}
    users[uid] = rec
    with RAW.open('a', encoding='utf-8') as out:
        out.write(json.dumps(rec, ensure_ascii=False) + '\n')


async def fetch_page(client, query, cursor, product):
    cooldowns = iter((60, 120, 300, 900, 900))
    while True:
        try:
            page = await client.search_tweet(query, product, count=20, cursor=cursor)
            if 0 < len(page) < 5:
                await asyncio.sleep(5)
                retry = await client.search_tweet(query, product, count=20, cursor=cursor)
                if len(retry) > len(page):
                    page = retry
            return page
        except errors.TooManyRequests as exc:
            wait = max(exc.rate_limit_reset - time.time(), 0) + 5 if exc.rate_limit_reset else 900
            print(f'  429: {wait:.0f} sn soğuma, durum kaydedildi')
            save_state()
            await asyncio.sleep(wait)
        except (errors.NotFound, httpx.TransportError) as exc:
            wait = next(cooldowns, None)
            if wait is None:
                raise
            print(f'  {type(exc).__name__}: {wait} sn soğuma (arama limiti olabilir), durum kaydedildi')
            save_state()
            await asyncio.sleep(wait)
        except errors.Unauthorized:
            save_state()
            raise SystemExit('Cookie eskidi: python3 crawl/firefox_cookies.py çalıştırıp tekrar başlat.')


async def discover(args):
    BASE.mkdir(parents=True, exist_ok=True)
    rebuild()
    client = Client('tr-TR')
    client.load_cookies(str(Path(__file__).parent / 'cookies.json'))
    counts = Counter(rec['mbti'] for rec in users.values())
    print(f'resume: {len(users)} aday, {len(banned)} çelişkili, sayaçlar {dict(counts)}')

    for tip in args.types:
        key = tip if args.product == 'Latest' else f'{tip}:{args.product}'
        st = state.setdefault(key, {'q': 0, 'cursor': None, 'pages': 0})
        while st['q'] < len(QUERIES) and counts[tip] < args.quota:
            query = QUERIES[st['q']].format(t=tip)
            exhausted = False
            empty_streak = 0
            while st['pages'] < args.max_pages and counts[tip] < args.quota:
                page = await fetch_page(client, query, st['cursor'], args.product)
                before = counts[tip]
                for tweet in page:
                    process_tweet(tweet)
                counts = Counter(rec['mbti'] for rec in users.values())
                st['pages'] += 1
                st['cursor'] = page.next_cursor
                save_state()
                print(f'{tip} q{st["q"] + 1} s{st["pages"]:02d}: {len(page):2d} tweet, '
                      f'+{counts[tip] - before} -> {counts[tip]}/{args.quota} (toplam {len(users)})')
                if not page.next_cursor:
                    exhausted = True
                    break
                if len(page) == 0:
                    empty_streak += 1
                    if empty_streak >= 2:
                        exhausted = True
                        break
                else:
                    empty_streak = 0
                await asyncio.sleep(random.uniform(2, 3))
            if exhausted or st['pages'] >= args.max_pages:
                st['q'] += 1
                st['cursor'] = None
                st['pages'] = 0
                save_state()
        if counts[tip] < args.quota:
            print(f'UYARI: {tip} sorgular tükendi, {counts[tip]}/{args.quota}')
        client.save_cookies(str(Path(__file__).parent / 'cookies.json'))

    rows = sorted((r for r in users.values() if not THIRD_PERSON.search(r['source_text'])),
                  key=lambda r: (r['mbti'], r['screen_name']))
    with OUT_CSV.open('w', encoding='utf-8', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    sample = random.Random(42).sample(rows, min(45, len(rows)))
    with CHECK.open('w', encoding='utf-8') as out:
        out.write('# X MBTI spot-check (rastgele 45 aday)\n\n')
        for rec in sample:
            out.write(f"- **@{rec['screen_name']}** -> `{rec['mbti']}` "
                      f"({rec['statuses_count']} tweet, {rec['followers_count']} takipçi)\n"
                      f"  > {rec['source_text']}\n")
    print('\n=== ÖZET ===')
    for tip in MBTI:
        print(f'{tip}: {counts[tip]}')
    print(f'toplam {len(rows)} aday -> {OUT_CSV}')
    print(f'spot-check -> {CHECK}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quota', type=int, default=180, help='tip başına ham aday hedefi')
    parser.add_argument('--types', nargs='*', default=MBTI, choices=MBTI)
    parser.add_argument('--max-pages', type=int, default=15, help='sorgu başına sayfa tavanı')
    parser.add_argument('--product', choices=['Latest', 'Top'], default='Latest',
                        help='Top: eksik kalan tipler için ikinci geçiş')
    asyncio.run(discover(parser.parse_args()))