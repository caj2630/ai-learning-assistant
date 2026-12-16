# dashboard-layout Specification

## ADDED Requirements

### Requirement: AI 对话与学习提醒入口

系统 SHALL 将「AI 对话」与「学习提醒」区块渲染为真实功能入口：AI 对话卡片提供进入 `/chat` 的入口与快捷提问，学习提醒卡片展示考生当前的提醒开关状态与提醒时间并提供前往设置的入口；两块均不得显示「即将上线」标识或禁用控件。

#### Scenario: 渲染 AI 对话入口

- **WHEN** Dashboard 渲染完成
- **THEN** AI 对话卡片显示进入对话的入口与若干快捷提问，点击后导航到对话页并可带上所选问题

#### Scenario: 渲染学习提醒状态

- **WHEN** Dashboard 渲染完成且设置数据已返回
- **THEN** 学习提醒卡片按当前提醒开关与提醒时间显示状态，并提供前往设置的入口

#### Scenario: 设置数据加载失败

- **WHEN** 设置数据请求失败或尚未返回
- **THEN** 学习提醒卡片仍渲染标题与前往设置的入口，不阻塞其他卡片

## REMOVED Requirements

### Requirement: 占位区块

**Reason**: 「AI 对话」与「学习提醒」已接入真实功能，静态占位不再成立。

**Migration**: 两个占位卡片分别替换为「AI 对话入口」与「学习提醒状态」卡片，行为见本次 ADDED 的「AI 对话与学习提醒入口」。
