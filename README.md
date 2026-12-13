# JUMOON 管理后台

员工使用工作邮箱登录。前端、FastAPI、PostgreSQL 通过同源 `/admin-api` 完成以下 MVP 业务。

| 员工入口 | 可完成的业务 |
| --- | --- |
| 项目管理 `/campaigns` | 查询、新建项目。获付款权限者可选择全部项目，流水继续按员工数据范围查询。 |
| 财务看板 `/analytics` | 按项目和币种核对已付金额、趋势和方式分布，打开已付款明细或导出。 |
| 付款管理 `/finance/payments` | 申请、撤回、补充重提、共享待办审批、登记实际付款与凭证，导入及导出付款明细表。 |
| 系统管理 `/system/user`、`/system/role`、`/system/operate-log` | 管理员工及岗位分配、查六个固定岗位和操作日志。管理员和初始化超管可访问系统菜单。 |

付款申请按项目提交，金额必须为正。财务共享待办，具备权限的员工可以处理自己发起的申请；登记完成后进入已付流水，项目看板按币种统计。相同付款编号重复导入时跳过，导出范围沿用当前筛选。

## 本地运行

首次运行时，准备 Node.js、pnpm、uv、Python 3.14 和正在运行的 PostgreSQL 18，在本机创建 `jumoon` 数据库，并在仓库根目录安装依赖。

```sh
pnpm install --frozen-lockfile
```

macOS 可使用本机免密数据库连接，也可以设置自己的连接串。

```sh
export DATABASE_URL="${DATABASE_URL:-postgresql+psycopg:///jumoon}"
```

Windows PowerShell 按本机 PostgreSQL 账号和密码设置连接串。

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://postgres:YOUR_PASSWORD@127.0.0.1:5432/jumoon'
```

在同一个终端执行迁移。

```sh
uv run --locked --directory backend alembic upgrade head
```

新库需要按[后端说明](backend/README.md)初始化员工。日常在仓库根目录执行 `pnpm dev:all`，同时启动 Umi 和 FastAPI。打开 [登录页](http://localhost:7788/login)，按 `Ctrl+C` 可一并停止两个开发服务。

开发代理将 `/admin-api` 转发到 `127.0.0.1:8000`。默认连接本机 `jumoon` 库，可通过 `DATABASE_URL` 指定其他开发库。设置 `PORT` 可更换前端端口，默认 `APP_ORIGIN` 会随端口更新。若使用其他主机名访问，设置 `APP_ORIGIN` 使其与地址栏源一致。单独启动前端可执行 `pnpm dev`。

## 回归检查

前端运行 `pnpm run setup`、`pnpm test`、`pnpm exec tsc --noEmit` 和 `pnpm build`。后端在独立 PostgreSQL 完成迁移后执行 `uv run pytest`。浏览器联调使用真实账号、后端和数据库。

[协作约定](AGENTS.md) · [设计规范](DESIGN.md) · [系统管理产品手册](docs/系统管理产品手册.md) · [性能验收](docs/frontend-performance.md) · [UAT 发布与回退](docs/ci-cd-release.md)
