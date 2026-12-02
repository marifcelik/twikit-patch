"""twikit yamasının uçtan uca doğrulaması: python test_twikit.py"""

import asyncio
from pathlib import Path

from twikit import Client

import twikit_patch

COOKIES = Path(__file__).parent / 'cookies.json'


async def main():
    client = Client('tr-TR')
    client.load_cookies(str(COOKIES))

    user = await client.user()
    assert user.id and user.screen_name
    print('giris OK:', user.name, '@' + user.screen_name)

    tweets = await client.search_tweet('python', 'Latest', count=20)
    assert len(tweets) > 0
    more = await tweets.next()
    assert len(more) > 0 and more[0].id != tweets[0].id
    print('arama + sayfalama OK:', len(tweets), '+', len(more))

    target = await client.get_user_by_screen_name('cbabdullahgul')
    assert target.followers_count > 0
    timeline = await client.get_user_tweets(target.id, 'Tweets', count=20)
    assert len(timeline) > 0
    detail = await client.get_tweet_by_id(timeline[0].id)
    assert detail.id == timeline[0].id
    print('kullanici + timeline + detay OK:', target.name, len(timeline), 'tweet')


if __name__ == '__main__':
    asyncio.run(main())
    print('TÜM TESTLER GEÇTİ')