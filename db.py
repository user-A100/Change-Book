"""SQLite 数据层：交易、分类规则、退款关联和统计。"""
from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

import categorizer
import config


@contextmanager
def connect():
    config.ensure_dirs()
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id TEXT NOT NULL UNIQUE,
                merchant_order_id TEXT NOT NULL DEFAULT '',
                occurred_at TEXT NOT NULL,
                tx_type TEXT NOT NULL DEFAULT '',
                counterparty TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                direction TEXT NOT NULL CHECK(direction IN ('expense','income','neutral')),
                amount REAL NOT NULL CHECK(amount >= 0),
                payment_method TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '其他',
                category_source TEXT NOT NULL DEFAULT 'rule',
                is_consumption INTEGER NOT NULL DEFAULT 0,
                is_refund INTEGER NOT NULL DEFAULT 0,
                refund_of INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
                source_file TEXT NOT NULL DEFAULT '',
                raw_json TEXT NOT NULL DEFAULT '{}',
                imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_transactions_time ON transactions(occurred_at);
            CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions(category);
            CREATE INDEX IF NOT EXISTS idx_transactions_direction ON transactions(direction);
            CREATE INDEX IF NOT EXISTS idx_transactions_counterparty ON transactions(counterparty);
            CREATE INDEX IF NOT EXISTS idx_transactions_merchant_order ON transactions(merchant_order_id);

            CREATE TABLE IF NOT EXISTS category_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT NOT NULL UNIQUE COLLATE NOCASE,
                category TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        count = conn.execute("SELECT COUNT(*) FROM category_rules").fetchone()[0]
        if count == 0:
            conn.executemany(
                "INSERT INTO category_rules(keyword, category) VALUES (?, ?)",
                list(categorizer.DEFAULT_RULES.items()),
            )


def get_rules() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, keyword, category FROM category_rules ORDER BY category, LENGTH(keyword) DESC, keyword"
        ).fetchall()
    return [dict(row) for row in rows]


def add_rule(keyword: str, category: str) -> dict:
    keyword, category = keyword.strip(), category.strip()
    if not keyword or not category:
        raise ValueError("关键词和分类不能为空")
    with connect() as conn:
        conn.execute(
            "INSERT INTO category_rules(keyword, category) VALUES (?, ?) "
            "ON CONFLICT(keyword) DO UPDATE SET category=excluded.category",
            (keyword, category),
        )
        row = conn.execute("SELECT id, keyword, category FROM category_rules WHERE keyword=?", (keyword,)).fetchone()
    return dict(row)


def delete_rule(rule_id: int) -> bool:
    with connect() as conn:
        cursor = conn.execute("DELETE FROM category_rules WHERE id=?", (rule_id,))
    return cursor.rowcount > 0


def insert_transactions(rows: list[dict]) -> dict:
    if not rows:
        return {"inserted": 0, "duplicates": 0, "refunds_linked": 0}
    fields = (
        "transaction_id", "merchant_order_id", "occurred_at", "tx_type", "counterparty",
        "description", "direction", "amount", "payment_method", "status", "note", "category",
        "is_consumption", "is_refund", "source_file", "raw_json",
    )
    placeholders = ",".join("?" for _ in fields)
    inserted = 0
    with connect() as conn:
        for row in rows:
            cursor = conn.execute(
                f"INSERT OR IGNORE INTO transactions ({','.join(fields)}) VALUES ({placeholders})",
                tuple(row.get(field, "") for field in fields),
            )
            inserted += cursor.rowcount
    linked = link_refunds()
    return {"inserted": inserted, "duplicates": len(rows) - inserted, "refunds_linked": linked}


def link_refunds() -> int:
    linked = 0
    with connect() as conn:
        refunds = conn.execute(
            "SELECT * FROM transactions WHERE is_refund=1 AND refund_of IS NULL ORDER BY occurred_at"
        ).fetchall()
        for refund in refunds:
            candidate = None
            if refund["merchant_order_id"]:
                candidate = conn.execute(
                    """SELECT * FROM transactions
                       WHERE is_refund=0 AND direction='expense' AND merchant_order_id=?
                         AND occurred_at<=? ORDER BY occurred_at DESC LIMIT 1""",
                    (refund["merchant_order_id"], refund["occurred_at"]),
                ).fetchone()
            if candidate is None:
                candidate = conn.execute(
                    """SELECT * FROM transactions
                       WHERE is_refund=0 AND direction='expense' AND counterparty=? AND amount=?
                         AND occurred_at<=? ORDER BY occurred_at DESC LIMIT 1""",
                    (refund["counterparty"], refund["amount"], refund["occurred_at"]),
                ).fetchone()
            if candidate:
                conn.execute(
                    "UPDATE transactions SET refund_of=?, category=?, category_source='refund' WHERE id=?",
                    (candidate["id"], candidate["category"], refund["id"]),
                )
                linked += 1
    return linked


