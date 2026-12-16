# Tasks

## 1. 数据模型、配置与 LLM 练习生成

- [x] 1.1 在 `backend/app/models.py` 新增 `DailyPractice` 模型（`user_id`/`exam_id`/`for_date`/`subject_id`/`subject_name`/`title`/`body`/`answer`/`explanation`/`generated_by`/`source_*`/`meta`/`created_at`，`UNIQUE(user_id, for_date, exam_id)`），保留 `DailyContent` 不变，验证：测试中 `create_all()` 建表且同一用户同一目标同一日期唯一约束生效
- [x] 1.2 在 `backend/app/config.py` 增加 `daily_practice_max_goals`（默认 3）与 `llm_practice_model`（默认 `deepseek-chat`），验证：单测确认默认值与环境变量覆盖生效
- [x] 1.3 在 `backend/app/schemas.py` 增加 `PracticeDraft`（标题/题面/参考答案/解析必填及长度上限、所属科目可选）并在 `backend/app/services/llm.py` 增加 `PRACTICE_SYSTEM_PROMPT` 与 `generate_practice(context, references) -> PracticeDraft`，验证：单测覆盖合法 JSON 解析、非法 JSON 或缺失字段抛 `LLMError`

## 2. 目标选取与混合供给服务

- [x] 2.1 在 `backend/app/services/daily.py` 新增 `active_goals(db, user, today)`（`exam_date >= today`，按 `(exam_date, id)` 升序，最多 `daily_practice_max_goals` 个）与 `match_source(exam)`（名称含 `python` 不区分大小写返回 `python`，否则 `None`），验证：单测覆盖排序、上限、过期目标排除、无目标与匹配大小写
- [x] 2.2 在 `backend/app/services/daily.py` 实现 `ensure_daily_practice(db, user, exam, for_date, llm)`：先查 `(user_id, for_date, exam_id)`；题库源目标复用 `ensure_daily_content` 并可回退 LLM；其他目标以 目标/科目章节/今日与逾期任务/剩余天数 组织上下文，调用 `search` + `build_reference_block` 注入知识库资料后调用 `generate_practice`；记录 `subject_id` 匹配、引用列表；LLM 不可用或校验失败返回 `None` 不写半成品；捕获 `IntegrityError` 返回已有行，验证：mock `httpx` 与假 LLM 的单测覆盖上述分支
- [x] 2.3 在 `backend/app/services/daily.py` 实现 `ensure_daily_practices(db, user, for_date, llm)` 返回目标与练习配对列表（含 `None` 练习的目标），验证：单测覆盖多目标混合结果、单目标失败不影响其他目标、重复调用不重复触发 LLM/抓取
- [x] 2.4 重写/扩展 `backend/tests/test_daily_practice.py`：保留抓取与归一化用例，新增目标选取、题库源路径（不调用 LLM）、LLM 路径（含知识库引用）、LLM 不可用局部降级、非法草稿不落库、缓存幂等用例，验证：这些用例全部通过且不访问外部网络

## 3. 查询接口

- [x] 3.1 在 `backend/app/schemas.py` 增加练习输出模型（目标分组 `goal_name`/`exam_date`/`days_left`/`practice` 与练习字段含 `references`）并改写 `backend/app/routers/daily.py` 的 `GET /api/daily/practice`：注入 `get_llm_client`，对缺失目标懒生成，返回 `{date, goals}`，未登录 401，无目标返回空数组，验证：单测覆盖当日已生成、某目标为 null、无目标、未登录
- [x] 3.2 在 `backend/tests/test_daily_practice.py` 补充接口用例：多目标按日期升序、`days_left` 计算、题库源与 LLM 混合目标返回、二次请求不再调用 LLM（依赖依赖覆盖假 LLM 计数），验证：用例通过

## 4. 预生成任务、CLI 与文档

- [x] 4.1 改写 `backend/app/jobs/daily_practice.py` 的 `run_daily_practice(target_date=None, db=None, llm=None)`：遍历有未过期目标的用户，对每个目标调用 `ensure_daily_practice`，返回处理的练习数并记录失败日志，验证：单测覆盖写入当日记录、二次运行幂等、单个失败不影响其他
- [x] 4.2 更新 `backend/app/cli.py` 的 `fetch-daily [--date]` 输出与行为（调用新 `run_daily_practice`），并确认 `backend/app/main.py` 调度循环仍按 `daily_practice_at_utc` 触发且异常被捕获，验证：`python -m app.cli fetch-daily --help` 正常输出、调度循环单测通过
- [x] 4.3 重写 `docs/daily-practice.md`：学习目标选取规则、混合供给与降级、响应结构示例、CLI 与调度、缓存与配置项，验证：文档示例与接口实现一致、命令按写法可执行

## 5. 前端按学习目标分组

- [x] 5.1 更新 `frontend/src/types.ts` 与 `frontend/src/api.ts` 的目标分组与练习类型；改写 `frontend/src/pages/DailyPracticePage.tsx` 按学习目标渲染目标卡（名称、考试日期/倒计时、科目标签、标题、纯文本题干、可展开参考答案与解析、来源署名或 AI 标识与参考资料），覆盖目标不可用、无学习目标空态、加载与请求失败，验证：`npm run build` 与 `npm run lint` 通过
- [x] 5.2 在页面实现按目标动作：「加入今日计划」建到练习所属 `exam_id`（标题含目标名与练习标题、`est_minutes: 30`、带匹配 `subject_id`、按 `${date}:${exam_id}` 防重复）与「存入知识库」（正文含题面、参考答案、解析与来源说明，失败或超配额展示错误），验证：构建与 lint 通过，并在本地运行中验证两个动作调用参数与结果
- [x] 5.3 用浏览器自动化（Playwright）验证 `/practice`：多目标分组与倒计时、展开答案与解析、加入今日计划创建到对应目标并带科目标、存入知识库成功、目标不可用提示、无学习目标空态、窄屏导航可用，验证：脚本断言全部通过并保存截图

## 6. 集成验收

- [x] 6.1 运行后端全量测试 `pytest` 与 `ruff check app tests`，验证：全部通过且新增用例无外部网络访问
- [x] 6.2 本地真实运行 `python -m app.cli fetch-daily` 与 `GET /api/daily/practice`（开发库含「英语四级」「Python 二级」目标）：验证英语目标走 LLM/知识库或降级提示、Python 目标走 Exercism 源，均落库缓存且二次请求不重复生成
- [x] 6.3 前端 `npm run build && npm run lint` 通过，并用真实浏览器流程确认多目标页面展示与两个动作

## Workflow follow-up

- 评审通过后归档本 change；归档前确认主规格 `openspec/specs/daily-practice/spec.md` 的 Purpose 与需求合并结果符合预期。
- 归档后检查无残留的旧单题接口引用与测试。
