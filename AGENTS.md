# JUMOON 智能体工作指南

在仓库根目录运行 `git status -sb`，确认分支并保留用户已有改动。按任务查看相关实现和测试。业务口径冲突时，说明差异及影响，一次只向用户确认一个决定。

## 按任务定位

| 任务 | 优先查看 | 容易遗漏的行为 |
| --- | --- | --- |
| 页面与接口 | `src/pages/` → `src/domains/` → `src/shared/api/client.ts` | 页面通过领域服务调用同源 `/admin-api`。复用 `src/shared/` 的组件和会话处理，界面使用简体中文。 |
| 菜单与权限 | `config/staffRoutes.json`、`src/domains/iam/components/StaffGate.tsx`、`backend/app/iam/permissions.py` | 首页按服务端菜单顺序进入首个授权页。检查直接访问、刷新和无入口时退出。后端独立校验操作权限和数据范围。 |
| 项目与付款 | `backend/app/projects.py`、`backend/app/payment_requests.py` | 审批通过后仍待登记付款。改动状态流转时核对重复提交、并发冲突和审计记录。 |
| 看板与 Excel | `backend/app/finance.py`、`backend/app/payment_excel.py`、`backend/app/iam/scope.py` | 分别核对列表、看板和导出的可见范围。仅有运营岗位时可查看全部付款，但只能导出本人经办的记录。 |

付款日期按上海自然日处理，金额按币种分别汇总。删除已付款单后，列表、看板和导出应排除该单，原流水与审计仍保留。相关边界见 `backend/tests/test_paid_on.py` 和 `backend/tests/test_business_deletion.py`。

## 本地运行与验证

所有命令从仓库根目录执行。按改动范围选择检查。

- **安装**　`pnpm install --frozen-lockfile`。若缺少 Umi 生成类型，运行 `pnpm run setup`，不要手改 `src/.umi/`。
- **联调**　将 `DATABASE_URL` 指向已迁移的本地 PostgreSQL 开发库。空库初始化员工见 `backend/app/create_employee.py`。运行 `pnpm dev:all`，默认从 `http://localhost:7788/login` 进入。写请求报「请求来源无效」时，核对 `APP_ORIGIN` 和 CSRF 请求头，保留校验。
- **前端**　运行 `pnpm test`、`pnpm exec tsc --noEmit` 和 `pnpm build`。交互改动用 Edge 从实际入口复现，验证修复及相邻操作。权限变更分别用有权、无权账号检查。
- **后端**　在独立终端将 `DATABASE_URL` 指向新建的临时 PostgreSQL 测试库，再执行下列命令。迁移变更另用带数据的旧库副本演练升级。

```sh
uv run --locked --directory backend alembic upgrade head
uv run --locked --directory backend pytest -q
```

## 交付边界

- 修复缺陷时在 `tests/` 或 `backend/tests/` 补回归测试。交付前检查差异，说明业务影响、已运行的检查和未测范围。截图、导出样本和测试凭据留在仓库外。
- 仅在用户授权范围内提交、推送、合并或部署。日常业务改动保持 CI 和发布流程不变。推送到 `uat` 可能触发发布，先核对 `.github/workflows/uat.yml`。
