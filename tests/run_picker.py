from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as w:
 b=w.chromium.launch(args=['--no-sandbox'])
 p=b.new_page();p.route('https://**',lambda r:r.abort());errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
 p.goto((Path(__file__).resolve().parents[1] / 'index.html').resolve().as_uri()+'?debug')
 p.add_style_tag(content='*{animation:none!important;transition:none!important}')
 print(p.evaluate("""()=>{let {BANK,SINGERS,THEMES,poolSel,diverseOrder}=__erg;let pool=c=>poolSel({by:'lang',cats:[c]},1985,2030);let z=pool('zh').concat(pool('tw'));return [BANK.length,SINGERS.filter(x=>['Bruno Mars','P!nk','Sia','Kelly Clarkson','Avicii'].includes(x[0])),Object.fromEntries(THEMES.map(([k])=>[k,poolSel({by:'theme',themes:[k]},0,2030).length])),['zh','tw','en','jp','kr','yue','ot'].map(c=>[c,pool(c).length]),Array.from({length:100},()=>diverseOrder(z,Math.random,null,new Set(),true).slice(0,10)).flat().filter(s=>s.tags.includes('hit')).length]}"""))
 for x,y in [(1366,768),(1024,768),(390,844)]:
  p.set_viewport_size(dict(width=x,height=y))
  for k in ['lang','theme','singer','battle']:
   p.evaluate("k=>document.querySelector(k).click()",f'[data-by="{k}"]' if k!='battle' else '[data-mode="battle"]')
   p.evaluate('window.scrollTo(0,0)')
   print(x,k,p.evaluate("""()=>['#btn-start','.home-l','#chips-cat'].map(s=>Math.round(document.querySelector(s).getBoundingClientRect().bottom)).concat(document.documentElement.scrollWidth)"""))
   if k in ('theme','singer'):
    p.locator('[data-'+k+']:visible').first.evaluate('(e)=>e.click()');p.locator('#reset-pick').evaluate('(e)=>e.click()');assert p.evaluate('__erg.settings.'+k+'s.length')==0
  p.evaluate("""()=>{let click=s=>document.querySelector(s).click();click('#seg-mpm [data-m=tv]');click('[data-mode=classic]');click('[data-mode=battle]');if(__erg.settings.mpm!=='online')throw Error();click('[data-mode=classic]')}""")
 assert not errors, errors
 b.close()
