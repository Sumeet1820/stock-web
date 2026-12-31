"""Run with python tests/dashboard_smoke.py after installing Playwright, Chromium and Jinja2. All responses are local fixtures."""
from playwright.sync_api import sync_playwright
import urllib.parse, os
from jinja2 import Template
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def template(mode):
    return Template((root/'templates/auth.html').read_text(encoding='utf-8')).render(mode=mode)
screens={'/login':template('login'),'/register':template('register'),'/':(root/'templates/index.html').read_text(encoding='utf-8')}
rows=[dict(name='NIFTY '+name,cat=kind,chg=val,last=n) for name,kind,val,n in [('50','broad',0.67,24836.28),('BANK','sectoral',-0.42,52110.16),('IT','sectoral',1.28,43679.42),('MIDCAP 100','broad',0.82,56238.18),('NEXT 50','broad',-0.52,68425.13),('AUTO','sectoral',0.39,22420.64),('100','broad',0.46,24391.38),('200','broad',0.21,14322.91),('500','broad',-0.28,22830.44),('SMALLCAP 100','broad',-1.12,15740.25),('TOTAL MARKET','broad',0,12420.32)]]
def trade(typ,q,p,d):return dict(type=typ,price=p,qty=q,date='2026-01-0'+str(d))
data={'/api/me':dict(logged_in=True,name='Demo',email='demo@example.invalid'),'/api/indices':rows,'/api/userdata':dict(trades={'TCS':[trade('SELL',2,3200,2),trade('BUY',5,3400,1)],'RELIANCE':[trade('BUY',10,1420,1)],'INFY':[trade('SELL',10,1500,2),trade('BUY',10,1460,1)]}),'/api/live/TCS':dict(ltp=3200,change=-10),'/api/live/RELIANCE':dict(ltp=1440,change=2),'/api/index-stocks':[{'symbol':'TCS','ltp':3200,'chg':0.5}],'/api/trade_alerts':[]}
calls=[]
portfolio_fixture = data["/api/userdata"]
portfolio_state = None
def mock(route):
    url=urllib.parse.urlparse(route.request.url)
    path=url.path
    if url.hostname!='local.test': return route.fulfill(body='', content_type='application/javascript')
    if path in screens: return route.fulfill(body=screens[path],content_type='text/html')
    if path.startswith('/static/'):return route.fulfill(path=root/path[1:])
    calls.append(path)
    if path == '/api/userdata':
        if route.request.method == 'POST':
            for change in route.request.post_data_json['changes']:
                group = portfolio_state.setdefault(change['collection'], {})
                if change['after'] is None: group.pop(change['symbol'],None)
                else: group[change['symbol']] = change['after']
            return route.fulfill(json={'ok':True,'portfolio':portfolio_state})
        return route.fulfill(json=portfolio_state)
    return route.fulfill(json=data.get(path,{}))
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ.get('TEST_CHROMIUM'))
    for width in [1366,390,320,768]:
        import copy
        portfolio_state = copy.deepcopy(portfolio_fixture)
        page=b.new_page(viewport=dict(width=width,height=900))
        page.set_default_timeout(3500)
        page.route('**/*',mock)
        errors=[]
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        def snap(name):
            scroll=page.evaluate('document.documentElement.scrollWidth')
            print(width,name,'page width',scroll,errors)
            assert scroll<=width,scroll
        page.goto('https://local.test/login')
        snap('login')
        page.locator('.toggle-pwd').click()
        assert page.locator('#password').get_attribute('type')=='text'
        page.locator('.switch-link a').click()
        page.locator('#name').wait_for()
        snap('register')
        calls.clear()
        page.goto('https://local.test/#home')
        page.locator('.map-card').wait_for()
        assert calls.count('/api/indices')==1,calls
        snap('home')
        page.locator("#map-mode").click()
        page.locator(".as-tiles").wait_for()
        page.locator("#map-mode").click()
        page.locator('.map-line[data-index="NIFTY 50"]').click()
        page.locator('.heatmap-back-btn').click()
        page.locator('.map-card').wait_for()
        page.locator('[data-tab="tradelog"]').click()
        page.wait_for_function("document.querySelector('.book-grid')?.innerText.includes('−₹400.00')")
        snap('trades')
        if width == 1366:
            import json
            with page.expect_download() as download:
                page.get_by_text('Download backup', exact=True).click()
            exported = json.loads(download.value.path().read_text(encoding='utf-8'))
            assert exported['trades'] == data['/api/userdata']['trades']
            assert set(exported) == {'trades', 'watchlist', 'notes'}
        assert page.locator('.book-grid strong').all_inner_texts()==['₹24,400.00','₹24,000.00','₹0.00','−₹400.00','−₹400.00','−₹10.00']
        assert '/api/live/INFY' not in calls
        page.locator('[data-tab="sectoral"]').click()
        page.locator('.map-card').wait_for()
        page.reload()
        page.locator('[data-tab="sectoral"].active').wait_for()
        page.locator('[data-tab="tradelog"]').click()
        page.locator('.book-grid').wait_for()
        page.reload()
        page.locator('.book-grid').wait_for()
        page.locator('button:has-text("Trade Alerts")').click()
        page.locator('button:has-text("My Trades")').click()
        page.locator('.book-grid').wait_for()
        page.locator(".book-history .sym-link").first.click()
        page.locator("#panel-body button:has-text(\"Notes\")").click()
        page.locator("#trade-qty").fill("1.5")
        page.locator("#trade-price").fill("100")
        page.locator(".add-btn").click()
        assert page.locator(".book-history tbody tr").count()==5
        page.locator("#trade-qty").fill("1")
        page.locator(".add-btn").click()
        assert page.locator(".book-history tbody tr").count()==6
        page.locator("[onclick=\"closeAnalysis()\"]").first.click()
        page.on("dialog",lambda dialog:dialog.accept())
        page.locator(".book-history button[data-remove]").first.click()
        assert page.locator(".book-history tbody tr").count()==5
        # Exercise failure modes without writing to any account.
        if width == 1366:
            data['/api/live/TCS'] = {}
            data['/api/price/TCS'] = {'price':3200}
            page.locator('button:text-is("Refresh prices")').click()
            page.wait_for_function("document.querySelector('.book-grid strong:last-child') && document.querySelector('.book-grid div:last-child strong').innerText==='—'")
            page.locator('text=(fallback)').first.wait_for()
            data['/api/price/TCS'] = {}
            page.locator('button:text-is("Refresh prices")').click()
            page.wait_for_function("document.querySelector('.book-note').innerText.includes('unavailable')")
            assert page.locator('.book-grid strong').nth(4).inner_text()=='—'
            data['/api/live/TCS'] = dict(ltp=3200,change=-10)
        assert not errors, errors
        page.close()
    b.close()
