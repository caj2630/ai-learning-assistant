# Proposal

## Why

学习助手已有学习计划、今日推荐、打卡与知识库，但没有平台侧的「每日学习内容」：考生每天需要自己找题、抄题、再手动建任务，学习入口是空的。Python 每日一练用开源可商用的 Exercism 题库（MIT）提供每日一题，并把结果接进现有的计划与知识库闭环，让考生打开应用就有题可做、可计划、可追问。

## What Changes

- 新增平台级每日 Python 练习：从 Exercism 开源题库按日期确定性选一题，抓取题面与元数据（标题、简介、主题等）存入全局每日内容池；同一天重复抓取幂等不覆盖，支持按日期补抓。
- 新增查询接口 `GET /api/daily/practice`：返回指定「今天」（按产品时区）的练习；当日内容缺失时回退最近一期并标记 `stale`；内容池为空时返回空结果而非错误。
- 新增「每日一练」页面与侧边栏导航项：展示题面（转为可读纯文本）、日期、来源署名（Exercism · MIT）与原文链接。
- 页面提供「加入今日计划」与「存入知识库」两个动作，复用现有计划任务与知识库文本导入接口，不新增写接口。
- 新增抓取 CLI 命令与调度循环，抓取失败只记日志、不阻塞页面；调度默认关闭时可用 CLI 手动补抓。
- 数据模型为未来的英语精读预留 `track` 字段，本次不实现英语线路；不做在线判题 / 代码执行沙箱，不做题面翻译（留待后续接入 LLM）。
- 不引入新的前端或后端依赖。

## Capabilities

### New Capabilities

- `daily-practice`: 平台级每日 Python 练习的内容来源与日期轮换、全局内容池存储与幂等抓取、今日练习查询接口与回退降级，以及「每日一练」页面的呈现与「加入今日计划」「存入知识库」动作。

### Modified Capabilities

- `app-shell`: 「导航项与路由映射」由七个导航项扩展为八个，新增「每日一练」→ `/practice`，窄屏顶部导航同步。

## Impact

- 后端：新增 `app/models.py`（`DailyContent` 表）、`app/services/daily.py`（抓取适配、选题、归一化、回退）、`app/routers/daily.py` 与 `app/schemas.py`（查询接口）、`app/jobs/daily_practice.py`（定时任务）、`app/cli.py`（`fetch-daily` 命令）、`app/main.py`（注册路由与调度循环）、`app/config.py`（抓取相关配置）。
- 数据库：新增 `daily_contents` 表（全局，非按用户隔离），`UNIQUE(track, for_date)`；启动时 `create_all()` 建表，无迁移。
- 前端：新增 `src/pages/DailyPracticePage.tsx`，修改 `src/components/Sidebar.tsx`、`src/App.tsx`、`src/types.ts`、`src/api.ts`。
- 依赖：无新增（HTTP 抓取复用已有 `httpx`）。
- 测试：新增 `tests/test_daily_practice.py` 与题面 fixture，网络调用全部 mock。
- 文档：新增 `docs/daily-practice.md`。
- 归档顺序：本 change 对 `app-shell` 的增量建立在「七个导航项」之上，需在 `add-knowledge-base-rag` 之后归档。
