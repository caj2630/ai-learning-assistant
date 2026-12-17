# Tasks

## 1. 后端配置与契约

- [x] 1.1 在 `app/config.py` 新增天气配置：`weather_city`（默认「长沙」）、`weather_latitude`（默认 28.2282）、`weather_longitude`（默认 112.9388）、`weather_cache_ttl_seconds`（默认 600）、`weather_timeout_seconds`（默认 5）；在 `backend/.env.example` 补充对应占位值。验证：`python -c "from app.config import get_settings; s=get_settings(); print(s.weather_city, s.weather_latitude)"` 输出长沙与默认经纬度。
- [x] 1.2 在 `app/schemas.py` 新增 `WeatherOut`（字段：city、temperature、description、icon、available，其中 temperature 可为 null）。验证：`python -c "from app.schemas import WeatherOut; print(WeatherOut(city='长沙', temperature=26.0, description='晴', icon='sunny', available=True))"` 正常序列化。

## 2. 天气服务与接口

- [x] 2.1 新增 `app/services/weather.py`：用 httpx 调用 Open-Meteo `current` 接口取温度与天气码；实现 WMO 天气码到中文描述+图标的映射（含未知码回退「未知天气」）；实现带 TTL 的缓存（默认 600 秒，`available` 与抓取时间一并缓存）；任何异常均捕获并返回降级对象（`available=false`、temperature=null、描述「天气暂不可用」）。验证：新增 `backend/tests/test_weather.py`，覆盖已知/未知天气码映射、缓存命中不重复抓取、抓取超时/非 2xx/坏 JSON 的降级返回。
- [x] 2.2 新增 `app/routers/weather.py` 的 `GET /api/weather`，调用天气服务返回 `WeatherOut`；在 `app/main.py` 注册 router。验证：`backend/tests/test_weather.py` 中接口测试确认 200 与响应结构；`pytest backend/tests/test_weather.py` 全部通过。

## 3. 前端天气数据层

- [x] 3.1 在 `src/types.ts` 新增 `Weather` 类型（与 `WeatherOut` 对齐）；在 `src/api.ts` 新增 `fetchWeather(): Promise<Weather>` 调用 `/api/weather`。验证：`npm run build` 类型检查通过。
- [x] 3.2 新增天气 React Query（可置于 `useDashboardData.ts` 或新 hook），`queryKey: ['weather']`、`staleTime` 设为 10 分钟，并对外暴露 weather 数据/加载态/错误态。验证：`npm run build` 通过，且 hook 返回值类型正确。

## 4. 问候卡天气展示

- [x] 4.1 `GreetingCard.tsx` 新增可选 `weather?: Weather` prop，在问候语旁展示天气徽标（图标 + 温度 + 描述）；`DashboardPage.tsx` 从 hook 取天气数据传入。验证：`npm run build` 通过。
- [x] 4.2 实现加载/失败降级：天气未返回或 `available=false` 时显示轻量占位或不可用提示，问候语与今日目标进度始终正常渲染。验证：在浏览器打开看板，阻断 `/api/weather` 后问候卡核心内容仍完整、天气区显示占位。

## 5. 集成验证与文档

- [x] 5.1 启动后端与前端，验证端到端：`curl http://localhost:8000/api/weather` 返回 `{city,temperature,description,icon,available}`；浏览器看板问候卡显示长沙天气徽标。验证：冒烟命令与页面观察均通过。
- [x] 5.2 运行 `openspec validate add-greeting-weather --json` 确认变更工件完整一致。验证：校验通过（无 error）。
