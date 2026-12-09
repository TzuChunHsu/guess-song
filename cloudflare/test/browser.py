"""Run with Wrangler on 8787 and the repo root served on 8888."""
from playwright.sync_api import sync_playwright
import os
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
    g.click('#mp-join')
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
    g.wait_for_function("document.querySelector('#home-daily-board').innerText.includes('今日排行榜')")
    g.click('.mode[data-mode="classic"]')
    g.click('#btn-share-setup')
    game_link = g.evaluate('navigator.clipboard.readText()').split()[-1]
    assert 'cf=http%3A%2F%2F127.0.0.1%3A8787' in game_link, game_link
    assert 'daily' not in game_link, game_link
    print('PASS daily and classic share URLs keep the preview Worker')
    assert not errors and not firebase, (errors,firebase)
    browser.close()