def _filters(args: dict) -> tuple[str, list]:
    clauses, params = ["1=1"], []
    if str(args.get("id", "")).isdigit():
        clauses.append("id=?"); params.append(int(args["id"]))
    if args.get("start"):
        clauses.append("occurred_at>=?"); params.append(args["start"] + " 00:00:00")
    if args.get("end"):
        clauses.append("occurred_at<=?"); params.append(args["end"] + " 23:59:59")
    if args.get("direction"):
        clauses.append("direction=?"); params.append(args["direction"])
    if args.get("category"):
        clauses.append("category=?"); params.append(args["category"])
    if args.get("consumption") in (True, "1", 1):
        clauses.append("is_consumption=1")
    if args.get("net_consumption") in (True, "1", 1):
        clauses.append("(is_consumption=1 OR (is_refund=1 AND refund_of IS NOT NULL))")
    if args.get("non_refund_income") in (True, "1", 1):
        clauses.append("direction='income' AND is_refund=0")
    if args.get("q"):
        needle = f"%{args['q'].strip()}%"
        clauses.append("(counterparty LIKE ? OR description LIKE ? OR tx_type LIKE ? OR note LIKE ? OR transaction_id LIKE ?)")
        params.extend([needle] * 5)
    return " AND ".join(clauses), params


def list_transactions(args: dict) -> dict:
    where, params = _filters(args)
    page = max(1, int(args.get("page", 1)))
    page_size = min(100, max(10, int(args.get("page_size", 30))))
    order_by = {
        "amount_desc": "amount DESC, occurred_at DESC, id DESC",
        "amount_asc": "amount ASC, occurred_at DESC, id DESC",
        "time_asc": "occurred_at ASC, id ASC",
    }.get(args.get("sort"), "occurred_at DESC, id DESC")
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM transactions WHERE {where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM transactions WHERE {where} ORDER BY {order_by} LIMIT ? OFFSET ?",
            [*params, page_size, (page - 1) * page_size],
        ).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "page": page, "page_size": page_size}


def update_transaction(tx_id: int, category: str | None = None, is_consumption: bool | None = None) -> dict | None:
    sets, params = [], []
    if category is not None and category.strip():
        sets.extend(["category=?", "category_source='manual'"])
        params.append(category.strip())
    if is_consumption is not None:
        sets.append("is_consumption=?")
        params.append(int(bool(is_consumption)))
    if not sets:
        raise ValueError("没有需要保存的更改")
    params.append(tx_id)
    with connect() as conn:
        conn.execute(f"UPDATE transactions SET {', '.join(sets)} WHERE id=?", params)
        row = conn.execute("SELECT * FROM transactions WHERE id=?", (tx_id,)).fetchone()
    return dict(row) if row else None


def rebuild_categories() -> int:
    rules = get_rules()
    changed = 0
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, tx_type, counterparty, description, note, direction, category_source, is_refund "
            "FROM transactions WHERE category_source!='manual'"
        ).fetchall()
        for row in rows:
            if row["is_refund"]:
                continue
            text = " ".join((row["tx_type"], row["counterparty"], row["description"], row["note"]))
            category = categorizer.classify(text, rules)
            consumption = int(categorizer.is_consumption(row["tx_type"], row["direction"], category))
            conn.execute("UPDATE transactions SET category=?, is_consumption=? WHERE id=?", (category, consumption, row["id"]))
            changed += 1
    link_refunds()
    return changed


def categories() -> list[str]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT category FROM transactions UNION SELECT category FROM category_rules ORDER BY category"
        ).fetchall()
    return [row[0] for row in rows if row[0]]


