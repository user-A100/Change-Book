import io

import config
import db
from app import app
from test_importer import SAMPLE


def setup_function():
    db.init_db()
    db.reset_all()


def test_import_deduplicate_refund_and_stats():
    client = app.test_client()
    payload = {"file": (io.BytesIO(SAMPLE.encode("utf-8-sig")), "账单.csv")}
    first = client.post("/api/import", data=payload, content_type="multipart/form-data")
    assert first.status_code == 200
    assert first.json["inserted"] == 3
    assert first.json["refunds_linked"] == 1

    payload = {"file": (io.BytesIO(SAMPLE.encode("utf-8-sig")), "账单.csv")}
    second = client.post("/api/import", data=payload, content_type="multipart/form-data")
    assert second.json["duplicates"] == 3

    summary = client.get("/api/stats/summary").json
    assert summary["total_count"] == 3
    assert summary["net_consumption"] == 0
    assert summary["matched_refunds"] == 25.5
    assert summary["largest_periods"]["transaction"]["amount"] == 25.5
    largest_id = summary["largest_periods"]["transaction"]["id"]
    exact = client.get(f"/api/transactions?id={largest_id}").json
    assert exact["total"] == 1
    assert exact["items"][0]["id"] == largest_id
    monthly = client.get("/api/stats/trend?granularity=month").json
    assert monthly[0]["start"] == "2026-07-01"
    assert monthly[0]["end"] == "2026-07-31"
    assert summary["largest_periods"]["day"]["period"] == "2026-07-01"


def test_update_category_rule_and_export():
    client = app.test_client()
    client.post("/api/demo")
    transaction = client.get("/api/transactions?page_size=10").json["items"][0]
    changed = client.patch(
        f"/api/transactions/{transaction['id']}",
        json={"category": "自定义", "is_consumption": True},
    )
    assert changed.status_code == 200
    assert changed.json["transaction"]["category_source"] == "manual"

    rule = client.post("/api/rules", json={"keyword": "测试店", "category": "测试分类"})
    assert rule.status_code == 200
    assert any(item["category"] == "测试分类" for item in client.get("/api/rules").json)

    exported = client.get("/api/export")
    assert exported.status_code == 200
    assert exported.data.startswith(b"\xef\xbb\xbf")


def test_transaction_amount_sort_and_consumption_scope():
    client = app.test_client()
    client.post("/api/demo")

    descending = client.get("/api/transactions?sort=amount_desc&page_size=100").json["items"]
    ascending = client.get("/api/transactions?sort=amount_asc&page_size=100").json["items"]
    assert [row["amount"] for row in descending] == sorted((row["amount"] for row in descending), reverse=True)
    assert [row["amount"] for row in ascending] == sorted(row["amount"] for row in ascending)

    scoped = client.get("/api/transactions?net_consumption=1&page_size=100").json["items"]
    assert scoped
    assert all(row["is_consumption"] or (row["is_refund"] and row["refund_of"]) for row in scoped)

    income = client.get("/api/transactions?non_refund_income=1&page_size=100").json["items"]
    assert income
    assert all(row["direction"] == "income" and not row["is_refund"] for row in income)


def test_heatmap_custom_date_range():
    client = app.test_client()
    client.post("/api/demo")
    all_days = client.get("/api/stats/heatmap").json
    assert all_days
    chosen = all_days[len(all_days) // 2]["date"]
    scoped = client.get(f"/api/stats/heatmap?start={chosen}&end={chosen}").json
    assert scoped
    assert {row["date"] for row in scoped} == {chosen}


def test_reset_requires_phrase():
    client = app.test_client()
    assert client.delete("/api/data", json={"confirm": "yes"}).status_code == 400
