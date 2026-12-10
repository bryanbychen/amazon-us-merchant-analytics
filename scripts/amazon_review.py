"""Build a consistent US account snapshot and an offline operating review."""
import argparse
from collections import defaultdict
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile

from amazon_source import orders, ledger
from warehouse import ROOT, inserts, run_mysql
from amazon_demo import make_demo

ORDER_COLUMNS = 'order_key item_key sku purchased channel item_status qty'.split()
POST_COLUMNS = ('source_line posted kind order_key sku release_status fee_group sales sales_tax shipping '
                'shipping_tax gift gift_tax regulatory regulatory_tax promos promo_tax withheld '
                'selling_fee fba_fee other_fee other_amount total').split()

QUERIES = {
    'orders': ('period,order_lines,order_count,shipped_orders,units', 'amz_sales'),
    'finance': ('period,ledger_lines,order_postings,refund_postings,gross,refunded,ads,statement_total,deferred',
                'amz_finance'),
    'skus': ('period,sku,units,gross,refunded,refunds,volume_rank', 'amz_sku_score'),
    'fees': ('period,category,cost', 'amz_fee_summary'),
    'ledger': ('period,kind,COUNT(*) AS n,SUM(total) AS amount', 'amz_post_scope GROUP BY period,kind'),
    'exceptions': ('posted,kind,order_key,sku,source_line,total', 'amz_match WHERE matched=0'),
    'open': ('purchased,order_key,sku,item_key,qty', 'amz_open_shipment'),
}


def report_sql():
    statements = []
    for name, (fields, source) in QUERIES.items():
        # Only static SQL definitions above generate identifiers and expressions.
        columns = [field.split(' AS ')[-1] for field in fields.split(',')]
        statements.append(f"SELECT JSON_ARRAY('{name}', {','.join(columns)}) "
                          f"FROM (SELECT {fields} FROM {source}) result_rows;")
    return '\n'.join(statements)


def load_and_review(args, order_rows, postings):
    schema = (ROOT / 'sql/003_amazon_account.sql').read_text(encoding='utf-8')
    run_mysql(args, schema)
    sql = ["SET SESSION sql_mode='STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION';",
           'START TRANSACTION;', 'UPDATE amz_snapshot SET revised=NOW(6) WHERE id=1;']
    for table in ('amz_posting', 'amz_order_line', 'amz_product', 'amz_day'):
        sql.append(f'DELETE FROM {table};')
    skus = sorted({r[2] for r in order_rows} | {r[4] for r in postings})
    days = sorted({r[3] for r in order_rows} | {r[1] for r in postings})
    sql.extend(inserts('amz_day', ('day_key',), ((d,) for d in days)))
    sql.extend(inserts('amz_product', ('sku',), ((s,) for s in skus)))
    for table, columns, rows in [('amz_order_line', ORDER_COLUMNS, order_rows), ('amz_posting', POST_COLUMNS, postings)]:
        sql.extend(inserts(table, columns, (tuple(map(str, r)) for r in rows)))
    sql.extend([report_sql(), 'COMMIT;'])
    data = {group: [] for group in QUERIES}
    for line in run_mysql(args, '\n'.join(sql)).splitlines():
        group, *values = json.loads(line, parse_float=Decimal)
        columns = [col.split(' AS ')[-1] for col in QUERIES[group][0].split(',')]
        data[group].append(dict(zip(columns, values, strict=True)))
    for rows in data.values():
        rows.sort(key=lambda row: tuple(row.values()))
    verify(data, order_rows, postings)
    data['range'] = [min(days), max(days)]
    return data


def verify(data, order_rows, postings):
    # Independent source totals, checked before report publication.
    for item in data['finance']:
        scope = item['period']
        rows = [r for r in postings if scope == 'ALL' or r[1][:7] == scope]
        gross = sum(r[7] for r in rows if r[2] == 'Order')
        refunds = -sum(r[7] for r in rows if r[2] == 'Refund')
        ads = -sum(r[-1] for r in rows if r[2] == 'Service Fee' and r[6] == 'Cost of Advertising')
        checks = (len(rows), gross, refunds, ads, sum(r[-1] for r in rows))
        if checks != tuple(item[k] for k in ('ledger_lines','gross','refunded','ads','statement_total')):
            raise ValueError(f'{scope}: source and warehouse ledger totals differ')
    for item in data['orders']:
        scope = item['period']
        rows = [r for r in order_rows if scope == 'ALL' or r[3][:7] == scope]
        units = sum(r[6] for r in rows if r[4:6] == ('Amazon.com','Shipped'))
        if (len(rows), len({r[0] for r in rows}), units) != (item['order_lines'],item['order_count'],item['units']):
            raise ValueError(f'{scope}: source and warehouse order totals differ')
    keys = {(r[0],r[2]) for r in order_rows}
    exceptions = {r[0] for r in postings if r[2] in ('Order','Refund') and (r[3],r[4]) not in keys}
    if exceptions != {r['source_line'] for r in data['exceptions']}:
        raise ValueError('source and warehouse exception sets differ')


def publish(path, data, demo):
    template = (ROOT / 'docs/account-template.html').read_text(encoding='utf-8')
    payload = json.dumps({**data, 'demo': demo}, ensure_ascii=False, default=int,
                         separators=(',', ':')).replace('<', '\\u003c')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix='.html', mode='w', encoding='utf-8') as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(template.replace('<!--ACCOUNT_DATA-->', payload))
        except BaseException:
            tmp.close()
            name.unlink(missing_ok=True)
            raise
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database', required=True, help='dedicated project schema (one account per schema)')
    p.add_argument('--user', default='analytics')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=3306)
    p.add_argument('--shared-memory-base-name')
    p.add_argument('--option-file',type=Path)
    p.add_argument('--output',type=Path,required=True)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo',action='store_true', help='generate the portfolio fixture')
    mode.add_argument('--orders',type=Path,nargs='+',help='non-overlapping order TXT extracts')
    p.add_argument('--statement',type=Path)
    args = p.parse_args()
    if bool(args.statement) == args.demo:
        p.error('--orders requires --statement; --demo supplies its own statement')
    with tempfile.TemporaryDirectory() as tmp:
        paths, statement = make_demo(Path(tmp)) if args.demo else (args.orders, args.statement)
        if args.output.resolve() in {p.resolve() for p in [*paths, statement]}:
            p.error('report path overlaps an input')
        data = load_and_review(args, orders(paths), ledger(statement))
        publish(args.output, data, args.demo)
    print(f'Verified snapshot and wrote {args.output}')


if __name__ == '__main__':
    main()
