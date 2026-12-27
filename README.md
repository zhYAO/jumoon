# JUMOON 管理后台

员工使用工作邮箱登录。前端、FastAPI、PostgreSQL 通过同源 `/admin-api` 完成以下 MVP 业务。

| 员工入口 | 可完成的业务 |
| --- | --- |
| 项目管理 `/campaigns` | 按项目或达人查找项目，展开查看达人和其他参与项目。具有新建项目权限的员工可在所有项目中添加或移出达人。 |
| 财务看板 `/analytics` | 按项目和币种核对已付款笔数、分币种收款总额、月度支出和付款方式分布，导出付款明细。 |
| 付款管理 `/finance/payments` | 申请、撤回、补充重提、共享待办审批、登记实际付款与凭证，导入及导出付款明细表。 |
| 系统管理 `/system/user`、`/system/role`、`/system/operate-log` | 管理员工及岗位分配、查六个固定岗位和操作日志。管理员和初始化超管可访问系统菜单。 |

页面发起申请或重提时，达人和收款人须属于当前项目。收款人默认与达人同名，金额必须为正，须提供 PNG 或 JPEG 合作截图。合作日期和合作完成日期选填，精确到日。Excel 允许补录未关联的历史收款人，无需截图。

财务共享待办，具备权限的员工可以处理自己发起的申请。登记完成后进入已付流水，项目看板按币种统计。已付款单仅超级管理员有权删除。

付款管理可直接上传「数据表」或旧版付款明细表。先匹配项目和员工，再按项目匹配达人。有新建项目权限的导入人可批量勾选要加入项目的达人。核对逐行结果及各币种新增支出，确认导入后生效。系统记住本人的成功匹配并跳过重复记录。导出使用当前筛选范围内有权导出的记录，列顺序见[付款表导入说明](docs/付款表导入.md)。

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

新库需要按[后端说明](backend/README.md)初始化员工。日常在仓库根目录执行 `pnpm dev:all` 或 `npm run dev:all`。命令会先只读检查 PostgreSQL 连接和迁移版本，通过后启动 Umi 和 FastAPI。打开 [首页](http://localhost:7788/)，未登录时会进入登录页。按 `Ctrl+C` 可一并停止两个开发服务。

如果启动提示无法连接数据库，请先核对 PostgreSQL 服务和 `DATABASE_URL`。macOS 默认连接可用 `pg_isready -d jumoon` 检查。若服务日志提示 `postmaster.pid` 冲突，请先确认进程和数据目录，避免误删运行中实例的锁文件。版本不匹配时，确认目标是本地开发库，备份后执行上面的迁移命令，再重新启动。启动脚本不会自动迁移。

开发代理将 `/admin-api` 转发到 `127.0.0.1:8000`。默认连接本机 `jumoon` 库，可通过 `DATABASE_URL` 指定其他开发库。设置 `PORT` 可更换前端端口，默认 `APP_ORIGIN` 会随端口更新。若使用其他主机名访问，设置 `APP_ORIGIN` 使其与地址栏源一致。单独启动前端可执行 `pnpm dev`。

## 回归检查

前端运行 `pnpm run setup`、`pnpm test`、`pnpm exec tsc --noEmit` 和 `pnpm build`。后端在独立 PostgreSQL 完成迁移后执行 `uv run pytest`。浏览器联调使用真实账号、后端和数据库。

[协作约定](AGENTS.md) · [设计规范](DESIGN.md) · [系统管理产品手册](docs/系统管理产品手册.md) · [性能验收](docs/frontend-performance.md) · [UAT 发布与回退](docs/ci-cd-release.md)
