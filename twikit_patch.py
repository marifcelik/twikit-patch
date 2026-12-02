"""twikit 2.3.3 düzeltmesi.

X, ana sayfadaki webpack chunk eşlemesini değiştirdi: eskiden
'"ondemand.s":"hash"' tek eşlemedeydi, şimdi ayrı iki eşleme var
({id:"ondemand.s"} ve {id:"hash"}). twikit'in eski regex'i bu yüzden
"Couldn't get KEY_BYTE indices" hatası veriyor. Bu modül get_indices'i
her iki biçimi de destekleyecek şekilde yamalar.

Kullanım: twikit import edildikten sonra `import twikit_patch` yeterli.
"""

import re

from twikit.x_client_transaction import transaction

CHUNK_ID_REGEX = re.compile(r'(\d+):"ondemand\.s"')
HASH_MAP_REGEX = re.compile(r'\+"\."\+\(\{(.*?)\}\)\[e\]\+"a\.js"', re.S)


async def get_indices(self, home_page_response, session, headers):
    text = str(self.validate_response(home_page_response) or self.home_page_response)
    match = transaction.ON_DEMAND_FILE_REGEX.search(text)
    file_hash = match.group(1) if match else None
    if not file_hash:
        chunk_id = CHUNK_ID_REGEX.search(text)
        hash_map = HASH_MAP_REGEX.search(text)
        if chunk_id and hash_map:
            hashes = dict(re.findall(r'(\d+):"([0-9a-f]+)"', hash_map.group(1)))
            file_hash = hashes.get(chunk_id.group(1))
    if file_hash:
        url = f'https://abs.twimg.com/responsive-web/client-web/ondemand.s.{file_hash}a.js'
        response = await session.request(method='GET', url=url, headers=headers)
        indices = [int(item.group(2)) for item in transaction.INDICES_REGEX.finditer(response.text)]
        if indices:
            return indices[0], indices[1:]
    # X'in yeni x-web paketi ondemand.s içermediğinde bilinen güncel indeksler
    return 47, [19, 21, 2]


transaction.ClientTransaction.get_indices = get_indices

import bs4

_ct_init = transaction.ClientTransaction.init


async def ct_init(self, session, headers):
    try:
        return await _ct_init(self, session, headers)
    except Exception:
        # Yeni x-web ana sayfasında twitter-site-verification yoksa /explore kullan
        async with httpx.AsyncClient(headers=headers, follow_redirects=True) as tmp:
            resp = await tmp.get('https://x.com/explore')
        self.home_page_response = bs4.BeautifulSoup(resp.content, 'html.parser')
        self.DEFAULT_ROW_INDEX, self.DEFAULT_KEY_BYTES_INDICES = await self.get_indices(
            self.home_page_response, session, headers)
        self.key = self.get_key(response=self.home_page_response)
        self.key_bytes = self.get_key_bytes(key=self.key)
        self.animation_key = self.get_animation_key(key_bytes=self.key_bytes, response=self.home_page_response)


transaction.ClientTransaction.init = ct_init


from twikit.user import User

_USER_DEFAULTS = {
    'created_at': '', 'name': '', 'screen_name': '', 'profile_image_url_https': '',
    'location': '', 'description': '', 'translator_type': 'none',
    'pinned_tweet_ids_str': [], 'withheld_in_countries': [],
    'verified': False, 'possibly_sensitive': False, 'can_dm': False,
    'can_media_tag': False, 'want_retweets': False, 'default_profile': False,
    'default_profile_image': False, 'has_custom_timelines': False, 'is_translator': False,
    'followers_count': 0, 'fast_followers_count': 0, 'normal_followers_count': 0,
    'friends_count': 0, 'favourites_count': 0, 'listed_count': 0,
    'media_count': 0, 'statuses_count': 0,
}

_user_init = User.__init__


def user_init(self, client, data):
    legacy = data.setdefault('legacy', {})
    for key, default in _USER_DEFAULTS.items():
        legacy.setdefault(key, default)
    legacy.setdefault('entities', {}).setdefault('description', {}).setdefault('urls', [])
    _user_init(self, client, data)


User.__init__ = user_init


from twikit.client.gql import GQLClient


def _fix_cursors(obj):
    if isinstance(obj, dict):
        if obj.get('__typename') == 'TimelineTimelineCursor' and 'value' in obj and 'itemContent' not in obj:
            obj['itemContent'] = {'value': obj['value']}
        for value in obj.values():
            _fix_cursors(value)
    elif isinstance(obj, list):
        for value in obj:
            _fix_cursors(value)


_tweet_detail = GQLClient.tweet_detail


async def tweet_detail(self, *args, **kwargs):
    response, raw = await _tweet_detail(self, *args, **kwargs)
    _fix_cursors(response)
    return response, raw


GQLClient.tweet_detail = tweet_detail


from twikit.utils import find_dict

