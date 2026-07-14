"""零钱簿：只监听本机的微信支付账单分析工具。"""
from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import threading
import webbrowser
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

import config
import db
import demo_data
import importer

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.json.ensure_ascii = False
app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_BYTES


@app.after_request
def local_privacy_headers(response):
    # Windows 的 MIME 注册表可能把 .js 识别成 text/plain；配合 nosniff 会导致浏览器拒绝执行。
    if request.path.endswith(".js"):
        response.headers["Content-Type"] = "application/javascript; charset=utf-8"
    elif request.path.endswith(".css"):
        response.headers["Content-Type"] = "text/css; charset=utf-8"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "文件超过 50 MB，请拆分账单后重新导入"}), 413


@app.errorhandler(Exception)
def unexpected(error):
    if isinstance(error, HTTPException):
        return jsonify({"error": error.description}), error.code
    if isinstance(error, importer.ImportFailure):
        return jsonify({"error": str(error)}), 400
    app.logger.exception("Unhandled error")
    return jsonify({"error": "处理失败，请检查文件后重试", "detail": str(error) if app.debug else ""}), 500


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/favicon.ico")
def favicon():
    return "", 204


@app.get("/api/info")
def info():
    config.ensure_dirs()
    return jsonify({
        "name": "零钱簿", "version": "0.4.0", "database": str(config.DB_PATH),
        "max_upload_mb": config.MAX_UPLOAD_BYTES // 1024 // 1024,
    })


@app.post("/api/import")
def import_bill():
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "请选择微信支付账单文件"}), 400
    parsed = importer.parse_bill(
        uploaded.stream, uploaded.filename, request.form.get("password", ""), db.get_rules()
    )
    result = db.insert_transactions(parsed.rows)
    return jsonify({
        "ok": True, "source": parsed.source_name, "parsed": len(parsed.rows),
        **parsed.metadata, **result,
    })


@app.get("/api/transactions")
def transactions():
    return jsonify(db.list_transactions(request.args.to_dict()))


@app.patch("/api/transactions/<int:tx_id>")
def change_transaction(tx_id: int):
    body = request.get_json(silent=True) or {}
    row = db.update_transaction(tx_id, body.get("category"), body.get("is_consumption") if "is_consumption" in body else None)
    if not row:
        return jsonify({"error": "没有找到这笔交易"}), 404
    if body.get("make_rule") and body.get("rule_keyword") and body.get("category"):
        db.add_rule(body["rule_keyword"], body["category"])
    return jsonify({"ok": True, "transaction": row})


@app.get("/api/stats/summary")
def stats_summary():
    return jsonify(db.summary())


@app.get("/api/stats/trend")
def stats_trend():
    return jsonify(db.trend(request.args.get("granularity", "month")))


@app.get("/api/stats/categories")
def stats_categories():
    return jsonify(db.category_stats())


@app.get("/api/stats/heatmap")
def stats_heatmap():
    year = request.args.get("year", type=int)
    return jsonify(db.heatmap(year, request.args.get("start"), request.args.get("end")))


@app.get("/api/stats/human")
def stats_human():
    return jsonify(db.human_stats())


@app.get("/api/categories")
def category_list():
    return jsonify(db.categories())


@app.get("/api/rules")
def rules():
    return jsonify(db.get_rules())


@app.post("/api/rules")
def create_rule():
    body = request.get_json(silent=True) or {}
    try:
        rule = db.add_rule(body.get("keyword", ""), body.get("category", ""))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"ok": True, "rule": rule})


@app.delete("/api/rules/<int:rule_id>")
def remove_rule(rule_id: int):
    if not db.delete_rule(rule_id):
        return jsonify({"error": "规则不存在"}), 404
    return jsonify({"ok": True})


@app.post("/api/rules/rebuild")
def rebuild_rules():
    return jsonify({"ok": True, "rebuilt": db.rebuild_categories()})


@app.get("/api/export")
def export():
    data = db.export_csv(request.args.to_dict())
    return send_file(
        __import__("io").BytesIO(data), mimetype="text/csv; charset=utf-8",
        as_attachment=True, download_name=f"零钱簿导出-{datetime.now():%Y%m%d}.csv",
    )


@app.get("/api/backup")
def backup():
    db.init_db()
    return send_file(config.DB_PATH, as_attachment=True, download_name=f"零钱簿备份-{datetime.now():%Y%m%d-%H%M}.db")


@app.post("/api/restore")
def restore():
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename.lower().endswith(".db"):
        return jsonify({"error": "请选择零钱簿导出的 .db 备份文件"}), 400
    config.ensure_dirs()
    fd, temp_name = tempfile.mkstemp(suffix=".db", dir=config.DATA_DIR)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        uploaded.save(temp_path)
        with sqlite3.connect(temp_path) as conn:
            check = conn.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if check != "ok" or not {"transactions", "category_rules"}.issubset(tables):
            return jsonify({"error": "备份文件校验失败，未恢复任何数据"}), 400
        safety = config.DATA_DIR / f"before-restore-{datetime.now():%Y%m%d-%H%M%S}.db"
        if config.DB_PATH.exists():
            shutil.copy2(config.DB_PATH, safety)
        os.replace(temp_path, config.DB_PATH)
        db.init_db()
        return jsonify({"ok": True, "safety_backup": str(safety)})
    finally:
        temp_path.unlink(missing_ok=True)


@app.post("/api/demo")
def demo():
    result = db.insert_transactions(demo_data.generate())
    return jsonify({"ok": True, **result})


@app.delete("/api/data")
def reset_data():
    body = request.get_json(silent=True) or {}
    if body.get("confirm") != "清空全部数据":
        return jsonify({"error": "请输入“清空全部数据”以确认"}), 400
    return jsonify({"ok": True, "deleted": db.reset_all()})


def open_browser(port: int) -> None:
    webbrowser.open(f"http://127.0.0.1:{port}")


def main() -> None:
    db.init_db()
    port = int(os.environ.get("LINGQIANBU_PORT", "5058"))
    if os.environ.get("LINGQIANBU_NO_BROWSER") != "1":
        threading.Timer(1.0, open_browser, args=(port,)).start()
    print(f"零钱簿已启动：http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False)


db.init_db()

if __name__ == "__main__":
    main()
