# Design

## Context

前端为 React 19 + Vite + Tailwind v4 + TanStack Query + recharts，路由由 `react-router-dom` v7 管理。现状：`Layout.tsx` 渲染顶部 header（品牌名 + 4 个 NavLink + 邮箱 + 登出），`main` 限定 `max-w-5xl`；`DashboardPage.tsx` 单列纵向堆叠 5 个指标块、2 个图表、科目进度与数据表。

可用后端接口（均已存在，无需新增）：
- `GET /api/dashboard/summary` → `today{total,completed,pending,recommendation_count}`、`streak_days`、`total_minutes`、`week_minutes`、`completion_rate`、`subjects[]`、`trend[7]`（date/minutes/completed）
- `GET /api/exams` → `Exam{id,name,exam_date,daily_minutes}`
- `GET /api/exams/{id}/plan` → `Plan{exam_id, tasks[PlanTask]}`
- `GET /api/recommendations/today`、`POST /api/recommendations/{id}/adopt`
- `POST /api/logs`（task_id + completed）、`GET /api/logs?from=&to=`
- `POST /api/exams/{id}/plan/tasks`

约束：用户「今天」由后端按 `user.timezone` 判定，前端不持有时区逻辑；前端无本地日期库依赖。

## Goals / Non-Goals

**Goals:**
- 在不改任何后端接口的前提下完成三栏重排。
- 侧边栏与 Dashboard 的数据获取彼此独立，侧边栏统计请求失败不阻塞导航。
- 卡片粒度组件化，每个卡片自带 loading / empty / error 三态，不把三态判断堆在页面组件里。

**Non-Goals:**
- 不改 `LogPage` / `PlanPage` / `RecommendationsPage` 的内部结构，只让它们在新外壳里自适应宽度。
- 不新增后端字段（如「累计完成任务数」「今日任务列表」），一律前端从既有接口聚合。
- 不引入日期库、不引入图标库（用内联 SVG 或 emoji）。
- 不做移动端抽屉式侧边栏，窄屏只做顶部导航条降级。

## Decisions

### 1. 今日任务列表：前端聚合，不加后端接口
Dashboard 需要「今日学习目标」清单，但 `/api/dashboard/summary` 只给计数。方案：拉 `GET /api/exams` 拿到考试列表，再对每个考试拉 `GET /api/exams/{id}/plan`，在前端按 `scheduled_date === 今天` 过滤后合并、按 `position` 与未完成优先排序。

「今天」如何取：后端已按用户时区判定，前端拿不到。**用 `trend` 数组的最后一项日期作为「今天」**——`compute_dashboard` 中 trend 是 `today-6 … today`，最后一项必然是后端认定的今天。这样前端无需引入时区逻辑，与后端口径严格一致。

备选方案：新增 `GET /api/plan/today` 端点。放弃理由：本次明确不动后端，且考试数量级小（个位数），N 次请求可接受。

### 2. 累计完成任务数：从 subjects 聚合
指标卡需要「完成任务数」，后端只给 `completion_rate`。方案：`subjects[].completed` 求和即为有科目归属的已完成任务数。口径小偏差（无科目任务不计入），但对指标卡展示足够；不做前端反推（`completion_rate × 总数` 需要总数，同样缺失）。

### 3. 打卡日历：复用 `GET /api/logs?from&to=`
按当月首日与末日查询，前端用 `completed === true` 的 `log_date` 集合标记已打卡。切月时改变 query key 触发重新查询。备选方案是加按月聚合端点，放弃理由同上。

### 4. 快速添加任务：绑定「首个考试」
`POST /api/exams/{id}/plan/tasks` 必须带 exam_id。方案：若只有一个考试直接用；多个考试时使用列表中的第一个并在输入框下方提示「将添加到：{考试名}」。无考试时输入框禁用并提示先创建考试。`subject_id` / `chapter_id` 传 null，`phase` 传 `"custom"`，`est_minutes` 传 30，`position` 取当前今日任务数。

### 5. 勾选打卡走 `POST /api/logs`
勾选 → `POST /api/logs {task_id, completed: true}`；取消 → `{task_id, completed: false}`。后端会同步 `PlanTask.status`，因此成功后 invalidate `['dashboard']`、`['plan']`、`['logs']` 三个 query key。

