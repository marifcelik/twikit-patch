#!/usr/bin/env python3
"""x_clearance_local.py — x.com Cloudflare challenge denemesi BU makinede.
Headed Chromium + selenium; --proxy ile sunucu proxy'sinden çıkar (cf_clearance
sunucu IP'sine bağlanır), --headed ile pencere görünür (izlenebilir).
Jar: crawl/cf_cookies_x.json (ua + cookies listesi, sunucu x_clearance.py formatı).
Kullanım: python3 crawl/x_clearance_local.py refresh --headed --proxy=http://127.0.0.1:8888
"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error

CRAWL = os.path.dirname(os.path.abspath(__file__))
JAR = os.path.join(CRAWL, 'cf_cookies_x.json')
ACC = os.path.join(CRAWL, 'cookies.json')
BASE = 'https://x.com'
PROXY = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--proxy=')), None)
HEADED = '--headed' in sys.argv

def log(*a): print(*a, flush=True)

def refresh():
    acc = json.load(open(ACC))
    ver = subprocess.run(['chromium-browser', '--version'], capture_output=True, text=True).stdout
    major = int(re.search(r'(\d+)\.', ver).group(1))
    ua = f'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36'
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    opts = webdriver.ChromeOptions()
    opts.binary_location = '/usr/bin/chromium-browser'
    args = ['--no-sandbox', '--disable-dev-shm-usage',
            '--disable-blink-features=AutomationControlled',
            '--window-size=1280,900', '--lang=tr-TR', f'--user-agent={ua}']
    if not HEADED:
        args += ['--headless=new', '--disable-gpu']
    if PROXY:
        args.append(f'--proxy-server={PROXY}')
    for a in args:
        opts.add_argument(a)
    opts.add_experimental_option('excludeSwitches', ['enable-automation'])
    opts.add_experimental_option('useAutomationExtension', False)
    opts.add_experimental_option('prefs', {'intl.accept_languages': 'tr-TR,tr,en-US,en'})
    log(f'proxy={PROXY} headed={HEADED}')
    d = webdriver.Chrome(options=opts)
    d.set_page_load_timeout(90)
    d.set_script_timeout(15)
    d.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {'source':
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"})
    d.execute_cdp_cmd('Network.setCookies', {'cookies': [
        {'name': k, 'value': v, 'domain': '.x.com', 'path': '/'} for k, v in acc.items()]})
    t0 = time.time()
    try: d.get(BASE + '/home')
    except Exception as e: log('nav exception:', type(e).__name__, str(e)[:100])
    solved = False
    while time.time() - t0 < 180:
        time.sleep(4)
        try:
            names = [c['name'] for c in d.get_cookies()]
            title = d.title.lower()
            log(f'[{time.time()-t0:.0f}s] title={d.title[:50]!r} cf_clearance={"cf_clearance" in names}')
            if 'cf_clearance' in names:
                probe = {'ua': ua, 'cookies': d.get_cookies(), 'ts': time.time()}
                code, n, meta = fetch(BASE + '/home', probe)
                log(f'jar testi: {code} len={n} meta={meta}')
                if code == 200 and meta:
                    solved = True
                    break
            if time.time() - t0 > 15:
                try:
                    for fr in d.find_elements(By.TAG_NAME, 'iframe'):
                        if 'challenges.cloudflare.com' in (fr.get_attribute('src') or ''):
                            d.switch_to.frame(fr)
                            boxes = d.find_elements(By.CSS_SELECTOR, 'input[type=checkbox]')
                            if boxes and not boxes[0].is_selected():
                                boxes[0].click()
                                log('turnstile checkbox tıklandı')
                            d.switch_to.default_content()
                            break
                except Exception:
                    try: d.switch_to.default_content()
                    except Exception: pass
            html_ok = d.execute_script(
                "return !!document.querySelector(\"meta[name='twitter-site-verification']\")")
            if 'just a moment' not in title and 'bir dakika' not in title and html_ok:
                solved = True
                break
        except Exception as e:
            log('poll error:', type(e).__name__, str(e)[:100])
    cookies = d.get_cookies()
    try: real_ua = d.execute_script('return navigator.userAgent')
    except Exception: real_ua = ua
    log(f'solved={solved} in {time.time()-t0:.0f}s title={d.title[:60]!r}')
    if not solved:
        try:
            for entry in d.get_log('browser')[-15:]:
                log('console:', entry['message'][:160])
        except Exception:
            pass
    try: d.quit()
    except Exception: pass
    if not solved:
        log('REFRESH FAILED')
        return False
    with open(JAR, 'w') as f:
        json.dump({'ua': real_ua, 'cookies': cookies, 'ts': time.time()}, f)
    os.chmod(JAR, 0o600)
    log('cookie names:', sorted(c['name'] for c in cookies))
    log('jar saved ->', JAR)
    return True

def fetch(url, jar):
    h = {'User-Agent': jar['ua'],
         'Cookie': '; '.join(f"{c['name']}={c['value']}" for c in jar['cookies']),
         'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
         'Accept-Language': 'tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7'}
    req = urllib.request.Request(url, headers=h)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(
        {'https': PROXY, 'http': PROXY} if PROXY else {}))
    try:
        with opener.open(req, timeout=30) as r:
            b = r.read()
            return r.status, len(b), b'twitter-site-verification' in b
    except urllib.error.HTTPError as e:
        return e.code, len(e.read()), False

def test():
    jar = json.load(open(JAR))
    ok = True
    for p in ('/home', '/explore', '/'):
        code, n, meta = fetch(BASE + p, jar)
        log(f'{code} len={n:7d} meta={meta} {p}')
        if code != 200 or not meta:
            ok = False
    return ok

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'test'
    if mode == 'refresh':
        sys.exit(0 if refresh() else 2)
    elif mode == 'test':
        sys.exit(0 if test() else 2)
    else:
        log('unknown mode'); sys.exit(1)