def _period_net(conn, start: str | None = None, end: str | None = None) -> tuple[float, float, float]:
    clause, params = "", []
    if start:
        clause += " AND occurred_at>=?"; params.append(start + " 00:00:00")
    if end:
        clause += " AND occurred_at<=?"; params.append(end + " 23:59:59")
    gross = conn.execute(f"SELECT COALESCE(SUM(amount),0) FROM transactions WHERE is_consumption=1 {clause}", params).fetchone()[0]
    refunds = conn.execute(f"SELECT COALESCE(SUM(amount),0) FROM transactions WHERE is_refund=1 AND refund_of IS NOT NULL {clause}", params).fetchone()[0]
    return round(gross - refunds, 2), round(gross, 2), round(refunds, 2)


def summary() -> dict:
    today = datetime.now().date()
    month_start = today.replace(day=1).isoformat()
    previous_end = today.replace(day=1) - timedelta(days=1)
    previous_start = previous_end.replace(day=1).isoformat()
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        income = conn.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE direction='income' AND is_refund=0").fetchone()[0]
        cash_expense = conn.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE direction='expense'").fetchone()[0]
        neutral = conn.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE direction='neutral'").fetchone()[0]
        net, gross, refunded = _period_net(conn)
        month_net, _, _ = _period_net(conn, month_start)
        previous_net, _, _ = _period_net(conn, previous_start, previous_end.isoformat())
        active_days = conn.execute("SELECT COUNT(DISTINCT DATE(occurred_at)) FROM transactions").fetchone()[0]
        max_row = conn.execute(
            "SELECT id, amount, counterparty, occurred_at FROM transactions WHERE is_consumption=1 ORDER BY amount DESC LIMIT 1"
        ).fetchone()
        largest_periods = {}
        if max_row:
            date = max_row["occurred_at"][:10]
            largest_periods["transaction"] = {
                "amount": round(max_row["amount"], 2), "label": max_row["counterparty"] or "未命名交易",
                "period": date, "start": date, "end": date, "id": max_row["id"],
            }
        for granularity, fmt in (("day", "%Y-%m-%d"), ("month", "%Y-%m"), ("year", "%Y")):
            row = conn.execute(
                f"""SELECT STRFTIME('{fmt}', occurred_at) period,
                            SUM(CASE WHEN is_consumption=1 THEN amount
                                     WHEN is_refund=1 AND refund_of IS NOT NULL THEN -amount ELSE 0 END) amount
                     FROM transactions
                     WHERE is_consumption=1 OR (is_refund=1 AND refund_of IS NOT NULL)
                     GROUP BY period HAVING amount > 0 ORDER BY amount DESC LIMIT 1"""
            ).fetchone()
            if row:
                period = row["period"]
                if granularity == "day":
                    start = end = period
                elif granularity == "month":
                    first = datetime.strptime(period, "%Y-%m").date()
                    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
                    start, end = first.isoformat(), (next_month - timedelta(days=1)).isoformat()
                else:
                    start, end = f"{period}-01-01", f"{period}-12-31"
                largest_periods[granularity] = {
                    "amount": round(row["amount"], 2), "label": period,
                    "period": period, "start": start, "end": end,
                }
        bounds = conn.execute("SELECT MIN(occurred_at), MAX(occurred_at) FROM transactions").fetchone()
    change = None if previous_net == 0 else round((month_net - previous_net) / previous_net * 100, 1)
    return {
        "total_count": total, "net_consumption": net, "gross_consumption": gross,
        "matched_refunds": refunded, "income": round(income, 2), "cash_expense": round(cash_expense, 2),
        "neutral_flow": round(neutral, 2), "month_net": month_net, "previous_month_net": previous_net,
        "month_change_pct": change, "active_days": active_days,
        "average_daily": round(net / active_days, 2) if active_days else 0,
        "largest": {"amount": max_row["amount"], "counterparty": max_row["counterparty"]} if max_row else None,
        "largest_periods": largest_periods, "month_start": month_start, "month_end": today.isoformat(),
        "date_range": [bounds[0], bounds[1]] if bounds and bounds[0] else [],
    }


