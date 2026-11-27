"""Paper estimate for the local lab built on AWS; USD, 730 hours/month."""
from decimal import Decimal, ROUND_HALF_UP
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = Decimal
lines = [
    ('1', 'EC2 web fleet', D('7.59'), D('7.59')*3, 'Replace: 3 x t3.micro; one per AZ'),
    ('2', 'Attached gp2 boot disks', D('0.80'), D('0.80')*3, 'Keep and scale: 3 x 8 GB'),
    ('3', 'Unattached old-db disk', D('10.00'), D('0'), 'Delete after ownership check; no retention requirement assumed'),
    ('4', 'Public IPv4', D('7.30'), D('0.005')*730*6, 'Replace: 3 web IPs + minimum 3 ALB IPs; release idle EIP'),
    ('5', 'Unused NAT gateway', D('33.75'), D('0'), 'Delete: public web egress; private DB has no internet route'),
    ('6', 'Idle load-test RDS', D('129.94'), D('0'), 'Delete after confirming no dependency'),
    ('7', 'Shop RDS plus storage', D('15.44'), D('15.44')*2, 'Replace: Multi-AZ; exercise approximation doubles compute/storage'),
    ('8', 'Excess backup storage', D('2.85'), D('2.85'), 'Keep: 30 GB excess; restore-tested backups'),
    ('9', 'CloudWatch Logs', D('5.30'), D('1.06'), 'Resize: 2 GB ingest and 2 GB stored; explicit retention'),
    ('10', 'ALB + one average LCU', D('0'), (D('0.0225')+D('0.008'))*730, 'Add: replaces single HAProxy; traffic assumption, not a measured AWS bill'),
]


def money(value):
    return str(value.quantize(D('0.01'), rounding=ROUND_HALF_UP))


if __name__ == '__main__':
    before = sum(row[2] for row in lines)
    after = sum(row[3] for row in lines)
    print('PAPER ESTIMATE | us-east-1 | USD | 730 h/month | exercise base prices')
    print(f'{"Line":<5}{"Service":<27}{"Before":>9}{"Next":>9}')
    for number, name, old, new, reason in lines:
        print(f'{number:<5}{name:<27}{money(old):>9}{money(new):>9}')
    print('TOTAL'.ljust(32) + money(before).rjust(9) + money(after).rjust(9))
    print('Monthly savings from rounded totals: $' + money(D(money(before))-D(money(after))))
    print('Three largest gross removals: $129.94 RDS + $33.75 NAT + $10.00 disk = $173.69')
    print('ALB = 730 * ($0.0225/h + 1 LCU * $0.008/LCU-h) = $' + money(lines[-1][3]))
    print('IPv4 = 6 * 730 * $0.005 = $21.90; more ALB IPs increase this.')
    print('Dev schedule example: 22 weekdays * 10 h * 3 web instances = 660 h;')
    print('saves 2190 - 660 = 1530 instance-hours, about $15.91 compute/month.')
    print('No production scheduling is applied; RDS/ALB/storage continue to cost money.')
    print('Excluded: tax, variable transfer, T3 surplus CPU credits and workload growth.')
    with (ROOT / 'cost-estimate.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['Line','Service','Last_month_USD','Next_month_USD','Decision_and_reason'])
        writer.writerows((n,s,money(o),money(v),r) for n,s,o,v,r in lines)
        writer.writerow(['TOTAL','',money(before),money(after),'Rounded only after summing exact estimates'])
