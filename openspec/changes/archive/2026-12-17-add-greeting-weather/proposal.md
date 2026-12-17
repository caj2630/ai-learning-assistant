# Proposal

## Why

学习看板的问候卡目前只有「时段问候语 + 用户邮箱前缀 + 今日目标进度」，信息单薄。源哥希望在问候卡上展示当前天气，让每天打开看板时能顺带看到所在城市的天气，提升看板的温度感与日常使用体验。

## What Changes

- 新增后端天气查询接口 `GET /api/weather`：由后端代理调用 Open-Meteo 免费 API（无需密钥），返回当前温度、天气码对应的中文描述与图标标识；后端做 TTL 缓存，避免每次请求都打外部网络。
- 天气城市默认取「长沙」，可通过后端环境变量配置城市名与经纬度，无需改动用户设置表。
- 查询失败（外部 API 不可用、超时、网络异常）时接口降级返回「天气暂不可用」占位数据而非报错，保证问候卡始终完整渲染。
- 前端新增天气数据获取与缓存（React Query，合理 staleTime），在问候卡问候语旁展示天气徽标（图标 + 温度 + 天气描述）。
- 天气展示为增强信息，加载中与失败均不阻塞、不破坏现有问候卡与今日目标进度。
- 不做：多城市切换 UI、逐小时/未来预报、浏览器定位、用户级城市设置、天气预警。

## Capabilities

### New Capabilities

- `weather`: 定义天气数据的获取来源、缓存与降级策略、天气码到中文描述与图标的映射，以及对外查询接口的契约。

### Modified Capabilities

- `dashboard-layout`: 问候卡在原有「时段问候语 + 用户邮箱前缀 + 今日目标进度」基础上，新增当前天气徽标的展示及其加载/失败降级呈现规则。

## Impact

- 后端：`app/config.py`（天气城市名、经纬度、缓存 TTL、请求超时配置）、`app/services/weather.py`（新增，Open-Meteo 调用 + 缓存 + 天气码映射）、`app/schemas.py`（`WeatherOut`）、`app/routers/weather.py`（新增，注册到 `main.py`）、`.env.example`（天气配置占位值）。
- 前端：`src/types.ts`（`Weather` 类型）、`src/api.ts`（天气查询函数）、`src/hooks/useDashboardData.ts` 或新增 hook（天气 query）、`src/components/dashboard/GreetingCard.tsx`（天气徽标展示）。
- 依赖：无新增第三方依赖，`httpx` 已在 `requirements.txt` 中。
- 测试：新增 `backend/tests/test_weather.py`，覆盖天气码映射、缓存命中、外部 API 失败降级与接口结构。
- 兼容性：天气接口为新增端点，不影响现有 `/api/dashboard/summary` 契约；问候卡为增量展示，无破坏性变更。
