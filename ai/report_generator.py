from decimal import Decimal


def money(cents):
    return f'{Decimal(cents)/100:,.2f} 元'


def report(source, groups, narrative):
    s = source['summary']
    daily = money(s['daily_paid']) if s['daily_paid'] is not None else '缺少前日快照，无法计算'
    rate = f"{Decimal(s['paid'])*100/s['due']:.2f}%" if s['due'] else '无应收'
    lines = [f"{s['date']} 收缴日报",f"当日收缴 {daily}",
             f"本月应收 {money(s['due'])}，累计实收 {money(s['paid'])}，收缴率 {rate}",
             f"待收 {money(s['balance'])}，未结清 {len(source['bills'])} 笔",'重点欠费原因']
    lines.extend(f"{name} · {money(group['balance'])} · {group['share']}%" for name,group in groups.items())
    if not groups:
        lines.append('无欠费')
    lines.append('重点跟进对象')
    for b in list(source['bills'].values())[:5]:
        lines.append(f"{b['merchant']} · {b['deadline_status']} · {money(b['balance_cents'])}")
    lines.extend(['下一步工作建议',narrative['actions']])
    return '\n'.join(lines)
