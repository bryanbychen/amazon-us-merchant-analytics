"""Read the US account's order extracts and one unified, posted-date statement."""
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

COMPONENTS = (
    'product sales', 'product sales tax', 'shipping credits', 'shipping credits tax',
    'gift wrap credits', 'giftwrap credits tax', 'Regulatory Fee', 'Tax On Regulatory Fee',
    'promotional rebates', 'promotional rebates tax', 'marketplace withheld tax',
    'selling fees', 'fba fees', 'other transaction fees', 'other',
)
ORDER_FIELDS = (
    'amazon-order-id', 'order-item-id', 'sku', 'purchase-date', 'sales-channel',
    'item-status', 'quantity', 'currency', 'item-price',
)
LEDGER_FIELDS = ('date/time', 'type', 'description', 'marketplace', 'order id', 'sku',
                 'Transaction Status', *COMPONENTS, 'total')


def cents(raw):
    try:
        value = Decimal((raw or '0').replace(',', '')) * 100
        if not value.is_finite() or value != value.to_integral_value():
            raise ValueError('amount must have at most two decimal places')
        return int(value)
    except InvalidOperation as exc:
        raise ValueError('invalid monetary amount') from exc


def records(path, fields, delimiter):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, delimiter=delimiter, strict=True)
        for row in reader:
            header = [value.strip() for value in row]
            if fields[0] in header:
                break
        else:
            raise ValueError(f'{path.name}: missing header')
        missing = set(fields) - set(header)
        if missing or len(set(header)) != len(header):
            raise ValueError(f'{path.name}: invalid header, missing {sorted(missing)}')
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(f'{path.name}:{reader.line_num}: wrong field count')
            yield reader.line_num, dict(zip(header, row))


def orders(paths):
    pacific = ZoneInfo('America/Los_Angeles')
    keys = set()
    result = []
    for path in paths:
        before = len(result)
        for n, r in records(path, ORDER_FIELDS, '\t'):
            key = tuple(r[k].strip() for k in ('amazon-order-id', 'order-item-id', 'sku'))
            if not all(key) or key in keys:
                raise ValueError(f'{path.name}:{n}: missing or overlapping order line key')
            keys.add(key)
            date = datetime.fromisoformat(r['purchase-date'].replace('Z', '+00:00'))
            if date.tzinfo is None:
                raise ValueError(f'{path.name}:{n}: timestamp needs a UTC offset')
            qty = int(r['quantity'])
            if qty < 0 or r['currency'] not in ('USD', '') or (not r['currency'] and cents(r['item-price'])):
                raise ValueError(f'{path.name}:{n}: unexpected quantity or currency')
            result.append((*key, date.astimezone(pacific).date().isoformat(),
                           r['sales-channel'], r['item-status'], qty))
        if len(result) == before:
            raise ValueError(f'{path.name}: empty order export')
    return result


def posted_day(raw):
    # Amazon prints an English US local timestamp, including its PDT/PST suffix.
    stamp, tz = raw.rsplit(' ', 1)
    if tz not in ('PST', 'PDT'):
        raise ValueError('expected a US Pacific statement')
    return datetime.strptime(stamp, '%b %d, %Y %I:%M:%S %p').date().isoformat()


def ledger(path):
    result = []
    for n, r in records(path, LEDGER_FIELDS, ','):
        parts = [cents(r[k]) for k in COMPONENTS]
        total = cents(r['total'])
        if sum(parts) != total:
            raise ValueError(f'{path.name}:{n}: components do not add to the posted total')
        if r['marketplace'].lower() not in ('', 'amazon.com'):
            raise ValueError(f'{path.name}:{n}: expected a single US account')
        kind = r['type']
        group = kind
        if kind in ('Service Fee', 'FBA Transaction fees'):
            # Fee descriptions label account charges. Order descriptions contain product names.
            group = r['description'].strip() or kind
        result.append((n, posted_day(r['date/time']), kind, r['order id'].strip(),
                       r['sku'].strip(), r['Transaction Status'], group, *parts, total))
    if not result:
        raise ValueError(f'{path.name}: empty statement')
    return result
