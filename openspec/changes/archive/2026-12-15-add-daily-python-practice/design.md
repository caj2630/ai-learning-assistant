# Design

## Context

动机与范围见 `proposal.md`，行为契约见 `specs/daily-practice/spec.md` 与 `specs/app-shell/spec.md`。当前实现约束：

- 现有定时任务模式为 `app/jobs/nightly.py` + `app/cli.py` 命令 + `app/main.py` lifespan 中的 `asyncio` 循环，由 `enable_scheduler` 总开关控制；默认关闭。
- `httpx` 已是后端依赖；前端无 Markdown 渲染库，聊天与知识库正文均以 `whitespace-pre-wrap` 纯文本展示。
- 存储为 SQLite，无迁移工具，新表由启动时 `create_all()` 创建，后加列由 `ensure_schema()` 幂等补齐。
- 本机（中国大陆网络）实测：`api.github.com`、`raw.githubusercontent.com`、`exercism.org` 可达；`exercism/python` 仓库许可为 MIT；题面位于 `exercises/practice/<slug>/.docs/instructions.md`，元数据位于 `.meta/config.json`。
- 知识库文档按 `user_id` 隔离；计划任务创建与知识库文本导入均已有带鉴权、配额与校验的写接口。

## Goals / Non-Goals

**Goals:**

- 用最小外部依赖跑通「抓取 → 全局内容池 → 查询接口 → 页面 → 复用既有写接口」的完整闭环。
- 抓取逻辑可测试（全 mock、不联网）、可幂等重放、可按日期补抓，来源失败时页面仍可用。
- 数据模型为后续英语精读预留 `track` 维度，未来加线路无需改表。

**Non-Goals:**

- 不在线判题或执行用户代码（无沙箱）。
- 不做题面翻译或 LLM 加工；不做每日难度递进曲线。
- 不新增写接口，不改造计划/知识库的现有行为。
- 不做用户侧的练习完成状态/打卡聚合（加入计划后沿用既有任务打卡）。

## Decisions

### 1. 数据模型：单表 `daily_contents`，全局内容、按 `track` 预留

```
daily_contents
  id           PK
  track        VARCHAR(20)    -- 目前只有 "python"
  for_date     DATE           -- 产品时区日期
  slug         VARCHAR(120)   -- 来源题目标识
  title        VARCHAR(200)
  body         TEXT           -- 归一化后的可读纯文本题面
  meta         JSON           -- 来源元数据快照（blurb/topics/authors 等）
  source_name  VARCHAR(100)   -- "Exercism"
  source_url   VARCHAR(500)
  license      VARCHAR(40)    -- "MIT"
  fetched_at   DATETIME
  UNIQUE(track, for_date)
```

- 内容全局共享而非按用户复制：同一天所有考生看同一道题，避免重复抓取与存储。
- 选单表 + `track` 而非为每条线路建表：英语精读的差异字段（译文、生词）可放进 `meta` 或后续加列；唯一约束保证每天每条线路只有一期。
- 不对 `slug` 加唯一约束：轮换用取模，题库耗尽后允许日后重复出现。

### 2. 选题：按日期序数取模，确定性且可重放

- 通过 GitHub Contents API 取 `exercises/practice` 目录得到 `slug` 列表，按字典序排序；取 `for_date.toordinal() % len(slugs)` 作为当日题目。
- 备选「按抓取顺序递增游标」：需要额外状态且补抓不可重放，放弃。
- 备选「按难度分级轮换」：Exercism 元数据是否含难度字段未实测，且会引入维护成本，放弃；先保证每天有题。
- 抓取题目只需两次请求：目录列表 + 目标题的 `instructions.md` / `.meta/config.json`（raw）。可选 `GITHUB_TOKEN` 配置提升匿名限流上限（60 次/小时），默认不配也足够每日一题。

### 3. 抓取适配层：单模块内按来源隔离

- 新增 `app/services/daily.py`，内部由 `fetch_exercise_catalog()`、`fetch_exercise(slug)`、`normalize_body(markdown)`、`pick_for_date(slugs, for_date)`、`ensure_daily_content(db, for_date)`、`get_latest(db, for_date)` 组成；来源相关细节（URL、解析）只出现在抓取函数中，后续换源或加线路只替换这一层。
- 测试对 `httpx` 打桩并复用测试目录下的题面 fixture，不访问网络。
- 失败语义：抓取异常只记日志并返回 `None`，不写半成品；幂等规则为 `(track, for_date)` 已存在则直接返回已有记录。

### 4. 展示：后端把 Markdown 题面归一化为纯文本

