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
        env = patch.dict(os.environ, STOCKPRO_DATA_DIR=tmp.name, STOCKPRO_SECRET_KEY='',
                         STOCKPRO_RECOVERY_FILE=str(self.folder/'input.json'))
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
        self.assertTrue(client.post('/api/userdata', json={'trades':trades}).get_json()['ok'])
        client.get('/logout')
        self.assertEqual(client.get('/api/userdata').status_code, 401)
        self.assertEqual(client.post('/api/userdata', json={'notes':{}}).status_code, 401)
        other = self.load_app().app.test_client()
        self.assertTrue(other.post('/login', json=signup).get_json()['ok'])
        self.assertEqual(other.get('/api/userdata').get_json(),
                         {'trades':trades, 'trade_alerts':[{'id':1}]})

    def test_recovery_on_first_run_only(self):
        from werkzeug.security import generate_password_hash
        signup = dict(name='Owner', email='owner@example.invalid', password='demo-local-test')
        initial = {'watchlist':{'TEST':{}}, 'notes':{}, 'trades':{}}
        record = {**signup, 'password':generate_password_hash(signup['password'])}
        write_json(self.folder/'input.json', dict(version=1, account=record, portfolio=initial))
        client = self.load_app().app.test_client()
        self.assertTrue(client.post('/login',json=signup).get_json()['ok'])
        self.assertEqual(client.get('/api/userdata').get_json(), initial)
        client.post('/api/userdata',json={'notes':{'TEST':'latest edit'}})
        other = self.load_app().app.test_client()
        self.assertTrue(other.post('/login',json=signup).get_json()['ok'])
        self.assertEqual(other.get('/api/userdata').get_json()['notes']['TEST'], 'latest edit')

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
