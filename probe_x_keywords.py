"""MBTI arama sorgusu varyantlarını canlı ölçer.

python probe_x_keywords.py
Sonuç: data/raw/x/keyword_probe.json
"""

import asyncio
import json
import re
from pathlib import Path

from twikit import Client, errors

import twikit_patch

MBTI = ['intj', 'intp', 'entj', 'entp', 'infj', 'infp', 'enfj', 'enfp',
        'istj', 'isfj', 'estj', 'esfj', 'istp', 'isfp', 'estp', 'esfp']
CODE = re.compile(r'\b([ie][ns][tf][jp])(?:-[ta])?\b', re.I)
OUT = Path(__file__).parent.parent / 'data/raw/x/keyword_probe.json'

VARIANTS = {
    'A_ciktim': '"{t} çıktım" lang:tr -is:retweet',
    'B_diacriticsiz': '"{t} ciktim" lang:tr -is:retweet',
    'C_cikiyorum': '"{t} çıkıyorum" lang:tr -is:retweet',
    'D_sonuc_mbti': '"sonucum {t}" OR "mbti {t}" lang:tr -is:retweet',
    'E_suffix': '"{t}-t" OR "{t}-a" lang:tr -is:retweet',
}
PROBE_TYPES = ['istp', 'isfp', 'esfj', 'intj']


def eligible(tweet):
    codes = {m.group(1).lower() for m in CODE.finditer(tweet.text)}
    if len(codes) != 1 or tweet.text.startswith('RT @'):
        return None
    user = tweet.user
    if user.statuses_count < 100 or user.followers_count > 25000:
        return None
    return user.id


async def fetch(client, query):
    for attempt in range(3):
        try:
            return await client.search_tweet(query, 'Latest', count=20)
        except errors.TooManyRequests:
            print('  429, 90 sn bekleniyor...')
            await asyncio.sleep(90)
    return []


async def main():
    client = Client('tr-TR')
    client.load_cookies(str(Path(__file__).parent / 'cookies.json'))
    results = {}
    jobs = [(t, name) for t in PROBE_TYPES for name in VARIANTS]
    jobs += [(t, 'A_ciktim') for t in MBTI if t not in PROBE_TYPES]
    for tip, name in jobs:
        query = VARIANTS[name].format(t=tip)
        tweets = await fetch(client, query)
        users = {}
        for tw in tweets:
            uid = eligible(tw)
            if uid:
                users[uid] = tw.user.screen_name
        key = f'{tip}/{name}'
        results[key] = {'query': query, 'tweets': len(tweets),
                        'eligible': len(users), 'user_ids': sorted(users)}
        base = results.get(f'{tip}/A_ciktim', {}).get('user_ids', [])
        new = len(set(users) - set(base)) if name != 'A_ciktim' else 0
        print(f'{key:24s} tweet={len(tweets):3d} uygun={len(users):3d} yeni={new:3d}')
        await asyncio.sleep(2.5)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1))
    print('->', OUT)


if __name__ == '__main__':
    asyncio.run(main())