"""生成不包含真实个人信息的演示账单数据。"""
from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timedelta

import categorizer


MERCHANTS = [
    ("青禾小馆", "双拼饭", "餐饮", 18, 38),
    ("山岚咖啡", "拿铁咖啡", "餐饮", 16, 32),
    ("七码便利店", "日用品", "购物", 8, 65),
    ("城市轨道交通", "乘车码", "交通", 2, 9),
    ("纸间书店", "图书", "教育", 28, 96),
    ("云杉电影院", "电影票", "娱乐", 32, 68),
    ("清风洗衣", "洗衣服务", "生活服务", 6, 22),
    ("安心药房", "医药用品", "医疗", 12, 80),
]


def generate(seed: int = 20260714, days: int = 210) -> list[dict]:
    rng = random.Random(seed)
    now = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    rows: list[dict] = []
    for i in range(190):
        merchant, desc, category, low, high = rng.choice(MERCHANTS)
        occurred = now - timedelta(days=rng.randrange(days), hours=rng.randrange(12), minutes=rng.randrange(60))
        amount = round(rng.uniform(low, high), 2)
        tx_id = "DEMO-" + hashlib.sha1(f"{seed}-{i}".encode()).hexdigest()[:20]
        rows.append({
            "transaction_id": tx_id, "merchant_order_id": f"M{i:08d}",
            "occurred_at": occurred.strftime("%Y-%m-%d %H:%M:%S"), "tx_type": "商户消费",
            "counterparty": merchant, "description": desc, "direction": "expense", "amount": amount,
            "payment_method": "零钱", "status": "支付成功", "note": "", "category": category,
            "is_consumption": 1, "is_refund": 0, "source_file": "脱敏演示数据",
            "raw_json": json.dumps({"演示数据": True}, ensure_ascii=False),
        })
    for i in range(12):
        occurred = now - timedelta(days=rng.randrange(days), hours=rng.randrange(8))
        incoming = i % 3 == 0
        tx_type = "微信红包" if i % 2 else "转账"
        direction = "income" if incoming else "expense"
        rows.append({
            "transaction_id": f"DEMO-HUMAN-{i}", "merchant_order_id": "",
            "occurred_at": occurred.strftime("%Y-%m-%d %H:%M:%S"), "tx_type": tx_type,
            "counterparty": ["林同学", "周末球局", "家庭群"][i % 3], "description": "",
            "direction": direction, "amount": round(rng.uniform(10, 180), 2), "payment_method": "零钱",
            "status": "已收钱" if incoming else "已支付", "note": "演示人情往来", "category": "人情往来",
            "is_consumption": 0, "is_refund": 0, "source_file": "脱敏演示数据", "raw_json": "{}",
        })
    original = rows[5]
    rows.append({
        "transaction_id": "DEMO-REFUND-1", "merchant_order_id": original["merchant_order_id"],
        "occurred_at": (datetime.strptime(original["occurred_at"], "%Y-%m-%d %H:%M:%S") + timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S"),
        "tx_type": "退款", "counterparty": original["counterparty"], "description": original["description"],
        "direction": "income", "amount": original["amount"], "payment_method": "零钱",
        "status": "退款成功", "note": "", "category": "退款", "is_consumption": 0, "is_refund": 1,
        "source_file": "脱敏演示数据", "raw_json": "{}",
    })
    return rows