### 6. 侧边栏打卡天数：独立 query，失败降级为 0
侧边栏用 `useQuery({queryKey:['dashboard'], queryFn: ...})` 与 Dashboard 共享同一缓存键，因此 Dashboard 已加载时零额外请求。失败时 `data` 为 undefined，用户卡片渲染「连续打卡 0 天」，导航不受影响（用 `?? 0` 而非抛错）。

### 7. 配色：CSS 变量集中定义
在 `index.css` 定义 `--accent: #f97316`（orange-500）、`--bg-page: #faf8f5`、卡片保持 `bg-white border-slate-200`。Tailwind v4 下直接用 `bg-[var(--accent)]` 或在 `@theme` 里注册 `accent` 颜色。图表强调色 `#f97316`，常规柱 `#fdba74`，网格线 `#ece9e2`。

### 8. 栅格与断点
- 外层：`flex`；侧边栏 `w-60 shrink-0`，主内容 `flex-1 min-w-0`（`min-w-0` 必须加，否则 recharts 撑破容器）。
- 桌面（`xl:` ≥1280px）：主区 `grid-cols-2` + 右侧栏 `w-72 shrink-0`。
- 平板（`lg:` 1024–1279px）：主区 `grid-cols-2`，右侧栏内容落到主区下方单列。
- 窄屏（<1024px）：侧边栏降级为顶部导航条，主区单列。

### 9. 组件划分
```
components/
  Layout.tsx            // 侧边栏 + 主内容容器（响应式切换）
  Sidebar.tsx           // 用户卡片 + 导航项 + 登出
  dashboard/
    GreetingCard.tsx    // 问候语 + 今日进度条
    MetricTiles.tsx     // 4 项指标
    TodayTasksCard.tsx  // 今日任务 + 勾选 + 快速添加
    AiAdviceCard.tsx    // 今日推荐 + 采纳
    TrendCard.tsx       // 近 7 天柱状图
    ChatPlaceholder.tsx // AI 对话占位
    ExamGoalsCard.tsx   // 考试倒计时
    StudyCalendarCard.tsx // 打卡日历
    RemindersPlaceholder.tsx // 学习提醒占位
  ui.tsx                // Card/SectionTitle 等基础件，主色改 accent
```
页面组件只负责取数与组合；三态在卡片内处理。

### 10. 移除的元素
原 Dashboard 的「各科目进度」条形列表与「查看数据表」折叠表**移除**——设计稿无对应位置，且指标卡已覆盖完成率；科目进度在「学习计划」页仍有呈现。`recharts` 的 AreaChart 用法一并移除（趋势统一为柱状图）。

## Risks / Trade-offs

- **N 次 plan 请求** → 考试数量为个位数时无感；若用户建了 10+ 考试会出现请求扇出。缓解：仅在 Dashboard 与侧边栏挂载时拉取，且与「学习计划」页共用 `['plan', examId]` 缓存键。
- **前端聚合的「今天」与用户时区不一致风险** → 通过取 `trend` 末项日期规避，前端不自行计算日期；日历的「今天」同样使用该值。
- **快速添加绑定首个考试可能选错考试** → 输入框下方明示目标考试名；多考试场景后续可加下拉选择（本次不做）。
- **科目进度从 Dashboard 移除可能丢信息** → 指标卡的完成率仍在，科目明细保留在「学习计划」页；属设计稿对齐的有意取舍。
- **指标「完成任务数」口径不完整** → 无科目归属的任务不计入；已与「完成率」并列展示，偏差可接受。
- **Tailwind v4 主题变量写法差异** → `@theme` 与 `@import "tailwindcss"` 的组合需实测；若 `@theme` 不可用，退回任意值写法 `bg-[#f97316]`。

## Migration Plan

纯前端改动，无数据迁移、无接口变更。回滚 = `git revert` 前端提交。后端与数据库不受影响。视觉切换是整页级别的，不存在新旧混排的中间态。

## Open Questions

- AI 对话与学习提醒的后端能力何时提供（不影响本次布局，只影响占位卡片何时替换）。
- 多考试场景下快速添加是否需要考试选择器（当前用首个考试 + 明示）。