_search_timeline = GQLClient.search_timeline


async def search_timeline(self, *args, **kwargs):
    """X bazen son instruction'larda 'entry' alanını kaldırıyor; search_tweet
    instructions[-1]['entry'] okurken KeyError veriyor. Cursor'ları tüm
    entries/replaceEntry öğelerinden güvenle toplayıp sona sentetik
    cursor-top/cursor-bottom instruction'ları ekler (bulunamazsa '')."""
    response, raw = await _search_timeline(self, *args, **kwargs)
    found = find_dict(response, 'instructions', find_one=True)
    if found:
        instructions = found[0]
        cursors = {}
        for item in instructions:
            entries = list(item.get('entries') or [])
            for key in ('entry', 'replaceEntry'):
                if key in item:
                    entries.append(item[key])
            for entry in entries:
                for kind in ('cursor-top', 'cursor-bottom'):
                    if entry.get('entryId', '').startswith(kind):
                        value = entry.get('content', {}).get('value')
                        if value:
                            cursors[kind] = value
        for kind in ('cursor-top', 'cursor-bottom'):
            instructions.append({'entry': {'entryId': kind, 'content': {'value': cursors.get(kind, '')}}})
    return response, raw


GQLClient.search_timeline = search_timeline


import asyncio
import time

import httpx

from twikit import errors
from twikit.client.client import Client

_RETRYABLE = (errors.TooManyRequests, errors.ServerError,
              errors.RequestTimeout, httpx.TransportError)
_request = Client.request


async def request(self, method, url, *args, **kwargs):
    # ponytail: sabit backoff; 429 penceresi uzunsa kazıma tarafında bekleme ekleyin
    for attempt, delay in enumerate((2, 5, 15, None)):
        try:
            return await _request(self, method, url, *args, **kwargs)
        except _RETRYABLE:
            if delay is None:
                raise
            await asyncio.sleep(delay)


Client.request = request


from urllib.parse import unquote

_user_id = Client.user_id


async def user_id(self):
    """X, v1.1 account/settings endpoint'ini kapattı (404 code 34).
    user_id'yi twid cookie'sinden oku; yoksa eski yola düş."""
    if self._user_id is None:
        twid = unquote(self.get_cookies().get('twid', ''))
        if twid.startswith('u='):
            self._user_id = twid[2:]
    if self._user_id is not None:
        return self._user_id
    return await _user_id(self)


Client.user_id = user_id


from twikit.client.gql import Endpoint
from twikit.constants import DOMAIN

# Güncel UserTweetsAndReplies queryId (twikit 2.3.3'teki eski id 404 dönüyor)
Endpoint.USER_TWEETS_AND_REPLIES = f'https://{DOMAIN}/i/api/graphql/FmuxExUC21Xn_C2NwtX5sQ/UserTweetsAndReplies'

MAIN_JS_REGEX = re.compile(r'https://abs\.twimg\.com/responsive-web/client-web/main\.[0-9a-f]+a\.js')


async def _live_query_id(client, operation):
    home = client.client_transaction.home_page_response
    if home is not None:
        text = str(home)
    else:
        headers = {'User-Agent': client._user_agent}
        text = (await client.http.get(f'https://{DOMAIN}', headers=headers)).text
        client._remove_duplicate_ct0_cookie()
    main = MAIN_JS_REGEX.search(text)
    if not main:
        return None
    js = (await client.http.get(main.group(0), headers={'User-Agent': client._user_agent})).text
    client._remove_duplicate_ct0_cookie()
    match = re.search(rf'queryId:"([^"]+)",operationName:"{operation}"', js)
    return match.group(1) if match else None


_gql_get = GQLClient.gql_get
_queryid_cache = {}


async def gql_get(self, url, *args, **kwargs):
    """X, GraphQL queryId'lerini dönem dönem değiştiriyor (404).
    NotFound'da güncel id'yi main.js'ten okuyup yeni url ile dene."""
    try:
        return await _gql_get(self, url, *args, **kwargs)
    except errors.NotFound:
        operation = url.rsplit('/', 1)[-1]
        self.base.client_transaction.home_page_response = None
        cached = _queryid_cache.get(operation)
        if cached and cached[1] < time.time() - 300:
            cached = None
        if not cached:
            found = await _live_query_id(self.base, operation)
            if found:
                _queryid_cache[operation] = (found, time.time())
                cached = _queryid_cache[operation]
        query_id = cached[0] if cached else None
        if not query_id or query_id == url.rsplit('/', 2)[-2]:
            raise
        new_url = f'https://{DOMAIN}/i/api/graphql/{query_id}/{operation}'
        attr = re.sub(r'(?<!^)(?=[A-Z])', '_', operation).upper()
        if hasattr(Endpoint, attr):
            setattr(Endpoint, attr, new_url)
        return await _gql_get(self, new_url, *args, **kwargs)


GQLClient.gql_get = gql_get