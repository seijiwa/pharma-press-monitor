import unittest
from unittest.mock import patch
import publish_generated as pub


def checks(catalog=False, outcome='success'):
    return {'check_runs':[dict(name='validate-catalog' if catalog else pub.CONTEXT,
        app={'id':pub.APP_ID,'slug':'github-actions' if catalog else 'ledger'},
        conclusion=outcome,status='completed' if outcome else 'queued',html_url='test')]}


class CatalogWait(unittest.TestCase):
    base = {'object':{'sha':'base'}}

    def wait(self, *responses):
        with patch.object(pub,'api',side_effect=responses), patch.object(pub.time,'sleep'):
            return pub.wait_for_check('head','base')

    def test_wait_for_catalog(self):
        self.assertTrue(self.wait(self.base,checks(),checks(True,None),self.base,checks(),checks(True)))

    def test_missing_gate(self):
        self.assertFalse(self.wait(self.base,{'check_runs':[]},{'object':{'sha':'moved'}}))

    def test_failed_catalog(self):
        with self.assertRaises(ValueError):
            self.wait(self.base,checks(),checks(True,'failure'))

    def test_failed_gate(self):
        with self.assertRaises(ValueError):
            self.wait(self.base,checks(False,'failure'))
