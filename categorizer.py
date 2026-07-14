"""可解释的本地交易分类器。规则按最长关键词优先匹配。"""
from __future__ import annotations

DEFAULT_RULES = {
    "美团外卖": "餐饮", "饿了么": "餐饮", "麦当劳": "餐饮", "肯德基": "餐饮",
    "瑞幸": "餐饮", "星巴克": "餐饮", "咖啡": "餐饮", "奶茶": "餐饮",
    "餐饮": "餐饮", "饭店": "餐饮", "餐厅": "餐饮", "食堂": "餐饮", "小馆": "餐饮",
    "滴滴": "交通", "高德打车": "交通", "铁路": "交通", "地铁": "交通",
    "公交": "交通", "出租车": "交通", "加油": "交通", "停车": "交通",
    "京东": "购物", "淘宝": "购物", "天猫": "购物", "拼多多": "购物",
    "超市": "购物", "便利店": "购物", "商城": "购物", "优衣库": "购物",
    "电影院": "娱乐", "电影票": "娱乐", "游戏": "娱乐", "腾讯充值": "娱乐",
    "哔哩哔哩": "娱乐", "爱奇艺": "娱乐", "音乐": "娱乐",
    "医院": "医疗", "药房": "医疗", "药店": "医疗", "诊所": "医疗",
    "大学": "教育", "书店": "教育", "课程": "教育", "考试": "教育",
    "房租": "住房", "物业": "住房", "电费": "住房", "燃气": "住房",
    "水费": "住房", "宽带": "住房", "中国移动": "通讯", "中国联通": "通讯",
    "中国电信": "通讯", "话费": "通讯", "理发": "生活服务", "洗衣": "生活服务",
    "酒店": "旅行", "机票": "旅行", "携程": "旅行", "去哪儿": "旅行",
    "红包": "人情往来", "转账": "人情往来", "亲属卡": "人情往来",
    "理财通": "资金流转", "零钱通": "资金流转", "提现": "资金流转",
    "信用卡还款": "资金流转", "充值": "资金流转",
}

NON_CONSUMPTION_MARKERS = (
    "转账", "红包", "收款", "提现", "充值", "零钱通", "理财通", "信用卡还款",
)


def classify(text: str, rules: list[dict] | None = None) -> str:
    haystack = (text or "").casefold()
    candidates = rules if rules is not None else [
        {"keyword": key, "category": value} for key, value in DEFAULT_RULES.items()
    ]
    for rule in sorted(candidates, key=lambda item: len(item["keyword"]), reverse=True):
        if rule["keyword"].casefold() in haystack:
            return rule["category"]
    return "其他"


def is_consumption(tx_type: str, direction: str, category: str) -> bool:
    if direction != "expense" or category == "资金流转":
        return False
    text = (tx_type or "").casefold()
    return not any(marker.casefold() in text for marker in NON_CONSUMPTION_MARKERS)