def trend(granularity: str = "month") -> list[dict]:
    formats = {"day": "%Y-%m-%d", "week": "%Y-W%W", "month": "%Y-%m", "year": "%Y"}
    fmt = formats.get(granularity, "%Y-%m")
    with connect() as conn:
        rows = conn.execute(
            f"""SELECT STRFTIME('{fmt}', occurred_at) period,
                       SUM(CASE WHEN is_consumption=1 THEN amount ELSE 0 END) gross,
                       SUM(CASE WHEN is_refund=1 AND refund_of IS NOT NULL THEN amount ELSE 0 END) refunds,
                       SUM(CASE WHEN direction='income' AND is_refund=0 THEN amount ELSE 0 END) income
                FROM transactions GROUP BY period ORDER BY period"""
        ).fetchall()
    result = []
    for row in rows:
        period = row["period"]
        if granularity == "day":
            start = end = datetime.strptime(period, "%Y-%m-%d").date()
        elif granularity == "week":
            start = datetime.strptime(period + "-1", "%Y-W%W-%w").date()
            end = start + timedelta(days=6)
        elif granularity == "year":
            start = datetime.strptime(period + "-01-01", "%Y-%m-%d").date()
            end = datetime.strptime(period + "-12-31", "%Y-%m-%d").date()
        else:
            start = datetime.strptime(period + "-01", "%Y-%m-%d").date()
            next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
            end = next_month - timedelta(days=1)
        result.append({
            "period": period, "expense": round(row["gross"] - row["refunds"], 2),
            "income": round(row["income"], 2), "start": start.isoformat(), "end": end.isoformat(),
        })
    return result


def category_stats() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT category, COUNT(*) count, SUM(amount) amount
               FROM transactions WHERE is_consumption=1 GROUP BY category ORDER BY amount DESC"""
        ).fetchall()
        refunds = conn.execute(
            """SELECT category, SUM(amount) amount FROM transactions
               WHERE is_refund=1 AND refund_of IS NOT NULL GROUP BY category"""
        ).fetchall()
    refund_map = {r["category"]: r["amount"] for r in refunds}
    return [{"category": r["category"], "count": r["count"], "amount": round(r["amount"] - refund_map.get(r["category"], 0), 2)} for r in rows]


def heatmap(year: int | None = None, start: str | None = None, end: str | None = None) -> list[dict]:
    with connect() as conn:
        params, conditions = [], []
        if year:
            conditions.append("STRFTIME('%Y', occurred_at)=?"); params.append(str(year))
        if start:
            conditions.append("occurred_at>=?"); params.append(start + " 00:00:00")
        if end:
            conditions.append("occurred_at<=?"); params.append(end + " 23:59:59")
        condition = " AND " + " AND ".join(conditions) if conditions else ""
        rows = conn.execute(
            f"""SELECT DATE(occurred_at) date, SUM(amount) amount, COUNT(*) count
                FROM transactions WHERE is_consumption=1 {condition} GROUP BY DATE(occurred_at) ORDER BY date""",
            params,
        ).fetchall()
    return [{"date": r["date"], "amount": round(r["amount"], 2), "count": r["count"]} for r in rows]


def human_stats() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT counterparty, tx_type, direction, COUNT(*) count, SUM(amount) amount
               FROM transactions
               WHERE is_consumption=0 AND (tx_type LIKE '%转账%' OR tx_type LIKE '%红包%' OR category='人情往来')
               GROUP BY counterparty, tx_type, direction ORDER BY amount DESC LIMIT 100"""
        ).fetchall()
    return [dict(row) for row in rows]


def export_csv(args: dict) -> bytes:
    where, params = _filters(args)
    with connect() as conn:
        rows = conn.execute(f"SELECT * FROM transactions WHERE {where} ORDER BY occurred_at DESC", params).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["交易时间", "交易类型", "交易对方", "商品说明", "收支", "金额(元)", "分类", "是否计入消费", "状态", "支付方式", "交易单号", "商户单号", "备注"])
    for r in rows:
        writer.writerow([r["occurred_at"], r["tx_type"], r["counterparty"], r["description"], r["direction"], r["amount"], r["category"], "是" if r["is_consumption"] else "否", r["status"], r["payment_method"], r["transaction_id"], r["merchant_order_id"], r["note"]])
    return ("\ufeff" + output.getvalue()).encode("utf-8")


def reset_all() -> int:
    with connect() as conn:
        count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        conn.execute("DELETE FROM transactions")
    return count
