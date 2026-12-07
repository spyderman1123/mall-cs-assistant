"""业务工具：模型通过 function calling 调它们查真实数据。

对接的是 mall-api（Express + Sequelize）。两种模式：
1. 配了 MALL_API_BASE → 请求真实接口；
2. 没配 → 用内置示例数据，保证 clone 下来就能演示。

两个刻意的设计，面试可以直接讲：
- 只把白名单字段交给模型。mall-api 的 toJSON() 会连 cost（成本价）一起吐出来，
  直接透传等于把进货价告诉顾客。
- 订单不能复用用户的 JWT。现有 /api/orders/:id 是「按 user_id 过滤」的，
  客服机器人没有用户身份，必须走单独的内部接口（见 docs/接真实接口.md）。
"""

import json

import httpx

from app.config import settings

STATUS_TEXT = {
    "pending": "待付款",
    "paid": "已付款，正在备货",
    "shipped": "已发货",
    "received": "已签收",
    "completed": "已完成",
    "cancelled": "已取消",
}

# 只把这些字段交给模型。cost 永远不出现在这里。
PRODUCT_FIELDS = (
    "id", "name", "subtitle", "price", "originalPrice",
    "stock", "soldCount", "rating", "description",
)

ORDER_FIELDS = (
    "orderNo", "status", "totalAmount", "freight",
    "receiverName", "createdAt", "shippedAt",
)

# ---- 没配 MALL_API_BASE 时的示例数据，只为让 demo 跑起来 ----

DEMO_PRODUCTS = {
    "P1001": {"id": "P1001", "name": "云杉原木餐桌 1.4m", "price": 1899, "stock": 12,
              "subtitle": "北美云杉实木，水性漆，含上门安装"},
    "P1002": {"id": "P1002", "name": "藤编靠背椅", "price": 459, "stock": 0,
              "subtitle": "印尼藤，承重 120kg，可叠放"},
    "P1003": {"id": "P1003", "name": "亚麻布艺三人沙发", "price": 3299, "stock": 5,
              "subtitle": "高密度海绵，可拆洗布套，长 2.1m"},
}

DEMO_ORDERS = {
    "SO20261201001": {"orderNo": "SO20261201001", "status": "已发货",
                      "totalAmount": 1899, "freight": 0},
    "SO20261128007": {"orderNo": "SO20261128007", "status": "待付款",
                      "totalAmount": 918, "freight": 30},
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_product",
            "description": "按商品编号或关键词查询商品的名称、价格、库存、卖点和规格。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "商品编号（数字 ID）或商品关键词（如 餐桌、沙发）",
                    }
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_order",
            "description": "按订单号查询订单状态、金额和收件人。查不到物流轨迹，运单号未接入。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "订单号，形如 ORD1733... 或 SO2026..."}
                },
                "required": ["order_no"],
            },
        },
    },
]


def _pick(data: dict, fields: tuple) -> dict:
    return {k: data[k] for k in fields if data.get(k) is not None}


def _demo_product(keyword: str) -> dict:
    key = keyword.strip().upper()
    if key in DEMO_PRODUCTS:
        return DEMO_PRODUCTS[key]
    for info in DEMO_PRODUCTS.values():
        if key and (key in info["name"].upper() or info["name"] in key):
            return info
    return {"error": f"没有找到与「{keyword}」匹配的商品"}


async def _get_product(keyword: str) -> dict:
    keyword = (keyword or "").strip()
    if not keyword:
        return {"error": "需要商品编号或关键词"}

    if not settings.mall_api_base:
        return _demo_product(keyword)

    base = settings.mall_api_base.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            if keyword.isdigit():
                resp = await client.get(f"{base}/api/products/{keyword}")
                if resp.status_code == 404:
                    return {"error": f"商品 {keyword} 不存在"}
                resp.raise_for_status()
                data = resp.json().get("data") or {}
            else:
                resp = await client.get(
                    f"{base}/api/products", params={"search": keyword, "limit": 3}
                )
                resp.raise_for_status()
                products = (resp.json().get("data") or {}).get("products") or []
                if not products:
                    return {"error": f"没有找到与「{keyword}」匹配的商品"}
                data = products[0]
    except httpx.HTTPError as exc:
        return {"error": f"商品服务暂时不可用（{exc.__class__.__name__}），建议转人工"}

    return _pick(data, PRODUCT_FIELDS)


async def _query_order(order_no: str) -> dict:
    order_no = (order_no or "").strip().upper()
    if not order_no:
        return {"error": "需要订单号"}

    if not (settings.mall_api_base and settings.mall_api_token):
        demo = DEMO_ORDERS.get(order_no)
        return demo or {"error": f"没有查到订单 {order_no}，请确认订单号是否正确"}

    base = settings.mall_api_base.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                f"{base}/api/internal/orders/lookup",
                params={"order_no": order_no},
                headers={"Authorization": f"Bearer {settings.mall_api_token}"},
            )
            if resp.status_code == 404:
                return {"error": f"没有查到订单 {order_no}，请确认订单号是否正确"}
            resp.raise_for_status()
            data = resp.json().get("data") or {}
    except httpx.HTTPError as exc:
        return {"error": f"订单服务暂时不可用（{exc.__class__.__name__}），建议转人工"}

    result = _pick(data, ORDER_FIELDS)
    raw_status = str(result.get("status", "")).lower()
    result["statusText"] = STATUS_TEXT.get(raw_status, result.get("status"))
    if data.get("trackingNo"):
        result["trackingNo"] = data["trackingNo"]
    return result


async def call_tool(name: str, arguments: dict) -> str:
    """统一入口：返回给模型的永远是一段字符串，出错也要是字符串。"""
    try:
        if name == "get_product":
            result = await _get_product(arguments.get("keyword", ""))
        elif name == "query_order":
            result = await _query_order(arguments.get("order_no", ""))
        else:
            result = {"error": f"未知工具：{name}"}
    except Exception as exc:
        result = {"error": f"工具执行异常：{exc}"}
    return json.dumps(result, ensure_ascii=False)