- 前端无 Markdown 库，现有页面统一 `whitespace-pre-wrap` 展示纯文本。
- 在 `normalize_body()` 做轻量转换：去掉代码围栏标记、标题 `#` 符号与强调符号，表格行转为 `列1 | 列2` 纯文本行，保留换行与代码缩进。写入 `body` 的是归一化结果，原始 Markdown 不落库。
- 备选「前端引入 Markdown 渲染依赖」：多一个依赖、需处理 HTML 注入面，与项目克制依赖的风格不符，放弃；备选「直接存原始 Markdown」：页面裸露 `#`、`|`、``` 可读性差，放弃。

### 5. 接口：只加一个只读接口，写动作全部复用现有接口

- `GET /api/daily/practice`（`Depends(get_current_user)`）：按产品时区（`Asia/Shanghai`）计算今天；当日有内容返回之；否则回退 `for_date <= today` 的最近一期并标 `is_stale: true`；无任何内容返回 `{"date": today, "exercise": null}`。
- 响应字段：`date`、`exercise: {id, for_date, slug, title, body, meta, source_name, source_url, license, is_stale} | null`。
- 「加入今日计划」前端复用 `POST /api/exams/{exam_id}/plan/tasks`（取考试列表首项，标题 `Python 每日一练：{title}`，`scheduled_date` 取页面今天，`est_minutes: 30`）；「存入知识库」复用 `POST /api/knowledge/documents/text`（标题 `Python 每日一练：{title}`，正文为题面 + 来源署名行）。不新增写接口，鉴权、配额、校验走现有路径。
- 重复添加保护在前端完成：成功添加后在当前日期内记录该练习已添加并禁用动作；刷新页面允许再次添加（不做后端去重，避免改动现有任务接口语义）。

### 6. 调度与 CLI：复用 nightly 模式

- 新增 `app/jobs/daily_practice.py#run_daily_practice(target_date=None, db=None)`；`app/main.py` 新增 `_daily_practice_loop()`，时间由 `daily_practice_at_utc`（默认 `16:05`，即北京时间 00:05）控制，仅在 `enable_scheduler=True` 时启动。
- 新增 CLI 命令 `python -m app.cli fetch-daily [--date YYYY-MM-DD]`，与调度共用 `ensure_daily_content`。
- 备选「并入 nightly 任务」：推荐生成依赖 LLM 与考试数据，与练习抓取无耦合，独立循环可单独失败与单独补抓，放弃合并。

### 7. 前端接入

- 新增 `src/pages/DailyPracticePage.tsx`，路由 `/practice`；`Sidebar.tsx` 的 `links` 增加「每日一练」项（放在「知识库」与「设置」之间），窄屏顶部导航由现有 `Layout` 自动复用同一列表。
- 数据获取用现有 `@tanstack/react-query` 模式；「加入今日计划」复用看板已有的任务创建 mutation 写法并刷新 `plan`/`dashboard` 缓存键；「存入知识库」成功后提示并刷新 `knowledge` 相关缓存键。

## Risks / Trade-offs

- [运行环境无法访问 GitHub] → 抓取失败只记日志，接口回退最近一期或返回空态，页面不崩；后续可加快照/备用源适配器，不影响数据模型。
- [GitHub API 匿名限流（60 次/小时）] → 每日仅 2 次请求；提供可选 `GITHUB_TOKEN` 配置用于高频补抓或测试环境。
- [Exercism 题面为英文] → v1 保持原文，页面提供「存入知识库 / 对话」路径让考生借 AI 追问；翻译留待后续以 LLM 加工接入，且需保持无密钥可降级。
- [题面 Markdown 归一化可能丢失表格/代码结构] → 用 fixture 覆盖标题、表格、代码块等常见结构并断言语义可读；若效果不佳再考虑前端渲染依赖。
- [启用调度前内容池为空] → 文档写明部署后需执行一次 `fetch-daily` 或开启调度；验收测试用 CLI 补抓验证。
- [时区边界（非 Asia/Shanghai 用户）] → 统一按产品时区取「今天」，跨时区用户最多看到前一天内容，影响可接受。

## Migration Plan

1. 部署新代码：启动时 `create_all()` 自动创建 `daily_contents` 表；无既有数据迁移。
2. 执行 `python -m app.cli fetch-daily` 预热当日内容（或开启 `enable_scheduler` 等待每日任务）。
3. 回滚：移除路由注册与前端入口即可，`daily_contents` 表可保留，旧版本不读取该表，无破坏性影响。

## Open Questions

- `exercises/practice/<slug>/.meta/config.json` 实际包含哪些字段（如 `blurb`、`topics`、`authors`）需在实现时实测确认；界面只展示存在且已确认的字段，不阻塞数据模型与任务拆分。
- 是否需要为「已存入知识库」提供跨刷新持久化的标记（例如知识库文档标题去重提示）：v1 仅做前端成功提示，后续按反馈决定。
