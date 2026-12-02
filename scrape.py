"""X'ten tweet kazıyıp JSONL'e yazar.

Örnekler:
    python scrape.py --user cbabdullahgul --count 200 --out gul.jsonl
    python scrape.py --search "deprem" --count 500 --out deprem.jsonl
"""

import argparse
import asyncio
import json
from pathlib import Path

from twikit import Client

import twikit_patch

COOKIES = Path(__file__).parent / 'cookies.json'


def tweet_record(tweet):
    return {
        'id': tweet.id,
        'created_at': tweet.created_at,
        'user': tweet.user.screen_name if tweet.user else None,
        'text': tweet.text,
        'lang': tweet.lang,
        'favorite_count': tweet.favorite_count,
        'retweet_count': tweet.retweet_count,
        'reply_count': tweet.reply_count,
        'quote_count': tweet.quote_count,
        'view_count': tweet.view_count,
    }


async def scrape(args):
    client = Client('tr-TR')
    client.load_cookies(str(COOKIES))
    if args.user:
        user = await client.get_user_by_screen_name(args.user)
        result = await client.get_user_tweets(user.id, 'Tweets', count=20)
    else:
        result = await client.search_tweet(args.search, 'Latest', count=20)

    collected = 0
    with open(args.out, 'w', encoding='utf-8') as out:
        while result and collected < args.count:
            for tweet in result:
                out.write(json.dumps(tweet_record(tweet), ensure_ascii=False) + '\n')
                collected += 1
                if collected >= args.count:
                    break
            if collected >= args.count or not result.next_cursor:
                break
            result = await result.next()
    client.save_cookies(str(COOKIES))
    print(f'{collected} tweet -> {args.out}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--user', help='kullanıcı adı (@ olmadan)')
    source.add_argument('--search', help='arama sorgusu')
    parser.add_argument('--count', type=int, default=100)
    parser.add_argument('--out', required=True)
    asyncio.run(scrape(parser.parse_args()))