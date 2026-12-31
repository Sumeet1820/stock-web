"""Offline tests. Use temporary storage and stub external market services."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stockpro_storage import read_json, write_json, session_key, portfolio_path


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        env = patch.dict(os.environ, STOCKPRO_DATA_DIR=tmp.name, STOCKPRO_SECRET_KEY='', STOCKPRO_DATABASE_URL='', RENDER='')
        env.start()
        self.addCleanup(env.stop)

    def load_app(self):
        deps = {name: MagicMock() for name in
                ('stock_analyzer_v34', 'screener', 'screener_scraper', 'events_module')}
        spec = importlib.util.spec_from_file_location('app', ROOT / 'app.py')
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {**deps, 'app': module}), patch('threading.Thread.start'):
            spec.loader.exec_module(module)
        module.app.testing = True
        return module

    def test_private_folder_and_reload(self):
        backend = self.load_app()
        client = backend.app.test_client()
        self.assertEqual(client.get('/login').status_code, 200)
        self.assertEqual(client.get('/register').status_code, 200)
        signup = dict(name='Demo', email='demo@example.invalid', password='sample-test-only')
        self.assertTrue(client.post('/register', json=signup).get_json()['ok'])
        self.assertIn('portfolio.js', client.get('/').get_data(as_text=True))
        self.assertTrue((self.folder / 'users.json').exists())
        with client.session_transaction() as s:
            self.assertEqual(s['user_id'], signup['email'])
        record = portfolio_path(self.folder, signup['email'])
        write_json(record, {'trade_alerts':[{'id':1}]})
        trades = {'TEST':[dict(qty=2, price=30, type='BUY', date='2026-01-01')]}
        self.assertTrue(client.post('/api/userdata', json={'changes':[{'collection':'trades','symbol':'TEST','before':None,'after':trades['TEST']}]}).get_json()['ok'])
        client.get('/logout')
        self.assertEqual(client.get('/api/userdata').status_code, 401)
        self.assertEqual(client.post('/api/userdata', json={'notes':{}}).status_code, 401)
        other = self.load_app().app.test_client()
        self.assertTrue(other.post('/login', json=signup).get_json()['ok'])
        self.assertEqual(other.get('/api/userdata').get_json(),
                         {'trades':trades, 'trade_alerts':[{'id':1}]})

    def test_import_is_private_and_only_fills_empty_accounts(self):
        client = self.load_app().app.test_client()
        path = '/api/portfolio/restore'
        data = dict(watchlist={'TEST':{'sym':'TEST'}}, notes={'TEST':'check'}, trades={})
        self.assertEqual(client.post(path, json=data).status_code, 401)
        signup = dict(name='Demo', email='demo@example.invalid', password='test-example')
        client.post('/register', json=signup)
        self.assertEqual(client.post(path, json={**data, 'account':{}}).status_code, 400)
        self.assertEqual(client.post(path, json=data).status_code, 200)
        self.assertEqual(client.post(path, json=data).status_code, 409)
        self.assertEqual(client.get('/api/userdata').get_json(), data)


    def test_two_devices_merge_disjoint_edits_and_reject_conflicts(self):
        app = self.load_app()
        phone, laptop = app.app.test_client(), app.app.test_client()
        signup = dict(name='Demo', email='demo@example.invalid', password='test-example')
        self.assertEqual(phone.post('/register', json=signup).status_code, 200)
        self.assertEqual(laptop.post('/login', json=signup).status_code, 200)
        record = portfolio_path(self.folder, signup['email'])
        write_json(record, {'trade_alerts':[{'id':1}]})
        def save(client, collection, symbol, before, after):
            return client.post('/api/userdata', json={'changes':[dict(
                collection=collection, symbol=symbol, before=before, after=after)]})
        self.assertEqual(phone.get('/api/userdata').headers['Cache-Control'], 'no-store')
        self.assertEqual(phone.get('/api/userdata').get_json(), laptop.get('/api/userdata').get_json())
        self.assertEqual(save(phone, 'notes', 'TEST', None, 'phone note').status_code, 200)
        result = save(laptop, 'watchlist', 'TEST', None, {'sym':'TEST'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()['portfolio']['notes'], {'TEST':'phone note'})
        self.assertEqual(save(laptop, 'notes', 'TEST', None, 'laptop note').status_code, 409)
        self.assertEqual(save(phone, 'notes', 'TEST', 'phone note', 'edit').status_code, 200)
        self.assertEqual(save(laptop, 'notes', 'TEST', 'phone note', None).status_code, 409)
        trade = dict(type='BUY',qty=1,price=30,date='2026-01-01',logged='first')
        self.assertEqual(save(phone, 'trades', 'TEST', None, [trade]).status_code, 200)
        self.assertEqual(save(laptop, 'trades', 'TEST', None, [{**trade,'logged':'second'}]).status_code, 409)
        # Retry after a lost response is idempotent. Old-browser full writes fail closed.
        self.assertEqual(save(phone, 'trades', 'TEST', None, [trade]).status_code, 200)
        self.assertEqual(laptop.post('/api/userdata',json={'watchlist':{},'trades':{},'notes':{}}).status_code,409)
        self.assertEqual(save(laptop, 'trade_alerts','TEST',None,{}).status_code,400)
        self.assertEqual(laptop.post('/api/userdata',json={'changes':[dict(collection='notes',symbol='TEST',before='edit',after='wrong account')]},headers={'X-User-ID':'other@example.invalid'}).status_code,409)
        data = phone.get('/api/userdata').get_json()
        self.assertEqual(data['trades'], {'TEST':[trade]})
        self.assertEqual(data['notes'], {'TEST':'edit'})
        self.assertEqual(data['watchlist'], {'TEST':{'sym':'TEST'}})
        self.assertEqual(data['trade_alerts'], [{'id':1}])
        self.assertEqual(save(phone, 'watchlist','TEST',{'sym':'TEST'},None).status_code,200)
        self.assertEqual(save(laptop, 'notes','OTHER',None,'independent').status_code,200)
        self.assertEqual(phone.get('/api/userdata').get_json()['watchlist'],{})

    def test_local_storage_compare_and_save(self):
        from stockpro_db import Conflict
        app = self.load_app()
        path = self.folder / 'record.json'
        a, b = app._load_local_portfolio(path), app._load_local_portfolio(path)
        a['notes']['TEST'] = 'first'
        app._save_local_portfolio(path, a)
        b['watchlist']['TEST'] = {'sym':'TEST'}
        with self.assertRaises(Conflict):
            app._save_local_portfolio(path, b)
        self.assertEqual(app._load_local_portfolio(path)['notes'], {'TEST':'first'})


    def test_compare_and_save_retry_checks_original_preconditions(self):
        from stockpro_db import Conflict
        app = self.load_app()
        client = app.app.test_client()
        signup = dict(name='Demo', email='demo@example.invalid', password='test-example')
        client.post('/register',json=signup)
        path = portfolio_path(self.folder,signup['email'])
        write_json(path,{'notes':{},'trade_alerts':[{'id':1}]})
        save = app._save_local_portfolio
        count = 0
        def competing_write(file,data):
            nonlocal count
            count += 1
            if count == 1:
                newer = app._load_local_portfolio(file)
                newer['notes']['OTHER'] = 'remote'
                newer['trade_alerts'].append({'id':2})
                save(file,newer)
            return save(file,data)
        payload = {'changes':[dict(collection='notes',symbol='TEST',before=None,after='local')]}
        with patch.object(app,'_save_local_portfolio',side_effect=competing_write):
            self.assertEqual(client.post('/api/userdata',json=payload).status_code,200)
        result = client.get('/api/userdata').get_json()
        self.assertEqual(result['notes'], {'TEST':'local','OTHER':'remote'})
        self.assertEqual(result['trade_alerts'], [{'id':1},{'id':2}])
        count = 0
        def competing_same_symbol(file,data):
            nonlocal count
            count += 1
            if count == 1:
                newer = app._load_local_portfolio(file)
                newer['notes']['TEST'] = 'other device'
                save(file,newer)
            return save(file,data)
        payload['changes'][0].update(before='local',after='my edit')
        with patch.object(app,'_save_local_portfolio',side_effect=competing_same_symbol):
            self.assertEqual(client.post('/api/userdata',json=payload).status_code,409)
        self.assertEqual(client.get('/api/userdata').get_json()['notes']['TEST'],'other device')

    def test_private_settings(self):
        self.assertEqual(session_key(self.folder), session_key(self.folder))
        with patch.dict(os.environ, STOCKPRO_SECRET_KEY='test-setting'):
            self.assertEqual(session_key(self.folder), 'test-setting')

    def test_incomplete_write_preserves_previous_record(self):
        p = self.folder / 'record.json'
        write_json(p, {'value':'ok'})
        with self.assertRaises(TypeError):
            write_json(p, {'value':object()})
        self.assertEqual(read_json(p), {'value':'ok'})
        p.write_text('{', encoding='utf-8')
        with self.assertRaises(json.JSONDecodeError):
            read_json(p)


if __name__ == '__main__':
    unittest.main()
