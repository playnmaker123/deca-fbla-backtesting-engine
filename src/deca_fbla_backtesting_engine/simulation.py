"""Strategy-neutral, explicit-order, end-of-day short-account simulation.

No signals, forecasts, selection, ranking, automatic sizing, or planned exits.
The caller supplies every discretionary order and its whole-share quantity.
"""
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import math

VERSION = "explicit_orders_v1"
CENT = Decimal("0.01")


def dec(value):
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("Account values must be finite")
    return number


def money(value):
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def positive(value):
    try:
        return not isinstance(value, bool) and math.isfinite(float(value)) and float(value) > 0
    except (TypeError, ValueError, OverflowError):
        return False


def canonical(symbol):
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("A nonempty symbol is required")
    return symbol.strip().upper()


def iso_day(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Dates must use YYYY-MM-DD")
    return parsed


@dataclass(frozen=True)
class Rules:
    initial_equity: float = 100_000
    buying_power_multiple: float = 1.5
    security_equity_fraction: float = 0.30
    maintenance_fraction: float = 0.30
    commission: float = 5
    short_sale_fee_per_million: float = 0
    positive_cash_interest: float = 0.0075
    negative_cash_interest: float = 0.07
    margin_cure_days: int = 7
    minimum_entry_price: float = 3
    minimum_shares: int = 10
    require_eligibility: bool = True

    def __post_init__(self):
        for name, value in asdict(self).items():
            if name == "require_eligibility":
                if not isinstance(value, bool):
                    raise ValueError("require_eligibility must be boolean")
            elif isinstance(value, bool) or not isinstance(value, (int, float, Decimal)) or (not positive(value) and value != 0):
                raise ValueError(f"Invalid rule: {name}")
        if self.initial_equity <= 0 or self.buying_power_multiple <= 0:
            raise ValueError("Initial equity and buying power must be positive")
        if not 0 < self.security_equity_fraction <= 1 or not 0 <= self.maintenance_fraction <= 1:
            raise ValueError("Invalid account fractions")
        for name in ("minimum_shares", "margin_cure_days"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < (1 if name == "minimum_shares" else 0):
                raise ValueError(f"Invalid rule: {name}")


def replay(orders, quotes, sessions, *, start, end, rules=None):
    """Replay caller-authored orders in input order, using unadjusted closes.

    Order fields: order_id, symbol, date, action, quantity, order_type, optional
    limit_price and eligible. Actions are SHORT_SELL and SHORT_COVER. Covers may
    be partial. Orders are day-only. No discretionary order is ever generated.
    A breached margin cure can generate mandatory account-risk liquidation.
    Quotes are keyed by (uppercase symbol, YYYY-MM-DD).
    """
    rules = rules or Rules()
    first, last = iso_day(start), iso_day(end)
    if last < first:
        raise ValueError("End precedes start")
    if len(set(sessions)) != len(sessions) or list(sessions) != sorted(sessions):
        raise ValueError("Sessions must be unique and sorted")
    for session in sessions:
        iso_day(session)
    session_set = set(sessions)
    allowed = {"order_id", "symbol", "date", "action", "quantity", "order_type", "limit_price", "eligible"}
    grouped, seen = {}, set()
    for source in orders:
        if set(source) - allowed:
            raise ValueError("Unknown order fields; supply explicit execution instructions only")
        row = dict(source)
        if not isinstance(row.get("order_id"), str) or not row["order_id"] or row["order_id"] in seen:
            raise ValueError("Order IDs must be unique nonempty strings")
        seen.add(row["order_id"])
        when = iso_day(row["date"])
        if row["date"] not in session_set or not first <= when <= last:
            raise ValueError("Order date is outside the reporting window or exchange calendar")
        row["symbol"] = canonical(row["symbol"])
        if row["action"] not in ("SHORT_SELL", "SHORT_COVER"):
            raise ValueError("Unsupported action")
        qty = row["quantity"]
        if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
            raise ValueError("Quantity must be an explicit positive whole-share integer")
        row.setdefault("order_type", "MARKET")
        if row["order_type"] not in ("MARKET", "LIMIT"):
            raise ValueError("Unsupported order type")
        if row["order_type"] == "LIMIT" and not positive(row.get("limit_price")):
            raise ValueError("Limit orders need a positive limit_price")
        grouped.setdefault(row["date"], []).append(row)

    cash = money(rules.initial_equity)
    accrued = Decimal(0)
    positions, records, trades, curve, ledger = {}, [], [], [], []
    invalid, warnings = [], set()
    peak, margin_since, margin_calls = cash, None, 0
    processed = None

    def book(day, amount, kind, symbol=""):
        nonlocal cash
        amount = money(amount)
        cash += amount
        ledger.append(dict(date=day, symbol=symbol, kind=kind, amount=float(amount), cash=float(cash)))

    def exposure():
        return sum((p["quantity"] * p["mark"] for p in positions.values()), Decimal(0))

    def cover(day, symbol, quantity, price, record):
        p = positions[symbol]
        share = dec(quantity) / p["quantity"]
        fees, dividends = money(p["entry_fees"] * share), money(p["dividends"] * share)
        commission = money(rules.commission)
        book(day, -commission, "commission", symbol)
        pnl = money(dec(quantity) * (p["entry_price"] - price) - fees - dividends - commission)
        trades.append(dict(order_id=record["order_id"], symbol=symbol, entry_date=p["entry_date"],
                           exit_date=day, entry_price=float(p["entry_price"]), exit_price=float(price),
                           quantity=quantity, net_pnl=float(pnl), reason=record.get("reason", "caller_order")))
        p["quantity"] -= quantity
        p["entry_fees"] -= fees
        p["dividends"] -= dividends
        record.update(status="filled", fill_price=float(price))
        if not p["quantity"]:
            del positions[symbol]

    day = first
    while day <= last:
        ds, processed = day.isoformat(), day.isoformat()
        if day.weekday() == 5 and accrued:
            book(ds, accrued, "weekly_interest")
            accrued = Decimal(0)
        if ds in session_set:
            for symbol, p in list(positions.items()):
                q = quotes.get((symbol, ds), {})
                ratio = dec(q.get("split_ratio", 1))
                if ratio <= 0 or p["quantity"] * ratio != (p["quantity"] * ratio).to_integral_value():
                    invalid.append(f"unresolved_split:{symbol}:{ds}")
                    break
                p["quantity"] *= ratio
                p["mark"] /= ratio
                p["entry_price"] /= ratio
                if q.get("sec_suspended"):
                    invalid.append(f"unresolved_sec_settlement:{symbol}:{ds}")
                    break
                if q.get("mark_valid") is not True or not positive(q.get("close")):
                    invalid.append(f"unpriced_open_position:{symbol}:{ds}")
                    break
                dividend = money(dec(q.get("dividend_per_share", 0)) * p["quantity"])
                if dividend < 0:
                    raise ValueError("Dividend obligations cannot be negative")
                if dividend:
                    book(ds, -dividend, "short_dividend", symbol)
                    p["dividends"] += dividend
                price = dec(q["close"])
                book(ds, p["quantity"] * (p["mark"] - price), "short_mark", symbol)
                p["mark"] = price
            if invalid:
                break

            # Capture post-mark capacity. Caller order order is preserved; there
            # is no priority score or automatic allocation of remaining capital.
            due = (margin_since is not None and day > margin_since + timedelta(days=rules.margin_cure_days)
                   and cash < exposure() * dec(rules.maintenance_fraction))
            forced_symbols = set(positions) if due else set()
            if due:
                for symbol in sorted(forced_symbols):
                    q = quotes.get((symbol, ds), {})
                    record = dict(order_id=f"margin:{ds}:{symbol}", symbol=symbol, date=ds,
                                  action="SHORT_COVER", order_type="MARKET", quantity=int(positions[symbol]["quantity"]),
                                  reason="margin_liquidation", status="expired")
                    records.append(record)
                    if q.get("tradable") is True and q.get("submission_session_open", True):
                        cover(ds, symbol, record["quantity"], dec(q["close"]), record)

            for source in grouped.get(ds, []):
                record = {**source, "status": "rejected", "reason": "caller_order"}
                records.append(record)
                symbol, qty = record["symbol"], dec(record["quantity"])
                q = quotes.get((symbol, ds), {})
                reason = None
                if symbol in forced_symbols:
                    reason = "margin_liquidation_session"
                elif q.get("tradable") is not True or q.get("mark_valid") is not True or not positive(q.get("close")) or q.get("sec_suspended"):
                    reason = "missing_executable_close"
                elif not q.get("submission_session_open", True):
                    reason = "submission_session_closed"
                elif record["action"] == "SHORT_COVER" and (symbol not in positions or qty > positions[symbol]["quantity"]):
                    reason = "cover_exceeds_position"
                elif record["action"] == "SHORT_SELL" and symbol in positions:
                    reason = "position_already_open"
                elif record["action"] == "SHORT_SELL" and rules.require_eligibility and record.get("eligible") is not True:
                    reason = "eligibility_unverified"
                elif record["action"] == "SHORT_SELL" and record.get("eligible") is False:
                    reason = "ineligible"
                if reason:
                    record["rejection_reason"] = reason
                    continue
                price = dec(q["close"])
                if record["order_type"] == "LIMIT":
                    limit = dec(record["limit_price"])
                    if (record["action"] == "SHORT_COVER" and price > limit) or (record["action"] == "SHORT_SELL" and price < limit):
                        record.update(status="expired", rejection_reason="limit_not_met_at_close")
                        continue
                if record["action"] == "SHORT_COVER":
                    cover(ds, symbol, int(qty), price, record)
                    continue
                notional = qty * price
                fees = money(rules.commission) + money(notional * dec(rules.short_sale_fee_per_million) / 1_000_000)
                available = (cash - exposure() / dec(rules.buying_power_multiple)) * dec(rules.buying_power_multiple)
                if (cash <= 0 or price < dec(rules.minimum_entry_price) or qty < rules.minimum_shares
                        or notional > cash * dec(rules.security_equity_fraction)
                        or notional + dec(rules.buying_power_multiple) * fees > available):
                    record["rejection_reason"] = "execution_price_or_capacity"
                    continue
                book(ds, -money(rules.commission), "commission", symbol)
                if fees != money(rules.commission):
                    book(ds, -(fees - money(rules.commission)), "short_sale_fee", symbol)
                positions[symbol] = dict(quantity=qty, entry_price=price, mark=price,
                                         entry_date=ds, entry_fees=fees, dividends=Decimal(0))
                record.update(status="filled", fill_price=float(price))
            maintenance = exposure() * dec(rules.maintenance_fraction)
            if positions and cash < maintenance:
                if margin_since is None:
                    margin_since, margin_calls = day, margin_calls + 1
            else:
                margin_since = None
        accrued += cash * dec(rules.positive_cash_interest if cash >= 0 else rules.negative_cash_interest) / 365
        peak = max(peak, cash)
        curve.append(dict(date=ds, equity=float(cash), gross_short_exposure=float(exposure()),
                          buying_power=float((cash - exposure() / dec(rules.buying_power_multiple)) * dec(rules.buying_power_multiple)),
                          accrued_interest=float(accrued), drawdown_pct=float(100 * (1 - cash / peak)),
                          open_positions=len(positions), margin_call_since=margin_since.isoformat() if margin_since else None))
        day += timedelta(days=1)
    if positions:
        warnings.add("Open positions remain; the reporting boundary does not trigger an exit")
    summary = dict(version=VERSION, valid=not invalid, invalid_reasons=invalid, start=start, end=end,
                   last_processed_date=processed, ending_equity=float(cash) if not invalid else None,
                   net_pnl=float(cash - dec(rules.initial_equity)) if not invalid else None,
                   last_computed_equity=float(cash), accrued_unposted_interest=float(accrued),
                   closed_trades=len(trades), open_positions=len(positions), margin_calls=margin_calls,
                   executed_entries=sum(x["status"] == "filled" and x["action"] == "SHORT_SELL" for x in records),
                   rejected_orders=sum(x["status"] == "rejected" for x in records),
                   max_drawdown_pct=max((x["drawdown_pct"] for x in curve), default=0),
                   warnings=sorted(warnings), rules=asdict(rules), official_replica_certified=False)
    opened = [{"symbol": symbol, **{k:float(v) if isinstance(v, Decimal) else v for k,v in p.items()}} for symbol,p in positions.items()]
    return dict(summary=summary, orders=records, trades=trades, equity_curve=curve,
                cash_ledger=ledger, open_positions=opened)
