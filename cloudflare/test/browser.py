"""Run with Wrangler on 8787 and the repo root served on 8888."""
from playwright.sync_api import sync_playwright
import os
from pathlib import Path
from urllib.parse import urlsplit
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.getenv('CHROMIUM') or None, args=['--no-sandbox'])
    errors, firebase = [], []
    def new(mobile=False):
        ctx = browser.new_context(viewport={'width':375 if mobile else 1280,'height':850})
        page = ctx.new_page()
        page.set_default_timeout(10000)
        page.on('pageerror',lambda e:errors.append(str(e)))
        def route(r):
            url=r.request.url
            if 'firebaseio.com' in url: firebase.append(url)
            if url.startswith('http://127.0.0.1:'): r.continue_()
            else: r.abort()
        page.route('**/*',route)
        return page
    h, g = new(), new(True)
    for page, url in [(h,'http://127.0.0.1:8787/'),(g,'http://127.0.0.1:8888/cloudflare/public/')]:
        page.goto(url)
        page.click('button')
        try: page.wait_for_selector('#game:visible',timeout=16000)
        except Exception:
            print(page.inner_text('body'),errors)
            raise
        assert page.locator('li.ok').count()==5
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        print('PASS',url,page.inner_text('ol'))
    link = h.get_attribute('#game','href')+'&debug=1'
    for page,n in [(h,'Host'),(g,'Guest')]:
        page.add_init_script("""window.WebSocket=class extends WebSocket {
          constructor(...args){
            super(...args);
            window.live=this;
            this.addEventListener('message', e => {
              if (e.data === 'pong') window.receivedPong = (window.receivedPong || 0) + 1;
            });
          }
        }""")
        page.goto(link)
        page.evaluate("(() => { const d = document.querySelector('#more-opts'); if (d && !d.open){ d.open = true; d.dispatchEvent(new Event('toggle')); } })()")
        page.click('.mode[data-mode="battle"]')
        page.fill('#mp-name',n)
    h.click('#btn-start')
    h.wait_for_selector('#lb-players .pl')
    code=h.inner_text('#lb-code').strip()
    assert 'cf=' in h.url
    g.fill('#mp-code',code)
    g.click('#mp-join')
    for page in [h,g]:
        page.wait_for_function("document.querySelectorAll('#lb-players .pl').length===2")
        assert 'Guest' in page.inner_text('#lb-players')
    print('PASS two browser contexts in lobby',code)
    h.wait_for_function('window.receivedPong > 0', timeout=12000)
    assert h.evaluate('window.__erg.mp.room.online.length') == 2
    assert h.evaluate('window.__erg.mp.room.p[window.__erg.mp.pid].hb === window.__erg.mp.room.p[window.__erg.mp.pid].j')
    print('PASS auto pong, no heartbeat timestamp churn')
    g.evaluate("window.lastRoom=window.__erg.mp.room")
    g.evaluate("window.live.close()")
    g.wait_for_function("window.__erg.mp.room !== window.lastRoom && !!window.__erg.mp.room")
    print('PASS automatic reconnect')
    g.reload()
    g.wait_for_selector('#invite.active')      # a reload in a room opens its invitation, name filled in
    g.click('#invite-join')
    g.wait_for_selector('#lb-players .pl')
    assert g.locator('#lb-players .pl').count()==2
    g.evaluate("window.__erg.mpSeen.hiddenAt=Date.now()-60001")
    g.wait_for_selector('#mp-pause:visible')
    h.wait_for_function("window.__erg.mp.room.online.length===1")
    g.evaluate("window.__erg.mpSeen.hiddenAt=0; document.dispatchEvent(new Event('pointerdown'))")
    h.wait_for_function("window.__erg.mp.room.online.length===2")
    assert g.evaluate("window.__erg.mp.room.online.includes(window.__erg.mp.pid)")
    print('PASS background pause and resume')
    h.click('#lb-leave')
    g.wait_for_function('window.__erg.mp.isHost && Object.keys(window.__erg.mp.room.p).length===1')
    g.click('#lb-leave')
    print('PASS rejoin, host transfer and leave')
    g.wait_for_selector('#lobby',state='hidden')
    g.click('.mode[data-mode="daily"]')
    g.wait_for_function("document.querySelector('#home-daily-board').innerText.includes('今日排行榜')")
    assert '暫時讀不到' not in g.inner_text('#home-daily-board')
    print('PASS daily leaderboard UI')
    g.context.grant_permissions(['clipboard-read','clipboard-write'])
    g.click('#btn-share-setup')
    link = g.evaluate('navigator.clipboard.readText()').split()[-1]
    assert 'daily' in link and 'cf=http%3A%2F%2F127.0.0.1%3A8787' in link, link
    g.goto(link)
    g.wait_for_function("document.querySelector('.mode[data-mode=daily]').getAttribute('aria-checked')==='true'")
    g.click('#btn-home-daily-refresh')                 # main reads the board on demand
    g.wait_for_function("document.querySelector('#home-daily-board').innerText.includes('今日排行榜')")
    g.click('.mode[data-mode="classic"]')
    g.click('#btn-share-setup')
    game_link = g.evaluate('navigator.clipboard.readText()').split()[-1]
    assert 'cf=http%3A%2F%2F127.0.0.1%3A8787' in game_link, game_link
    assert 'daily' not in game_link, game_link
    print('PASS daily and classic share URLs keep the preview Worker')
    # Exercise the hosted entry without passing a Worker URL. Stub its network outside the local test.
    preview_origin = 'https://cloudflare-preview.songla.pages.dev'
    preview_worker = 'https://guess-song-cf-preview.xuzijun0201.workers.dev'
    index = Path(__file__).resolve().parents[2] / 'index.html'
    ctx = browser.new_context(permissions=['clipboard-read','clipboard-write'])
    calls = []
    def preview_route(route):
        url = urlsplit(route.request.url)
        if url.hostname == urlsplit(preview_origin).hostname and url.path == '/':
            route.fulfill(path=str(index), content_type='text/html')
        elif route.request.url.startswith(preview_worker + '/api/daily/'):
            calls.append(route.request.url)
            route.fulfill(json={'list': [], 'n': 0, 'me': None, 'above': 0},
                          headers={'Access-Control-Allow-Origin': preview_origin})
        else:
            route.abort()
    ctx.route('**/*', preview_route)
    beta = ctx.new_page()
    beta.on('pageerror', lambda e: errors.append(str(e)))
    beta.goto(preview_origin + '/')
    beta.click('.mode[data-mode="daily"]')
    beta.wait_for_function("document.querySelector('#home-daily-board').innerText.includes('今日排行榜')")
    assert len(calls) == 1, calls
    beta.click('#btn-share-setup')
    direct_daily_link = beta.evaluate('navigator.clipboard.readText()').split()[-1]
    assert direct_daily_link == preview_origin + '/?daily', direct_daily_link
    beta.goto(direct_daily_link)
    beta.click('#btn-home-daily-refresh')
    beta.wait_for_function("document.querySelector('#home-daily-board').innerText.includes('今日排行榜')")
    assert len(calls) == 2, calls
    print('PASS preview home and shared challenge use the default Worker without a query parameter')
    assert not errors and not firebase, (errors,firebase)
    browser.close()
