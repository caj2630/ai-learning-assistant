# Tasks

## 1. 基础样式与主题

- [x] 1.1 在 `frontend/src/index.css` 注册 accent 主题色与页面底色（`--accent: #f97316`、页面底色暖米白），验证 `npm run build` 通过且页面底色与强调色生效
- [x] 1.2 调整 `frontend/src/components/ui.tsx`：Button primary / Input focus 改用 accent 色，Card 增加可选 `className` 透传与更轻的阴影，验证 `tsc -b` 无类型错误

## 2. 应用外壳（app-shell）

- [x] 2.1 新增 `frontend/src/components/Sidebar.tsx`：用户卡片（邮箱前缀、头像首字母、连续打卡天数）+ 导航项 + 登出；连续打卡复用 `['dashboard']` query 并在失败时降级为 0，验证未登录态不渲染、失败时导航仍可点击
- [x] 2.2 重写 `frontend/src/components/Layout.tsx`：桌面端左侧固定侧边栏 + 主内容 `flex-1 min-w-0`，窄屏（<1024px）降级为顶部导航条，验证 1280px 与 390px 视口均无横向滚动条
- [x] 2.3 导航项映射到 `/`、`/log`、`/plan`、`/recommendations`，「AI 对话」「设置」渲染为禁用占位（不可点击、不可聚焦、标注即将上线），验证点击禁用项不跳转不报错
- [x] 2.4 验证 `LogPage` / `PlanPage` / `RecommendationsPage` 在新外壳内自适应宽度且内容未溢出

## 3. Dashboard 数据层

- [x] 3.1 新增 `frontend/src/hooks/useDashboardData.ts`：聚合 `dashboard`、`exams`、各考试 `plan`、`recommendations/today`，并以 `trend` 末项日期作为「今天」，验证后端未返回 trend 时不抛错
- [x] 3.2 导出今日任务列表（按 `scheduled_date === 今天` 过滤、未完成优先、`position` 次之）与累计完成任务数（`subjects[].completed` 求和），验证有/无考试、有/无今日任务两种情况
- [x] 3.3 实现勾选打卡 mutation（`POST /api/logs` 带 task_id 与 completed）并在成功后 invalidate `dashboard` / `plan` / `logs` / `recommendations`，验证勾选与取消勾选后统计数字同步更新

## 4. Dashboard 主区卡片

- [x] 4.1 实现 `GreetingCard`：按时段问候语 + 邮箱前缀 + 今日进度条（completed/total），验证今日任务为 0 时进度为 0% 且提示前往学习计划
- [x] 4.2 实现 `MetricTiles`：本周时长（小时一位小数）、连续打卡、完成任务、完成率，验证数值与 `/api/dashboard/summary` 口径一致
- [x] 4.3 实现 `TodayTasksCard`：今日任务清单 + 勾选 + 快速添加（绑定首个考试，标题为空不发请求，无考试时禁用），验证添加后列表与统计刷新
- [x] 4.4 实现 `AiAdviceCard`：推荐条目与理由 + 采纳按钮，验证采纳后今日任务出现该任务且推荐状态更新
- [x] 4.5 实现 `TrendCard`：近 7 天学习时长柱状图，今日柱用 accent 色高亮，验证全零时显示空态
- [x] 4.6 实现 `ChatPlaceholder`：AI 对话占位卡片，标注即将上线，验证点击输入框与按钮不发起任何请求

## 5. Dashboard 右侧栏

- [x] 5.1 实现 `ExamGoalsCard`：考试列表 + 剩余天数（已过期标记已结束）+ 无考试空态，验证天数与 `exam_date` 差值一致
- [x] 5.2 实现 `StudyCalendarCard`：当月网格 + 已打卡日期标记 + 今天标记 + 上/下月切换（按月查询 `GET /api/logs?from&to=`），验证切月后打卡标记对应正确月份、查询失败时仍渲染网格
- [x] 5.3 实现 `RemindersPlaceholder`：学习提醒占位卡片，标注即将上线，验证无副作用交互

## 6. Dashboard 页面组装与联调

- [x] 6.1 重写 `frontend/src/pages/DashboardPage.tsx`：三栏栅格（xl 双列 + 右侧窄栏，窄屏单列），组合全部卡片并保留加载态与错误提示，验证 `npm run build` 与 `npm run lint` 通过
- [x] 6.2 移除原「各科目进度」列表、「查看数据表」折叠表与 AreaChart 依赖，验证无残留未使用导入且构建通过
- [x] 6.3 端到端冒烟：登录后打开 Dashboard，勾选一个今日任务、添加一个今日任务、采纳一条推荐、切换日历月份，验证四类交互均生效且统计同步
- [x] 6.4 更新 `docs/dashboard.md`：补充三栏布局说明、卡片与接口对应关系、「今天」取值口径，验证文档中的接口示例仍可执行

## Workflow follow-up

- 全部任务完成并通过验证后，归档该 change（`openspec archive redesign-dashboard-layout`）。
- AI 对话与学习提醒的后端能力就绪后，另建 change 替换占位卡片。
