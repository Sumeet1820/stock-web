"""Two real browser contexts, real Flask sync routes, temporary JSON records.
Market services are intercepted; no live account or external requests are used.
Run: TEST_CHROMIUM=/usr/bin/chromium python tests/sync_browser.py
"""
import json
import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from test_storage import StorageTests
from stockpro_storage import portfolio_path, write_json

ROOT = Path(__file__).resolve().parents[1]
fixture = StorageTests()
fixture.setUp()
try:
    backend = fixture.load_app()
    phone, laptop = backend.app.test_client(), backend.app.test_client()
    signup = dict(name='Demo',email='demo@example.invalid',password='example-test')
    assert phone.post('/register',json=signup).status_code == 200
    assert laptop.post('/login',json=signup).status_code == 200
    write_json(portfolio_path(fixture.folder,signup['email']),{'trade_alerts':[{'id':1}]})
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv('TEST_CHROMIUM'),args=['--no-sandbox'])
        def device(client, width):
            page = browser.new_page(viewport={'width':width,'height':850},accept_downloads=True)
            page.on('pageerror', lambda error: errors.append(str(error)))
            def mock(route):
                url = urlparse(route.request.url)
                if url.hostname != 'local.test':
                    return route.fulfill(body='',content_type='application/javascript')
                if url.path.startswith('/static/'):
                    return route.fulfill(path=ROOT / url.path[1:])
                if url.path in ('/','/api/me','/api/userdata','/api/portfolio/restore'):
                    response = client.open(url.path,method=route.request.method,
                        data=route.request.post_data or None,content_type='application/json')
                    return route.fulfill(status=response.status_code,body=response.get_data(),
                                        content_type=response.content_type)
                return route.fulfill(json=[] if url.path == '/api/indices' else {})
            page.route('**/*',mock)
            page.goto('https://local.test/#home-tradelog')
            page.wait_for_function('_syncBase !== null && !_syncLoading')
            return page
        a, b = device(phone,390), device(laptop,1366)
        def idle(page):
            page.wait_for_function('_syncTimer === null && !_syncBusy')
        def server():
            return phone.get('/api/userdata').get_json()

        # A stale laptop watchlist edit must not erase a phone note.
        a.evaluate("notesSave('TEST','phone note')")
        idle(a)
        b.evaluate("wlAdd('TEST',{name:'Demo',price:20})")
        idle(b)
        assert server()['notes'] == {'TEST':'phone note'}
        assert b.evaluate("notesGet('TEST')") == 'phone note'
        assert server()['watchlist']['TEST']['sym'] == 'TEST'
        # Laptop and phone now share a note base. Concurrent same-symbol edits
        # cannot both win, and the losing edit stays in that tab and its export.
        a.evaluate("notesSave('TEST','phone edit')")
        idle(a)
        b.evaluate("notesSave('TEST','laptop edit')")
        b.wait_for_function('_syncBlocked && !_syncBusy')
        assert server()['notes']['TEST'] == 'phone edit'
        assert b.evaluate("notesGet('TEST')") == 'laptop edit'
        assert b.locator('#portfolio-sync-status').is_visible()
        with b.expect_download() as download:
            b.get_by_role('button',name='Download local copy').click()
        assert json.loads(download.value.path().read_text())['notes']['TEST'] == 'laptop edit'
        b.on('dialog',lambda dialog:dialog.accept())
        b.reload()
        b.wait_for_function('_syncBlocked && _syncBase !== null')
        assert b.evaluate("notesGet('TEST')") == 'laptop edit'
        b.get_by_role('button',name='Load server copy').click()
        b.wait_for_function("!_syncBlocked && notesGet('TEST') === 'phone edit'")
        # Trade added by one device, another edits a different symbol.
        a.evaluate("tradesAdd('TEST',{type:'BUY',qty:2,price:30,date:'2026-01-01',logged:'first'})")
        idle(a)
        b.evaluate("tradesAdd('OTHER',{type:'BUY',qty:1,price:10,date:'2026-01-01',logged:'second'})")
        idle(b)
        assert set(server()['trades']) == {'TEST','OTHER'}
        assert server()['trade_alerts'] == [{'id':1}]
        # A stale cache cannot resurrect a deletion after fresh load.
        a.evaluate("tradesDel('TEST',0)")
        idle(a)
        b.reload()
        b.wait_for_function('_syncBase !== null && !_syncLoading')
        assert b.evaluate("tradesGet('TEST').length") == 0
        assert 'TEST' not in server()['trades']
        # Old localStorage snapshots are offered for recovery, never merged.
        b.evaluate("localStorage.setItem(_cacheKey('notes_v1'), JSON.stringify({TEST:'stale cache',LEGACY:'old local'}))")
        b.reload()
        b.wait_for_function('_syncBase !== null && !_syncLoading')
        assert b.evaluate("notesGet('TEST')") == 'phone edit'
        assert b.evaluate("notesGet('LEGACY')") == ''
        assert b.get_by_role('button',name='Download older copy').is_visible()
        b.get_by_role('button',name='Dismiss older copy notice').click()
        # A temporary network failure keeps the editor's draft and retry is safe.
        b.evaluate('''() => { window._normalFetch = window.fetch;
            window.fetch = (url,opts) => url === '/api/userdata' && opts?.method === 'POST'
              ? Promise.reject(new Error('Offline simulation')) : window._normalFetch(url,opts); }''')
        b.evaluate("notesSave('OFFLINE','keep this')")
        b.wait_for_function('_syncBlocked && !_syncBusy')
        assert b.evaluate("notesGet('OFFLINE')") == 'keep this'
        assert 'OFFLINE' not in server()['notes']
        b.evaluate("window.fetch = window._normalFetch")
        b.get_by_role('button',name='Retry sync').click()
        idle(b)
        assert server()['notes']['OFFLINE'] == 'keep this'
        # A second edit while a save is in flight must survive the first response.
        b.evaluate('''() => { window._normalFetch = window.fetch;
            window.fetch = async (url,opts) => {
              const response = await window._normalFetch(url,opts);
              if (url === '/api/userdata' && opts?.method === 'POST' && !window._releaseSync) {
                await new Promise(resolve => { window._releaseSync = resolve; });
              }
              return response;
            }; }''')
        b.evaluate("notesSave('QUEUE1','first')")
        b.wait_for_function('typeof window._releaseSync === "function"')
        b.evaluate("notesSave('QUEUE2','second')")
        b.evaluate("window._releaseSync()")
        b.wait_for_function("_syncTimer === null && !_syncBusy && !_syncBlocked")
        assert server()['notes']['QUEUE1'] == 'first'
        assert server()['notes']['QUEUE2'] == 'second'
        assert not errors, errors
        browser.close()
    print('PASS: two-device disjoint edits, conflict draft/export/reload, trade deletion and alert preservation')
finally:
    fixture.doCleanups()
