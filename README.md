# twikit-patch

`twikit` 2.3.3 için çalışma zamanı yamaları ve X (Twitter) veri toplama yardımcı betikleri.

## Kullanım

`twikit` import edildikten sonra `import twikit_patch` eklemek yeterlidir:

```python
from twikit import Client
import twikit_patch

client = Client('tr-TR')
client.load_cookies('cookies.json')
```

## `twikit_patch.py` Neleri Düzeltir?

- **Webpack `ondemand.s` chunk eşlemesi (`ClientTransaction.get_indices`)**: X'in yeni çift eşleme biçimini (`{id:"ondemand.s"}` ve `{id:"hash"}`) destekler, bulunamazsa güncel yedek indekslere düşer.
- **Ana sayfa `init` yedeği (`ClientTransaction.init`)**: Ana sayfada `twitter-site-verification` olmadığında `https://x.com/explore` üzerinden anahtar malzemesini alır.
- **Eksik `User.legacy` alanları (`User.__init__`)**: API yanıtlarında eksik gelen kullanıcı alanları için varsayılan değerler tanımlar.
- **Cursor düzeltmeleri (`GQLClient.tweet_detail`, `GQLClient.search_timeline`)**: `TimelineTimelineCursor` ve `search_timeline` son instruction `KeyError` sorunlarını düzeltir.
- **Otomatik yeniden deneme (`Client.request`)**: `TooManyRequests`, `ServerError`, `RequestTimeout` ve `httpx.TransportError` hatalarında backoff uygular.
- **`user_id` okuma (`Client.user_id`)**: Kapatılan v1.1 `account/settings` yerine `twid` cookie'sinden `user_id` okur.
- **Dinamik GraphQL `queryId` çözümleme (`GQLClient.gql_get`)**: `404 NotFound` durumunda güncel `queryId` değerini `main.*.js` dosyasından çekip isteği yeniler ve `Endpoint.USER_TWEETS_AND_REPLIES` değerini günceller.

## Dosyalar

- `twikit_patch.py` — `twikit` 2.3.3 monkey-patch modülü
- `test_twikit.py` — Uçtan uca doğrulama betiği
- `scrape.py` — Kullanıcı veya arama sorgusu için JSONL tweet kazıyıcı
- `firefox_cookies.py` — Firefox profilinden `x.com` cookie'lerini `cookies.json` olarak dışa aktarır
- `x_key_bootstrap.py` — Yerel IP üzerinden `client-transaction` anahtar malzemesini (`x_key.json`) üretir
- `x_clearance_local.py` — Yerel tarayıcı üzerinden Cloudflare clearance cookie yenileme yardımcısı
- `discover_x_mbti.py`, `crawl_x_timelines.py`, `probe_x_keywords.py` — MBTI veri toplama ve sorgu test betikleri
