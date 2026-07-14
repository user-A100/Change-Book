# 零钱簿

[简体中文](README.md) | [English](README_EN.md)

零钱簿是一款本地运行的微信支付账单分析工具。把微信支付官方导出的账单拖进来，即可查看净消费、收支趋势、分类账、消费热力图和全部流水。

> 数据只保存在你的电脑上。程序不会登录、监控或修改微信，也不会上传账单内容。本项目与微信官方无关联。

![零钱簿首页看板](docs/images/dashboard.png)

## 功能

- 导入 CSV、XLS/XLSX，以及微信发送的带密码 ZIP 或 Excel 账单
- 按交易单号去重，重复导入不会产生重复流水
- 分离消费、收入、中性资金流与人情往来
- 自动匹配退款并计算净消费
- 本地关键词分类、手动改分类、批量重新分类
- 月度趋势、分类占比、日历热力图、明细筛选
- 导出 CSV，备份与恢复完整 SQLite 数据库
- 深浅色界面与移动端响应式布局

## 收支趋势与消费热力账

![收支趋势与近十二个月消费热力图](docs/images/trends-heatmap.png)

## 分类占比

![消费分类占比与分类明细](docs/images/categories.png)

## 流水明细

![可筛选、排序和编辑的流水明细](docs/images/transactions.png)

## Windows 快速开始

1. 安装 [Python 3.10+](https://www.python.org/downloads/)，安装时勾选 `Add Python to PATH`。
2. 下载或克隆本仓库。
3. 双击 `start.bat`。首次启动会创建独立环境并安装依赖。
4. 浏览器会自动打开 `http://127.0.0.1:5058`。

也可以使用命令行：

```powershell
python -m pip install -r requirements.txt
python app.py
```

## 如何取得账单

在微信支付账单页面进入常见问题，选择“下载账单”与“用于个人对账”，申请所需时间范围。收到文件后，可以直接把 ZIP 与微信提供的解压密码交给零钱簿；密码只在本次解压时使用，不会保存。

## 统计口径

- **净消费**：计入消费的支出减去已匹配退款。
- **收入**：普通收款，不含退款。
- **人情往来**：转账、红包等，默认不计入消费，可在流水页手动调整。
- **中性资金流**：充值、提现、零钱通、信用卡还款等账户间移动。
- 手动修改分类后，该笔交易不会被规则批量重分类覆盖。

## 数据与隐私

- 数据库默认位于 `data/ledger.db`，未做应用层加密。
- 原始账单文件和 ZIP 密码不会保存。
- 建议使用 Windows 账户密码及 BitLocker 保护电脑。
- 上传动作只发生在浏览器与 `127.0.0.1` 上的本机程序之间。
- 提交 Issue 前请勿附带真实账单、交易单号或数据库文件。

## 开发与测试

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
```

后端使用 Flask 与 SQLite，前端使用原生 HTML/CSS/JavaScript 和本地 ECharts，无云端服务。

## 许可证

MIT
