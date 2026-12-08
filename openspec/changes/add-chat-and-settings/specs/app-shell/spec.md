# app-shell Specification

## MODIFIED Requirements

### Requirement: 导航项与路由映射

系统 SHALL 提供「学习看板」「学习记录」「学习计划」「今日推荐」「AI 对话」「设置」六个可跳转导航项，分别指向 `/`、`/log`、`/plan`、`/recommendations`、`/chat`、`/settings`。

#### Scenario: 点击导航项跳转

- **WHEN** 考生点击一个可跳转导航项
- **THEN** 系统导航到对应路由且不刷新整页

## REMOVED Requirements

### Requirement: 未实现导航项禁用占位

**Reason**: 「AI 对话」与「设置」已实现为真实页面，禁用占位不再成立。

**Migration**: 导航项改为指向 `/chat` 与 `/settings` 的可跳转链接；窄屏顶部导航同步增加「对话」「设置」两项。
