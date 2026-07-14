# Change Book

[简体中文](README.md) | [English](README_EN.md)

Change Book, called 零钱簿 in the app, is a local WeChat Pay bill viewer for Windows. Import an official bill export to inspect net spending, income, categories, calendar activity, and individual transactions.

Your bill stays on your computer. Change Book does not sign in to WeChat, monitor the WeChat client, or send transaction data to an online service. This project is not affiliated with WeChat or Tencent.

![Change Book dashboard](docs/images/dashboard.png)

## Features

- Imports CSV, XLS, XLSX, and password protected ZIP or Excel exports
- Deduplicates transactions by their transaction ID
- Separates purchases, income, transfers, red packets, and neutral account movements
- Matches refunds and reports net spending
- Applies local keyword rules, with manual category edits when needed
- Shows configurable spending and income trends by day, week, month, or year
- Opens transaction details from summary cards, charts, and calendar heatmap cells
- Sorts transactions by time or amount
- Exports CSV files and backs up the complete SQLite database
- Supports light and dark themes, desktop layouts, and narrow screens

## Trends and spending calendar

![Income and spending trends with a twelve-month calendar heatmap](docs/images/trends-heatmap.png)

## Categories

![Category breakdown and ranked category totals](docs/images/categories.png)

## Transaction details

![Transaction list with editable categories and sorting controls](docs/images/transactions.png)

## Windows quick start

1. Install [Python 3.10 or newer](https://www.python.org/downloads/). Select `Add Python to PATH` during setup.
2. Download or clone this repository.
3. Double click `start.bat`.
4. The first run creates a virtual environment, installs the dependencies, and opens `http://127.0.0.1:5058`.

You can also start the app from PowerShell:

```powershell
python -m pip install -r requirements.txt
python app.py
```

## Getting a WeChat Pay bill

Open the bill download flow in WeChat Pay and request a bill for personal reconciliation. When WeChat sends the file, import the ZIP or spreadsheet in Change Book. Enter the password from WeChat if the file is protected. The app uses the password for that import only and does not save it.

## Accounting rules

- Net spending is the total of transactions marked as purchases minus matched refunds.
- Income excludes refunds.
- Transfers and red packets are treated as personal money flows and do not count as spending by default.
- Top ups, withdrawals, credit card repayments, and similar account movements are neutral flows.
- A manual category edit takes priority over later bulk classification runs.

## Data and privacy

- The SQLite database is stored at `data/ledger.db` by default.
- The database is not encrypted by the app. Use a Windows account password and BitLocker if the computer needs additional protection.
- Imported source files and passwords are not retained.
- Browser requests stay between the page and the local server at `127.0.0.1`.
- Do not attach real bills, transaction IDs, or database files to a public issue.

## Development and tests

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
```

The backend uses Flask and SQLite. The frontend uses plain HTML, CSS, JavaScript, and a local copy of ECharts. The app has no cloud backend.

## License

MIT
