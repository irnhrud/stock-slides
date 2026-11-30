#!/usr/bin/env python3
"""Compute price-only scenarios from supplied assumptions; no network or trading."""
import json
import math
import sys


def number(value, name, minimum=None, strict=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'{name} must be finite numeric')
    if minimum is not None and (value < minimum or (strict and value == minimum)):
        raise ValueError(f'{name} must be {">" if strict else ">="} {minimum}')
    return value


def calculate(data):
    price = number(data['price'], 'price', 0, True)
    years = number(data['years'], 'years', 0, True)
    target = number(data.get('target_return', .15), 'target_return', -1, True)
    scenarios = data['scenarios']
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError('scenarios must be a nonempty list')
    rows = []
    for s in scenarios:
        modes = ['terminal_price' in s,
                 'metric_per_share' in s or 'multiple' in s,
                 'equity_value' in s or 'shares' in s]
        if sum(modes) != 1:
            raise ValueError('Choose exactly one terminal value mode per scenario')
        if modes[0]:
            terminal = number(s['terminal_price'], 'terminal_price', 0)
        elif modes[1]:
            terminal = number(s['metric_per_share'], 'metric_per_share', 0) * number(s['multiple'], 'multiple', 0, True)
        else:
            terminal = number(s['equity_value'], 'equity_value', 0) / number(s['shares'], 'shares', 0, True)
        number(terminal, 'computed terminal price', 0)
        ratio = terminal / price
        cagr = ratio ** (1 / years) - 1
        entry = terminal / (1 + target) ** years
        doubling = math.log(2) / math.log1p(cagr) if cagr > 0 else None
        for name, value in [('price_cagr', cagr), ('entry_price', entry), ('multiple', ratio)]:
            number(value, name)
        rows.append({'name': s.get('name', 'scenario'), 'terminal_price': terminal,
                     'capital_multiple': ratio, 'price_return': ratio - 1,
                     'price_cagr': cagr, 'entry_price_for_target_return': entry,
                     'doubling_years_if_constant_return': doubling})
    return {'years': years, 'target_return': target,
            'basis': 'price only; excludes dividends, fees, tax and FX', 'scenarios': rows}


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ValueError('Usage: scenarios.py INPUT.json | - for stdin')
        if sys.argv[1] == '-':
            data = json.load(sys.stdin)
        else:
            with open(sys.argv[1], encoding='utf-8') as f:
                data = json.load(f)
        print(json.dumps(calculate(data), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, OverflowError, ZeroDivisionError) as exc:
        print(f'Invalid scenario input: {exc}', file=sys.stderr)
        sys.exit(2)
