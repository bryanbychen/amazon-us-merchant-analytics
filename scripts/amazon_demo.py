"""Deterministic fictional US store fixture for the portfolio and end-to-end checks."""
import csv
from datetime import date, datetime, timedelta
from pathlib import Path

from amazon_source import ORDER_FIELDS, LEDGER_FIELDS


def make_demo(folder: Path):
    orders = folder / 'demo-orders.txt'
    statement = folder / 'demo-statement.csv'
    items = []
    postings = []
    def posting(day, kind, order='', sku='', desc='', status='Released', **parts):
        when = day.strftime('%b %d, %Y') + ' 2:00:00 PM PST'
        row = dict(zip(LEDGER_FIELDS[:7], [when,kind,desc,'amazon.com',order,sku,status]))
        row.update({k: f'{v / 100:.2f}' for k,v in parts.items()})
        row['total'] = f'{sum(parts.values()) / 100:.2f}'
        postings.append(row)

    names = ('DEMO-COPPER','DEMO-GLASS','DEMO-PEARL','DEMO-ONYX')
    for month, count in [(1,23),(2,31)]:
        for i in range(count):
            day = date(2026,month,1+i%24)
            sku = names[(i % 7) % 4]
            key = f'EXAMPLE-{month}-{i:03d}'
            item = f'LINE-{month}-{i}'
            qty = 1 + int(i%6==0)
            price = qty*(1200+100*names.index(sku))
            status = 'Cancelled' if i%13==0 else 'Shipped'
            items.append([key,item,sku,day.isoformat()+'T20:00:00+00:00','Amazon.com',
                          status,qty,'USD',f'{price/100:.2f}'])
            if status == 'Shipped' and i != count-1:
                posting(day+timedelta(days=1),'Order',key,sku,
                        status='Deferred' if i==20 else 'Released',
                        **{'product sales':price,'selling fees':-165*qty,'fba fees':-275*qty})
                if i%7==1:
                    posting(day+timedelta(days=4),'Refund',key,sku,**{'product sales':-1300,'selling fees':150})
        posting(date(2026,month,25),'Service Fee',desc='Cost of Advertising',**{'other transaction fees':-6200*month})
        posting(date(2026,month,26),'Transfer',desc='Disbursement',other=-9000)
    posting(date(2026,1,2),'Order','EXAMPLE-PRIOR','DEMO-ONYX',**{'product sales':1500,'fba fees':-275})
    posting(date(2026,1,3),'Refund','EXAMPLE-OLD','DEMO-GLASS',**{'product sales':-1300})
    with orders.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f,delimiter='\t')
        w.writerow(ORDER_FIELDS)
        w.writerows(items)
    with statement.open('w',encoding='utf-8',newline='') as f:
        f.write('All amounts in USD, unless specified\n')
        w=csv.DictWriter(f,fieldnames=LEDGER_FIELDS)
        w.writeheader()
        w.writerows(postings)
    return [orders],statement
