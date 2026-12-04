# Proposal

## Why

当前前端是「顶部横向导航 + 单列 `max-w-5xl`」结构，Dashboard 把统计、图表、科目进度纵向堆叠，信息密度低、右侧大片留白，备考者每天最关心的「今天学什么 / 距离考试还有几天 / 这周节奏如何」需要滚动才能看全。参考设计稿已确定为「左侧边栏 + 中间双列卡片 + 右侧窄栏」的三栏工作台布局，本次按该设计稿重排应用外壳与 Dashboard。

## What Changes

- **应用外壳**：移除顶部横向导航，改为固定宽度的左侧边栏，包含用户卡片（头像首字母、邮箱前缀、连续打卡天数）与导航项；主内容区由 `max-w-5xl` 单列改为自适应宽度的三栏栅格容器。
- **导航项**：5 项 —— 学习看板（`/`）、学习记录（`/log`）、学习计划（`/plan`）、今日推荐（`/recommendations`）可跳转；AI 对话与设置为禁用占位项（置灰、不可点击、标注即将上线）。原「打卡」入口更名为「学习记录」，「今日推荐」上移为独立入口。
- **Dashboard 重排为三栏**：
  - 中间主区双列：问候卡（含今日目标进度条）、四项指标卡（本周时长 / 连续打卡 / 完成任务 / 完成率）、今日学习目标（可勾选打卡 + 快速添加）、AI 学习建议（可采纳）、本周学习趋势（柱状图，今日高亮）、AI 对话（占位）。
  - 右侧窄栏：学习目标（考试倒计时列表）、学习日历（当月打卡日历）、学习提醒（占位）。
- **数据接入**：问候/指标/趋势/科目进度/考试倒计时/今日任务/AI 建议/打卡日历全部接入既有接口，不新增后端端点；AI 对话与学习提醒为静态占位卡片。
- **配色**：主强调色由 indigo 统一为 orange（对齐设计稿），页面底色改为暖米白，卡片保持白底细边框。
- **BREAKING**：无接口变更；仅前端结构调整，`Layout` 不再导出顶部 header 结构。

## Capabilities

### New Capabilities

- `app-shell`: 应用外壳的导航结构、侧边栏用户卡片、导航项可用性与禁用占位行为、主内容区栅格容器，以及窄屏下的降级布局。
- `dashboard-layout`: Dashboard 三栏工作台的区块划分、各卡片的数据来源与交互（今日任务勾选打卡、快速添加任务、AI 建议采纳、趋势图今日高亮、打卡日历渲染），以及占位区块的呈现规则。

### Modified Capabilities

<!-- 无：openspec/specs/ 尚为空，add-ai-learning-assistant 未归档，dashboard 的既有需求本次不改变行为口径，仅改变呈现结构。 -->

## Impact

- **代码（前端）**：
  - 重写 `frontend/src/components/Layout.tsx`（顶部导航 → 侧边栏 + 三栏容器）。
  - 新增 `frontend/src/components/Sidebar.tsx` 与 `frontend/src/components/dashboard/` 下的区块组件（问候卡、指标卡、今日目标、AI 建议、趋势图、AI 对话占位、考试目标、打卡日历、提醒占位）。
  - 重写 `frontend/src/pages/DashboardPage.tsx`；`LogPage` / `PlanPage` / `RecommendationsPage` 仅在外壳内自适应，不改内部结构。
  - 调整 `frontend/src/components/ui.tsx` 主色与 `frontend/src/index.css` 底色。
- **API**：无新增、无签名变更。复用 `GET /api/dashboard/summary`、`GET /api/exams`、`GET /api/exams/{id}/plan`、`GET /api/recommendations/today`、`POST /api/recommendations/{id}/adopt`、`POST /api/logs`、`GET /api/logs?from&to`、`POST /api/exams/{id}/plan/tasks`。
- **依赖**：不新增 npm 依赖，继续用 Tailwind v4 + recharts + TanStack Query。
- **既有系统**：认证与后端逻辑不受影响；未归档的 `add-ai-learning-assistant` 变更不修改。
