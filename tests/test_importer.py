import io

import importer
import pyzipper
from openpyxl import Workbook


SAMPLE = """微信支付账单明细,,,,,,,,,,
微信昵称：[脱敏用户],,,,,,,,,,
共3笔记录,,,,,,,,,,
交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,商户单号,备注
2026-07-01 12:00:00,商户消费,青禾小馆,午餐,支出,¥25.50,零钱,支付成功,WX001,M001,
2026-07-02 10:00:00,退款,青禾小馆,午餐,收入,¥25.50,零钱,退款成功,WX002,M001,
2026-07-03 18:00:00,转账,林同学,,支出,50.00,零钱,已支付,WX003,,AA
"""


def test_parse_wechat_csv_and_classify():
    result = importer.parse_bill(io.BytesIO(SAMPLE.encode("utf-8-sig")), "账单.csv")
    assert len(result.rows) == 3
    assert result.rows[0]["amount"] == 25.5
    assert result.rows[0]["category"] == "餐饮"
    assert result.rows[0]["is_consumption"] == 1
    assert result.rows[1]["is_refund"] == 1
    assert result.rows[2]["category"] == "人情往来"
    assert result.rows[2]["is_consumption"] == 0


def test_reject_non_bill():
    try:
        importer.parse_bill(io.BytesIO(b"hello,world"), "wrong.csv")
    except importer.ImportFailure as error:
        assert "表头" in str(error)
    else:
        raise AssertionError("应拒绝非账单文件")


def test_parse_xlsx():
    workbook = Workbook()
    sheet = workbook.active
    for row in list(__import__("csv").reader(io.StringIO(SAMPLE))):
        sheet.append(row)
    payload = io.BytesIO()
    workbook.save(payload)

    result = importer.parse_bill(io.BytesIO(payload.getvalue()), "账单.xlsx")
    assert len(result.rows) == 3
    assert result.rows[0]["transaction_id"] == "WX001"


def test_parse_xlsx_with_intro_sheet_and_formatted_header():
    workbook = Workbook()
    workbook.active.title = "说明"
    workbook.active.append(["微信支付账单说明"])
    sheet = workbook.create_sheet("账单明细")
    rows = list(__import__("csv").reader(io.StringIO(SAMPLE)))
    rows[3][0] = "交易时间\n（北京时间）"
    for row in rows:
        sheet.append(row)
    payload = io.BytesIO()
    workbook.save(payload)

    result = importer.parse_bill(io.BytesIO(payload.getvalue()), "微信账单.xlsx")
    assert len(result.rows) == 3
    assert result.rows[0]["occurred_at"] == "2026-07-01 12:00:00"


def test_parse_password_aes_zip():
    payload = io.BytesIO()
    with pyzipper.AESZipFile(payload, "w", compression=pyzipper.ZIP_DEFLATED,
                             encryption=pyzipper.WZ_AES) as archive:
        archive.setpassword("测试密码".encode("utf-8"))
        archive.writestr("微信支付账单.csv", SAMPLE.encode("utf-8-sig"))

    result = importer.parse_bill(io.BytesIO(payload.getvalue()), "账单.zip", "测试密码")
    assert len(result.rows) == 3
