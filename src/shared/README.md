# 前端公共层

`api/` 处理 HTTP 响应与认证会话，`utils/storage.ts` 保存当前页面会话。`constants/` 定义分页及状态，`messages/` 管理简体中文文案，`icons/` 映射菜单图标。

`hooks/` 提供查询、异步操作及浮层焦点管理，`components/Permission/` 按当前员工授权显示操作。业务规则和服务位于 `src/domains/`。

全局色板维护在 [theme.ts](theme.ts)。应用入口将色板写入根元素的 CSS 变量，页面用 `var(--jumoon-primary)`、`var(--jumoon-text)` 等语义色。Ant Design 主题、侧栏和图表使用同一份 `colors`。调整配色时同步检查选择项悬停、表单错误、待审核和已付款状态。
