"""微信支付账单文件解析：CSV、XLSX 及带密码 ZIP。"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

import categorizer


class ImportFailure(ValueError):
    pass


HEADER_ALIASES = {
    "occurred_at": ("交易时间", "时间", "交易日期"),
    "tx_type": ("交易类型", "类型"),
    "counterparty": ("交易对方", "商户名称", "对方"),
    "description": ("商品", "商品说明", "交易说明", "摘要"),
    "raw_direction": ("收/支", "收支", "资金方向"),
    "amount": ("金额(元)", "金额（元）", "金额", "交易金额"),
    "payment_method": ("支付方式", "付款方式"),
    "status": ("当前状态", "交易状态", "状态"),
    "transaction_id": ("交易单号", "微信支付订单号", "订单号"),
    "merchant_order_id": ("商户单号", "商家订单号"),
    "note": ("备注", "附言"),
}


@dataclass
class ParsedBill:
    rows: list[dict]
    source_name: str
    metadata: dict


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ImportFailure("无法识别文件编码，请从微信支付重新导出账单")


def _clean(value) -> str:
    return str(value or "").replace("\ufeff", "").strip().strip("\t")


def _header_key(value) -> str:
    """Normalize formatting differences found in real WeChat spreadsheets."""
    return re.sub(r"[\s\u3000*]+", "", _clean(value)).replace("（", "(").replace("）", ")")


def _find_header(rows: list[list[str]]) -> int:
    for idx, row in enumerate(rows[:80]):
        cleaned = {_header_key(cell) for cell in row}
        has_time = any(cell.startswith("交易时间") for cell in cleaned)
        has_party = any(cell.startswith("交易对方") or cell.startswith("商品") for cell in cleaned)
        if has_time and has_party:
            return idx
    raise ImportFailure("没有找到微信账单表头；请确认导入的是微信支付官方账单")


def _canonical_headers(headers: list[str]) -> dict[str, int]:
    result: dict[str, int] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for i, header in enumerate(headers):
            key = _header_key(header)
            alias_keys = {_header_key(alias) for alias in aliases}
            if key in alias_keys or (canonical == "occurred_at" and key.startswith("交易时间")):
                result[canonical] = i
                break
    required = {"occurred_at", "counterparty", "amount"}
    if missing := required - result.keys():
        labels = {"occurred_at": "交易时间", "counterparty": "交易对方", "amount": "金额"}
        raise ImportFailure("账单缺少必要列：" + "、".join(labels[key] for key in sorted(missing)))
    return result


def _amount(value: str) -> float:
    cleaned = re.sub(r"[^0-9.\-]", "", _clean(value).replace(",", ""))
    try:
        return round(abs(float(cleaned)), 2)
    except ValueError as exc:
        raise ImportFailure(f"无法识别金额：{value}") from exc


def _time(value: str) -> str:
    text = _clean(value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    raise ImportFailure(f"无法识别交易时间：{text}")


def _direction(value: str, tx_type: str, status: str) -> str:
    text = f"{value} {tx_type} {status}".casefold()
    if "退款" in text or any(word in text for word in ("收入", "已收钱", "收款")):
        return "income"
    if any(word in text for word in ("支出", "已支付", "付款")):
        return "expense"
    return "neutral"


def _row_value(row: list, mapping: dict[str, int], key: str) -> str:
    idx = mapping.get(key)
    return _clean(row[idx]) if idx is not None and idx < len(row) else ""


def normalize_rows(rows: list[list], source_name: str, rules: list[dict] | None = None) -> ParsedBill:
    header_idx = _find_header(rows)
    headers = [_clean(cell) for cell in rows[header_idx]]
    mapping = _canonical_headers(headers)
    normalized: list[dict] = []
    skipped = 0
    for raw in rows[header_idx + 1:]:
        if not raw or not any(_clean(cell) for cell in raw):
            continue
        occurred = _row_value(raw, mapping, "occurred_at")
        if not re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", occurred):
            skipped += 1
            continue
        tx_type = _row_value(raw, mapping, "tx_type")
        counterparty = _row_value(raw, mapping, "counterparty")
        description = _row_value(raw, mapping, "description")
        status = _row_value(raw, mapping, "status")
        direction = _direction(_row_value(raw, mapping, "raw_direction"), tx_type, status)
        amount = _amount(_row_value(raw, mapping, "amount"))
        transaction_id = _row_value(raw, mapping, "transaction_id")
        merchant_order_id = _row_value(raw, mapping, "merchant_order_id")
        fingerprint = "|".join((occurred, counterparty, description, str(amount), direction, merchant_order_id))
        if not transaction_id:
            transaction_id = "LOCAL-" + hashlib.sha256(fingerprint.encode()).hexdigest()[:24]
        searchable = " ".join((tx_type, counterparty, description, _row_value(raw, mapping, "note")))
        is_refund = "退款" in f"{tx_type} {status} {description}"
        category = "退款" if is_refund else categorizer.classify(searchable, rules)
        normalized.append({
            "transaction_id": transaction_id,
            "merchant_order_id": merchant_order_id,
            "occurred_at": _time(occurred),
            "tx_type": tx_type,
            "counterparty": counterparty,
            "description": description,
            "direction": direction,
            "amount": amount,
            "payment_method": _row_value(raw, mapping, "payment_method"),
            "status": status,
            "note": _row_value(raw, mapping, "note"),
            "category": category,
            "is_consumption": int(categorizer.is_consumption(tx_type, direction, category)),
            "is_refund": int(is_refund),
            "source_file": Path(source_name).name,
            "raw_json": json.dumps(dict(zip(headers, [_clean(v) for v in raw])), ensure_ascii=False),
        })
    if not normalized:
        raise ImportFailure("账单中没有可导入的交易记录")
    return ParsedBill(normalized, Path(source_name).name, {"skipped_rows": skipped, "header_row": header_idx + 1})


def _parse_csv(data: bytes, name: str, rules: list[dict] | None) -> ParsedBill:
    text = _decode(data)
    rows = list(csv.reader(io.StringIO(text)))
    return normalize_rows(rows, name, rules)


def _decrypt_office(data: bytes, password: str) -> bytes:
    """Decrypt password-protected Office files (which use an OLE container)."""
    if not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return data
    try:
        import msoffcrypto
        office = msoffcrypto.OfficeFile(io.BytesIO(data))
        if not office.is_encrypted():
            return data
        if not password:
            raise ImportFailure("该 Excel 文件已加密，请在密码框填写微信提供的文件密码")
        output = io.BytesIO()
        office.load_key(password=password)
        office.decrypt(output)
        return output.getvalue()
    except ImportFailure:
        raise
    except Exception as exc:
        raise ImportFailure("Excel 文件密码不正确，或文件已损坏") from exc


def _parse_legacy_xls(data: bytes, name: str, rules: list[dict] | None) -> ParsedBill:
    try:
        import xlrd
        workbook = xlrd.open_workbook(file_contents=data)
        for sheet in workbook.sheets():
            rows = [sheet.row_values(index) for index in range(sheet.nrows)]
            try:
                return normalize_rows(rows, name, rules)
            except ImportFailure as exc:
                if "表头" not in str(exc):
                    raise
    except ImportFailure:
        raise
    except Exception as exc:
        raise ImportFailure(f"Excel 文件读取失败：{exc}") from exc
    raise ImportFailure("Excel 的所有工作表中都没有找到微信账单表头")


def _parse_xlsx(data: bytes, name: str, rules: list[dict] | None, password: str = "") -> ParsedBill:
    data = _decrypt_office(data, password)
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return _parse_legacy_xls(data, name, rules)
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ImportFailure("缺少 Excel 解析组件，请运行 pip install -r requirements.txt") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for sheet in workbook.worksheets:
            rows = [[cell for cell in row] for row in sheet.iter_rows(values_only=True)]
            try:
                return normalize_rows(rows, name, rules)
            except ImportFailure as exc:
                if "表头" not in str(exc):
                    raise
    except Exception as exc:
        if isinstance(exc, ImportFailure):
            raise
        raise ImportFailure(f"Excel 文件读取失败：{exc}") from exc
    raise ImportFailure("Excel 的所有工作表中都没有找到微信账单表头")


def _read_zip(data: bytes, password: str) -> tuple[bytes, str]:
    pwd = password.encode("utf-8") if password else None
    candidates: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            candidates = [n for n in archive.namelist() if not n.endswith("/") and n.lower().endswith((".csv", ".xlsx", ".xlsm", ".xls"))]
            if not candidates:
                raise ImportFailure("压缩包内没有 CSV 或 Excel 账单")
            try:
                return archive.read(candidates[0], pwd=pwd), candidates[0]
            except (RuntimeError, NotImplementedError):
                pass
    except zipfile.BadZipFile as exc:
        raise ImportFailure("压缩包已损坏或不是 ZIP 文件") from exc
    try:
        import pyzipper
        with pyzipper.AESZipFile(io.BytesIO(data)) as archive:
            if pwd:
                archive.setpassword(pwd)
            return archive.read(candidates[0]), candidates[0]
    except ImportError as exc:
        raise ImportFailure("该压缩包需要 AES 解密组件，请安装 requirements.txt 中的依赖") from exc
    except Exception as exc:
        raise ImportFailure("压缩包密码不正确，或账单文件无法解压") from exc


def parse_bill(stream: BinaryIO, filename: str, password: str = "", rules: list[dict] | None = None) -> ParsedBill:
    data = stream.read()
    if not data:
        raise ImportFailure("上传的文件是空的")
    suffix = Path(filename).suffix.lower()
    inner_name = filename
    if suffix == ".zip":
        data, inner_name = _read_zip(data, password)
        suffix = Path(inner_name).suffix.lower()
    if suffix == ".csv":
        return _parse_csv(data, inner_name, rules)
    if suffix in (".xlsx", ".xlsm"):
        return _parse_xlsx(data, inner_name, rules, password)
    if suffix == ".xls":
        return _parse_legacy_xls(data, inner_name, rules)
    raise ImportFailure("仅支持 CSV、XLSX 和 ZIP 格式的微信账单")
