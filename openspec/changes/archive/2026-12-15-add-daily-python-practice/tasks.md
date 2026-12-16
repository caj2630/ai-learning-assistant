# Tasks

## 1. 数据模型与抓取服务

- [x] 1.1 在 `backend/app/models.py` 新增 `DailyContent` 模型（`track`/`for_date`/`slug`/`title`/`body`/`meta`/`source_name`/`source_url`/`license`/`fetched_at`，`UNIQUE(track, for_date)`），验证：测试中调用 `create_all()` 可建表且唯一约束生效
- [x] 1.2 在 `backend/app/config.py` 增加抓取配置（题库仓库、可选 `github_token`、超时、`daily_practice_at_utc` 默认 `"16:05"`），验证：单测加载配置可得默认值并可用环境变量覆盖
- [x] 1.3 在 `backend/tests/fixtures/daily/` 放入题面 `instructions.md`（覆盖标题、表格、代码块、强调符号）与 `.meta/config.json` fixture，验证：测试全程不访问网络即可复用该 fixture
- [x] 1.4 新增 `backend/app/services/daily.py`：目录抓取、按日期序数取模选题、单题抓取、Markdown 题面归一化、幂等入库（同日已存在跳过不覆盖）、失败记日志不写半成品、回退最近一期查询，验证：`pytest backend/tests/test_daily_practice.py` 中 mock `httpx` 的失败/幂等/选题/归一化用例通过
- [x] 1.5 编写 `backend/tests/test_daily_practice.py` 覆盖来源不可达、重复抓取跳过、指定历史日期补抓（同一日期重复得到同一题）、缺失可选元数据仍入库，验证：上述用例全部通过

## 2. 查询接口

- [x] 2.1 在 `backend/app/schemas.py` 增加练习响应模型并在 `backend/app/routers/daily.py` 实现 `GET /api/daily/practice`（按 `Asia/Shanghai` 取今天、当日缺失回退最近一期并标 `is_stale`、空池返回 `exercise: null`），在 `backend/app/main.py` 注册路由，验证：接口命中当日练习返回 `is_stale=false`、回退返回 `is_stale=true` 且带所属日期
- [x] 2.2 在 `backend/tests/test_daily_practice.py` 补充鉴权与边界用例：未登录返回 401、内容池为空返回 200 且 `exercise` 为空，验证：这些用例通过

## 3. 每日抓取任务与 CLI

- [x] 3.1 新增 `backend/app/jobs/daily_practice.py` 的 `run_daily_practice(target_date=None, db=None)`，与 `ensure_daily_content` 共用抓取逻辑，验证：单测 mock 抓取后库中写入当日记录且再次运行幂等
- [x] 3.2 在 `backend/app/cli.py` 增加 `fetch-daily` 命令并支持可选 `--date YYYY-MM-DD`，验证：`python -m app.cli fetch-daily --help` 可正常输出命令说明（带 `cd backend`）
- [x] 3.3 在 `backend/app/main.py` lifespan 中新增调度循环，按 `daily_practice_at_utc` 触发且仅受 `enable_scheduler` 控制，失败仅记日志，验证：单测或启动检查确认 `enable_scheduler=False` 时不启动循环且异常被捕获
- [x] 3.4 新增 `docs/daily-practice.md` 记录接口字段、CLI 用法、调度时间与失败降级，验证：文档中的命令按写法可执行、接口示例与实现一致

## 4. 前端「每日一练」页面与导航

- [x] 4.1 在 `frontend/src/types.ts` 与 `frontend/src/api.ts` 增加练习类型与查询封装，新增 `frontend/src/pages/DailyPracticePage.tsx` 展示标题、日期、纯文本题面、来源署名（Exercism · MIT）与原文链接，覆盖加载、空态、回退提示、请求失败四种状态，验证：`npm run build` 与 `npm run lint` 通过
- [x] 4.2 在页面实现「加入今日计划」（复用 `POST /api/exams/{id}/plan/tasks`，取首个考试，标题 `Python 每日一练：{title}`，`est_minutes: 30`，无考试禁用并提示，成功后置为已添加且不重复创建）与「存入知识库」（复用 `POST /api/knowledge/documents/text`，标题含练习标题、正文含题面与来源署名，失败或超配额展示错误），验证：构建与 lint 通过，并在本地运行中手动点通两个动作
- [x] 4.3 在 `frontend/src/App.tsx` 注册 `/practice` 路由，在 `frontend/src/components/Sidebar.tsx` 增加「每日一练」导航项（位于「知识库」与「设置」之间），验证：桌面侧边栏与窄屏顶部导航均可跳转到 `/practice` 且激活态正确

## 5. 集成验收

- [x] 5.1 运行后端全量测试 `pytest`（含 `test_daily_practice.py`），验证：全部通过且测试过程无外部网络访问
- [x] 5.2 本地真实抓取一次 `python -m app.cli fetch-daily`（需网络可达 GitHub），随后用会话 Cookie 请求 `GET /api/daily/practice`，验证：返回当日题目、题面为可读纯文本、来源与许可字段齐全；断网场景由 5.1 用例覆盖
- [x] 5.3 前端 `npm run build && npm run lint` 通过，并在浏览器验证 `/practice` 页面的题面展示、加入今日计划、存入知识库与空态/回退提示

## Workflow follow-up

- 评审通过后归档本 change；归档顺序须排在 `add-knowledge-base-rag` 之后（`app-shell` 的导航增量为八个导航项）。
- 归档后确认 `openspec/specs/daily-practice/spec.md` 与 `openspec/specs/app-shell/spec.md` 内容符合预期。
