import argparse
import csv
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / 'scripts'))
from amazon_demo import make_demo
from amazon_review import load_and_review, publish
from amazon_source import ORDER_FIELDS, cents, ledger, orders


class AmazonSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.files, self.statement = make_demo(self.directory)

    def test_overlapping_orders_fail(self):
        with self.assertRaisesRegex(ValueError,'overlapping'):
            orders(self.files * 2)

    def test_duplicate_postings_keep_separate_source_lines(self):
        with self.statement.open(encoding='utf-8') as stream:
            lines = stream.readlines()
        with self.statement.open('a',encoding='utf-8') as stream:
            stream.write(lines[-1])
        rows = ledger(self.statement)
        self.assertEqual(rows[-1][1:],rows[-2][1:])
        self.assertNotEqual(rows[-1][0],rows[-2][0])

    def test_pacific_month_across_standard_and_daylight_time(self):
        with self.files[0].open('w',newline='',encoding='utf-8') as stream:
            w = csv.writer(stream,delimiter='\t')
            w.writerow(ORDER_FIELDS)
            for n,stamp in enumerate(['2026-02-01T07:30:00+00:00','2026-07-01T06:30:00+00:00']):
                w.writerow(['A',str(n),'SKU',stamp,'Amazon.com','Shipped',1,'USD','12.00'])
        self.assertEqual([r[3] for r in orders(self.files)],['2026-01-31','2026-06-30'])

    def test_statement_components_must_reconcile(self):
        lines = self.statement.read_text(encoding='utf-8').splitlines()
        cols = lines[-1].rsplit(',',1)
        lines[-1] = cols[0] + ',999'
        self.statement.write_text('\n'.join(lines)+'\n',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'posted total'):
            ledger(self.statement)

    def test_cent_precision(self):
        self.assertEqual(cents('-1,234.15'),-123415)
        with self.assertRaises(ValueError):
            cents('1.001')

    def test_script_data_is_escaped(self):
        path = self.directory / 'report.html'
        publish(path,{'name':'</script><script>alert(1)</script>'},False)
        source = path.read_text(encoding='utf-8').split('id="payload">')[1].split('</script>')[0]
        self.assertEqual(json.loads(source)['name'],'</script><script>alert(1)</script>')


@unittest.skipUnless(os.environ.get('PROJECT_A_TEST_DATABASE'),'requires a disposable MySQL 8 schema')
class AmazonWarehouseTests(unittest.TestCase):
    def test_snapshot_grain_and_reconciliation(self):
        db = os.environ['PROJECT_A_TEST_DATABASE']
        if not db.startswith('project_a_test_'):
            self.fail('integration tests require a dedicated project_a_test_* database')
        option = os.environ.get('PROJECT_A_TEST_OPTION_FILE')
        args = argparse.Namespace(database=db,user=os.environ.get('PROJECT_A_TEST_USER','analytics'),
                host=os.environ.get('PROJECT_A_TEST_HOST','127.0.0.1'),port=int(os.environ.get('PROJECT_A_TEST_PORT',3306)),
                option_file=Path(option) if option else None,shared_memory_base_name=os.environ.get('PROJECT_A_TEST_SHARED_MEMORY'))
        with tempfile.TemporaryDirectory() as tmp:
            paths, statement = make_demo(Path(tmp))
            o,p = orders(paths),ledger(statement)
            # An order may contain two distinct item IDs for the same SKU.
            original = next(r for r in o if r[5]=='Shipped')
            o.append((original[0],'SECOND-ITEM',*original[2:]))
            data = load_and_review(args,o,p)
            self.assertEqual(data,load_and_review(args,o,p))
        all_fin = next(r for r in data['finance'] if r['period']=='ALL')
        self.assertEqual(all_fin['ads'],18600)
        self.assertEqual(len(data['exceptions']),2)
        self.assertEqual(len(data['open']),2)
        scores = [r for r in data['skus'] if r['period']=='ALL']
        self.assertEqual(sum(r['gross'] for r in scores),all_fin['gross'])
        self.assertEqual(sum(r['units'] for r in scores),sum(r[6] for r in o if r[5]=='Shipped'))
