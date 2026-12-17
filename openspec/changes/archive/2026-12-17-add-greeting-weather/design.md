# Design

## Context

见 proposal.md - Why。当前项目为 FastAPI 后端 + React 19 / Vite 前端的全栈单体，前后端通过 `/api` 交互；后端已有 `httpx`、`pydantic-settings`、`lru_cache` 配置体系与基于 React Query 的前端数据层。问候卡 `GreetingCard.tsx` 目前为纯展示组件，仅接收 `displayName` 与 `today` 两个 props，无外部数据请求。天气功能需要一个稳定、可降级的外部数据源接入点。

## Goals / Non-Goals

**Goals:**
- 后端提供单一、可缓存、可降级的天气查询端点，前端只依赖本项目的 `/api`。
- 天气城市通过服务端环境变量配置，默认长沙。
- 天气展示失败时用户几乎无感，问候卡核心信息始终可用。
- 不引入新的第三方依赖。

**Non-Goals:**
- 不做多城市切换 UI、未来预报、逐小时天气、天气预警。
- 不做浏览器地理定位或用户级城市偏好（不改数据库与设置页）。
- 不改变 `/api/dashboard/summary` 的响应结构。

## Decisions

### 1. 后端代理 Open-Meteo，前端不直连外部服务

由后端 `app/services/weather.py` 用 `httpx` 调用 Open-Meteo 的 `current` 天气接口（免费、无需密钥），前端只请求 `GET /api/weather`。

- 理由：避免在前端暴露外部地址、统一走项目现有 CORS/CSRF/限流体系；Open-Meteo 免密钥，符合「不硬编码密钥」约束。
- 备选：前端直连 Open-Meteo（省一次转发），但会绕过项目统一请求层与限流，且外部服务 CORS/可用性不可控，弃用。

### 2. 服务端 TTL 缓存

用 `functools.lru_cache` + 时间阈值实现内存缓存：缓存结果附带抓取时间，TTL（默认 600 秒）内直接返回缓存；过期后重新抓取。全局单城市配置，缓存一份即可。

- 理由：天气变化慢，缓存能显著降低外部调用与失败面；无需引入 Redis。
- 备选：每次请求都抓取——外部 API 抖动会直接反映到看板；弃用。

### 3. 全链路降级，永不向前端抛 5xx

天气抓取的任何异常（超时、非 2xx、JSON 解析失败、天气码缺失）都在 service 层捕获，返回 `available=false` 的降级对象，`temperature=null`、中文描述为「天气暂不可用」、图标为通用图标；接口始终 200。

- 理由：天气是增强信息，不能因外部服务故障让问候卡报错或空白。
- 前端同样容错：query 失败或数据不可用时显示轻量占位。

### 4. 天气码映射表

在 service 层维护 WMO 天气码到 `{中文描述, 图标标识}` 的映射（晴/多云/阴/雾/毛毛雨/雨/雪/雷阵雨等）；未知码回退「未知天气」。前端根据图标标识渲染 emoji 或简单图形，不做复杂图标库依赖。

### 5. 前端独立 query，与 dashboard 数据解耦

在 `api.ts` 增加 `fetchWeather()`，`types.ts` 增加 `Weather` 类型；新增独立 React Query（`queryKey: ['weather']`，`staleTime` 与后端 TTL 对齐，设为 10 分钟）。`GreetingCard` 新增可选 `weather` prop，由 `DashboardPage` 从 hook 取值后传入。

- 理由：天气失败/加载不影响 dashboard 主查询；独立缓存减少重复请求。
- 备选：把天气塞进 `/api/dashboard/summary`——会把外部故障耦合进主接口，弃用。

### 6. 配置

`config.py` 新增：`weather_city`（默认「长沙」）、`weather_latitude`/`weather_longitude`（默认长沙经纬度 28.2282/112.9388）、`weather_cache_ttl_seconds`（默认 600）、`weather_timeout_seconds`（默认 5）。`.env.example` 补充占位值。

## Risks / Trade-offs

- [外部 Open-Meteo 在国内偶发不可达] → 全链路降级返回占位天气，问候卡不受影响；TTL 缓存减少请求频率。
- [进程内缓存多实例不共享] → 本项目为单进程单体；若未来多副本部署，各副本各自缓存一份，行为仍正确，仅外部调用次数增加。
- [经纬度与城市名需成对配置] → 文档中说明需同时设置 city 与经纬度；默认提供长沙值，开箱可用。
- [天气码映射不全] → 未知码回退通用描述，不会抛异常；可按反馈逐步补充映射。

## Migration Plan

- 纯新增功能，无数据迁移、无破坏性变更。
- 部署顺序：后端先上线（新端点对旧前端无害），前端随后发布（新增天气徽标）。
- 回滚：前端去掉天气 prop 即可恢复原问候卡；后端端点可保留不调用，无副作用。
- 验证：`openspec validate`、后端 pytest、前端 build、启动后 curl `GET /api/weather` 确认返回结构。

## Open Questions

无。城市定位方式已确认采用「默认长沙 + 环境变量可配置」，来源已确认采用 Open-Meteo 免费 API。
