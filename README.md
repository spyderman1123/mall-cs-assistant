# 商城智能客服（FastAPI + SSE + Function Calling）

一个可以真正上线演示的电商客服后端：知识库检索增强、真实数据工具调用、流式输出、会话上下文、按 IP 限流、Redis 可选降级。

配合 [mall-frontend](https://github.com/spyderman1123/mall-frontend) 使用，前端浮窗组件在 `frontend/ChatWidget.vue`。

## 架构

```
浏览器 / Vue 浮窗
      │  POST /api/chat/stream  (SSE, 单向流)
      ▼
  FastAPI (app/api/chat.py)
      │  ① 限流：Redis INCR 固定窗口，无 Redis 走内存
      ▼
  编排层 (app/services/chat_service.py)
      │  ② 检索：知识库 TF-IDF 召回 top-k
      │  ③ 决策：非流式请求，判断要不要调工具
      │  ④ 执行：get_product / query_order 查真实数据
      │  ⑤ 生成：流式请求，逐 token 推给前端
      ▼
  会话落库 (app/core/session.py)  Redis List + TTL 30min
```

## 快速开始

```
cd mall-cs-assistant
python -m venv .venv
.venv\Scripts\activate          # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt

copy .env.example .env          # 不填 Key 也能跑，走 mock 模式
uvicorn app.main:app --reload
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000) 就是对话页面，[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) 是接口文档。

接真实模型只需要在 `.env` 里填三个值（任何 OpenAI 兼容网关都行）：

```
LLM_API_KEY=sk-xxx
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
```

## 目录

```
app/
  main.py              应用装配、lifespan、CORS
  config.py            环境变量（含极简 .env 解析）
  schemas.py           Pydantic 请求/响应模型
  api/chat.py          SSE 接口 + 非流式接口
  core/llm.py          LLM 客户端（流式 + 工具决策 + mock 降级）
  core/session.py      会话存储（Redis / 内存）
  core/rate_limit.py   限流
  services/chat_service.py  编排：检索 → 工具 → 生成
  services/retrieval.py     知识库检索
  services/tools.py         业务工具（商品 / 订单）
data/knowledge/        客服知识库（Markdown）
static/demo.html       零依赖调试页
frontend/ChatWidget.vue  Vue 3 浮窗组件
scripts/ingest.py      切块预览 + 检索验证
```

## 接口

| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| POST | `/api/chat/stream` | SSE 流式对话 |
| POST | `/api/chat` | 非流式，方便 curl 和测试 |
| GET | `/api/health` | 健康检查，返回 LLM / Redis / 知识块数量 |

SSE 事件类型：

* `open` — 返回 `session_id`，后续轮次带回来才能延续上下文

* `meta` — 命中哪些知识块（前端渲染成引用标签）

* `tool` — 调了哪个工具、参数是什么（前端可以做成 "正在查询…"）

* `delta` — 正文增量

* `done` / `error` — 结束或异常

```
curl -N -X POST http://127.0.0.1:8000/api/chat/stream \
  -H "Content-Type: application/json" \
  -d "{\"message\":\"P1001 还有货吗\"}"
```

## 几个刻意的取舍

**SSE 而不是 WebSocket**：客服是一问一答，单向流足够；SSE 走普通 HTTP，鉴权、网关、CDN 都不用特殊配置，浏览器断线自动重连。代价是不能中途打断生成。

**工具决策用非流式、正文用流式**：两段式代码清晰、易调试，代价是多一次往返（约 300-800ms）。想省这一跳就改成单次流式 + 累积 `tool_calls` 增量，复杂度会明显上升。

**检索先用纯 Python TF-IDF**：零依赖、可解释，能直接说清 "为什么召回这一条"。中文用字符二元组代替分词，避免引入 jieba。等知识库上千条再换 pgvector，`KnowledgeIndex.search()` 的签名不用改。

**全程可降级**：没有 Redis 用内存，没有 API Key 走 mock。保证任何一台机器 clone 下来都能跑通，这是演示项目的基本素养。

## 上线

```
docker compose up -d --build
```

两个必须注意的点：

1. Nginx 反代要加 `proxy_buffering off;`，否则 SSE 会被缓冲，前端一个字都看不到。

2. `CORS_ORIGINS` 线上不要写 `*`，换成你的前端域名。

## 下一步

* [x] 知识库检索 + 引用溯源

* [ ] 知识库换成 pgvector 或 Chroma，加 embedding

* [ ] 工具接真实商城接口（替换 `services/tools.py` 里的假数据）

* [ ] 会话摘要压缩：超过 12 条时让模型压缩历史，控制 token

* [ ] 加反馈按钮（👍/👎）落库，作为效果评估的起点

* [ ] 用 20 条真实用户问题做回归测试集，改 prompt 前后跑一遍
