"""StockPro storage tests. Set STOCKPRO_TEST_DATABASE_URL only for a disposable test DB."""
import os
import tempfile
import unittest
import uuid
from unittest.mock import patch

import test_storage
from stockpro_db import AccountStore, Conflict, StorageUnavailable


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_storage.StorageTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_render_requires_database(self):
        with patch.dict(os.environ, RENDER='true', STOCKPRO_DATABASE_URL=''):
            with self.assertRaisesRegex(RuntimeError, 'STOCKPRO_DATABASE_URL'):
                self.fixture.load_app()

    def test_outage_does_not_look_like_invalid_password(self):
        with patch.dict(os.environ, STOCKPRO_DATABASE_URL='disconnected'), \
                patch.object(AccountStore, '__init__', return_value=None), \
                patch.object(AccountStore, 'account', side_effect=StorageUnavailable):
            c = self.fixture.load_app().app.test_client()
            response = c.post('/login', json={'email':'demo@example.invalid', 'password':'test-only'})
            self.assertEqual(response.status_code, 503)
            self.assertIn('Database', response.get_json()['error'])
            self.assertFalse((self.fixture.folder / 'users.json').exists())

    @unittest.skipUnless(os.getenv('STOCKPRO_TEST_DATABASE_URL'), 'needs an isolated PostgreSQL database')
    def test_redeploy(self):
        url = os.environ['STOCKPRO_TEST_DATABASE_URL']
        email = uuid.uuid4().hex + '@example.invalid'
        account = dict(email=email, name='Demo', password='only-for-test')
        data = dict(trades={}, notes={'TEST':'saved'}, watchlist={'TEST':{'sym':'TEST'}})
        with patch.dict(os.environ, STOCKPRO_DATABASE_URL=url):
            first = self.fixture.load_app().app.test_client()
            self.assertEqual(first.post('/register',json=account).status_code, 200)
            try:
                self.assertEqual(first.post('/api/portfolio/restore',json=data).status_code, 200)
                with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, STOCKPRO_DATA_DIR=folder):
                    app = self.fixture.load_app()
                    second = app.app.test_client()
                    self.assertEqual(second.post('/register',json=account).status_code, 409)
                    self.assertEqual(second.post('/login',json=account).status_code, 200)
                    self.assertEqual(second.get('/api/userdata').get_json(), data)
                    self.assertEqual(second.post('/api/portfolio/restore',json=data).status_code, 409)
                    def patch_item(client, collection, symbol, before, after):
                        return client.post('/api/userdata',json={'changes':[dict(
                            collection=collection,symbol=symbol,before=before,after=after)]})
                    # Distinct devices retain independent changes with real Postgres storage.
                    self.assertEqual(patch_item(first,'notes','TEST','saved','phone').status_code,200)
                    self.assertEqual(patch_item(second,'watchlist','OTHER',None,{'sym':'OTHER'}).status_code,200)
                    self.assertEqual(patch_item(second,'notes','TEST','saved','laptop').status_code,409)
                    saved = second.get('/api/userdata').get_json()
                    self.assertEqual(saved['notes'],{'TEST':'phone'})
                    self.assertEqual(set(saved['watchlist']),{'TEST','OTHER'})
                    a, b = app._accounts.load(email), app._accounts.load(email)
                    app._accounts.save(email, a)
                    with self.assertRaises(Conflict):
                        app._accounts.save(email, b)
            finally:
                with AccountStore(url).connection() as db:
                    db.execute("DELETE FROM stockpro_accounts WHERE email=%s", (email,))
