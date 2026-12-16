# app-shell Specification (Delta)

## MODIFIED Requirements

### Requirement: 导航项与路由映射

系统 SHALL 提供「学习看板」「学习记录」「学习计划」「今日推荐」「AI 对话」「知识库」「每日一练」「设置」八个可跳转导航项，分别指向 `/`、`/log`、`/plan`、`/recommendations`、`/chat`、`/knowledge`、`/practice`、`/settings`。

#### Scenario: 点击导航项跳转

- **WHEN** 考生点击一个可跳转导航项
- **THEN** 系统导航到对应路由且不刷新整页

#### Scenario: 窄屏导航包含知识库

- **WHEN** 考生在宽度小于 1024px 的视口打开任意已登录页面
- **THEN** 顶部导航条包含「知识库」入口并可跳转到 `/knowledge`

#### Scenario: 窄屏导航包含每日一练

- **WHEN** 考生在宽度小于 1024px 的视口打开任意已登录页面
- **THEN** 顶部导航条包含「每日一练」入口并可跳转到 `/practice`
