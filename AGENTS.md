# JUMOON 项目协作指南

## 开发入口

前端位于根目录，使用 Umi Max、React、TypeScript 和 Ant Design。FastAPI 与 Alembic 位于 `backend/`，统一通过同源 `/admin-api` 访问 PostgreSQL。启动、初始化员工和检查命令见 [README](README.md)。

1. 开发前核对 [Figma MVP](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=263-2)、[设计规范](DESIGN.md) 和对应业务模块。后台使用简体中文，设计对照截图、导出件、测试账号与联调产物放在仓库外。
2. 员工由 `/login` 登录，首页 `/` 按服务端菜单顺序进入首个已授权业务页。零入口保留退出。新增入口同时核对 Umi 路由、服务端授权和 `staffMenus`，复测侧栏、直接访问和刷新。
3. 系统管理遵循[产品手册](docs/系统管理产品手册.md)。六个固定岗位允许多选，员工至少一个岗位。变更认证、数据或接口前读[后端技术基线](docs/backend-architecture.md)。权限、数据范围、金额、状态流转与幂等校验由服务端执行。
4. 一个切片交付一个能从正常页面验证的行为。页面负责显示与交互，沿用现有领域服务与组件。口径冲突时用交互卡片一次确认一个业务决定。

## 验收与发布

- 前端执行 `pnpm test`、`pnpm exec tsc --noEmit`、`pnpm build`；全新检出先执行 `pnpm run setup`。用生产前端、真实员工和独立 PostgreSQL 从正常路由检查成功、无数据、失败恢复及权限边界。后端改动验证空库迁移、已有数据升级以及 pytest。
- 首页、看板、公共布局、依赖和静态资源改动，按[性能基线](docs/frontend-performance.md)交错比较同角色、同数据的生产构建。覆盖首屏、主操作、图表交互和延迟加载，记录版本、环境、样本数及差值。
- 构建、镜像、迁移与 ECS 发布遵循[自动发布规则](docs/ci-cd-release.md)。生产只发布通过检查的镜像 digest，容量结论来自同规格环境。
