# JUMOON 测试与正式自动发布方案

**合并到 `uat` 自动部署测试环境，合并到 `main` 自动部署正式环境。** 两条路径共用一份 GitHub Actions 工作流。分支决定部署目标，各自使用该次合并的提交和通过检查的前后端镜像 digest（镜像摘要），日常发布无需人工确认。每个环境是一台阿里云 ECS，同时运行 Nginx、FastAPI 和 PostgreSQL 18，供约 30 名员工使用；镜像在 GitHub 构建，服务器只拉取和运行。

| 合并目标 | 发布环境 | 服务器 | 当前可实施范围 |
| --- | --- | --- | --- |
| `uat` | 测试（UAT） | 现有个人阿里云 ECS，华东 2（上海），2 vCPU / 2 GiB | 可开发完整流程。云端配置就绪后实机联调和 30 人并发压测。 |
| `main` | 正式（production） | 待采购，2 vCPU / 4 GiB | 可开发触发、检查、镜像验证及目标校验。正式主机接入与首次上线待定。 |

> [!WARNING]
> 按 2026-12-09 的决定，两个环境都**不做数据库备份**。磁盘损坏、实例释放、误删数据或迁移写坏数据时，数据无法恢复。因此迁移只允许增加兼容结构（新表、新列、新索引），不在发布中删除或改写已有数据；需要破坏性迁移时，先单独决定恢复手段再发布。

## 首次接入

1. **准备分支。** 2026-12-07 核对远端时，完整应用在 `setup`，`main` 尚无 `backend/`，`uat` 尚未创建。从 `main` 建立 `uat`，将完整应用和工作流通过 PR 合入 `uat`，作为首次测试发布；需要上线的变更另行通过 PR 合入 `main`。保护两个目标分支，禁止直接推送，因为 GitHub 的 `push` 事件也会响应直接提交。[GitHub 分支触发规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#push)
2. **补齐交付文件。**
   - **前端 `Dockerfile`**：构建环境改为 Node 24 LTS、`pnpm@9.15.9`，开启 Umi `hash: true`，构建后对 `.js`、`.css`、`.svg` 生成 `gzip -9` 预压缩文件，运行镜像改为 `nginx:stable-alpine-slim`。根 `.dockerignore` 排除 `backend/`、`docs/`、`tests/`。[前端 Dockerfile](../Dockerfile) · [构建产物与体积方案](构建产物体积优化方案.md)
   - **后端 `backend/Dockerfile`**：基于固定 digest 的 `python:3.14-slim`，先按 `backend/uv.lock` 安装非开发依赖，再复制 `app/`、`migrations/` 和 `alembic.ini`，以非 root 用户运行单个 worker：`uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log`。[后端技术基线](backend-architecture.md)
   - **`compose.yaml`**：编排 `frontend`、`backend`、`db` 三个常驻服务和一个按需运行的 `migrate` profile 服务（`mem_limit: 192m`，复用后端镜像），只有 Nginx 对外开放端口并经内部网络访问 `backend:8000`。容器内存上限、PostgreSQL 参数与 `ARGON2_CONCURRENCY`（UAT 为 `2`，正式为 `4`）按服务器档位从环境文件读取，取值见[构建产物与体积方案](构建产物体积优化方案.md#镜像下载量与容器内存)。`db` 必须配置 `pg_isready` 健康检查（供 `--wait` 真正等到首次初始化完成）并设 `oom_score_adj: -500`（注：该值只影响整机 OOM 选杀顺序，不能防止数据库超出自身 cgroup `mem_limit`）。`backend` 的健康检查请求 `http://127.0.0.1:8000/admin-api/healthz`——**前置依赖 [项目优化计划](项目优化计划.md) 第 8 项交付该接口**。
   - **静态文件目录**：Nginx 从命名卷 `static` 读取页面，不直接使用镜像内的 `dist/`，以便保留旧版本的哈希文件（见「正常发布」第 3 步）。
   - 另新增主机脚本 `deploy.sh`、工作流 `.github/workflows/release.yml`，以及 CI 中检查前端体积的脚本 `scripts/check-bundle.mjs`（读取 `dist/index.html` 和 Umi 预加载清单，计算各路由首屏 JS 的 gzip-6 大小）。
3. **接入 UAT。** 核对上海 ECS 的实例 ID、CPU 架构、Docker Compose、云助手和入口端口占用。UAT 只有 2 GiB 内存，开启 2 GiB Swap（`vm.swappiness=10`）；正式环境 4 GiB 不依赖 Swap。在主机安装 Compose 和部署脚本，预建调用脚本的云助手命令。Compose 项目名按环境固定为 `jumoon-uat` 或 `jumoon-production`。为测试域名配置 HTTPS，`APP_ORIGIN` 与浏览器实际访问的源一致。`nginx.conf` 中写死的 `jumoon.us` 和证书路径改为按环境注入，证书只读挂载。443 端口的缓存与转发规则：
   - 开启 `http2 on; gzip_static on; gzip_vary on;`。
   - `index.html` 返回 `Cache-Control: no-cache`；所有静态后缀（`.js`、`.css`、`.webp`、`.png`、`.svg`、`.woff2`）统一配置 `try_files $uri =404;`（确保无哈希缺失路径如 `/umi.missing.js` 也返回 404）；其中带内容哈希的文件设置 `Cache-Control: public, max-age=31536000, immutable`，固定名 `/favicon.png` 设 `max-age=86400`。
   - `/admin-api/` 设置 `client_max_body_size 28m; proxy_request_buffering off; proxy_read_timeout 120s;`，容纳 25 MiB 附件和 15 MiB 工作簿。
   - 80 端口只保留证书校验和跳转，明文 API 返回 403。

   公网接入上海 ECS 前核对域名备案。[Nginx 配置](../nginx.conf) · [ECS 安装 Compose](https://help.aliyun.com/zh/ecs/user-guide/install-and-use-docker) · [域名备案核验](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/prepare-and-check-the-domain-name)
4. **按环境配置身份和数据。** 工作流显式映射 `uat → UAT_*`、`main → PROD_*`。两套配置分别提供目标架构、HTTPS 域名、镜像仓库、服务器档位和发布身份；阿里云目标另需地域、实例 ID 和命令 ID，例如 UAT 使用 `UAT_INSTANCE_ID`、`UAT_COMMAND_ID`。UAT 的 OIDC 角色只信任本仓库的 `uat` 分支，只能调用测试实例上的指定命令并查询结果，主机使用只读镜像拉取身份。正式目标确认后单独授权 `main`。数据库连接串、账号、证书以及当前和上一版的发布记录按环境保存。PostgreSQL 18 的命名卷挂载到 `/var/lib/postgresql`，应用与迁移使用不同数据库账号。[GitHub OIDC 分支条件](https://docs.github.com/en/actions/reference/security/oidc) · [阿里云 OIDC Action](https://github.com/aliyun/configure-aliyun-credentials-action) · [PostgreSQL 镜像](https://hub.docker.com/_/postgres)

## 正常发布

1. **触发和选目标。** PR 运行无发布权限的检查，同一 PR 的新提交取消旧运行。合并后的 `push.branches: [uat, main]` 才进入发布路径，分支按固定映射选择环境。发布作业在申请凭证前校验本环境全部必填项，缺配置即失败。正式目标缺失或指向 UAT 实例时，`main` 的部署作业报错并说明原因，不调用任何主机。两个环境各用一个并发组，`cancel-in-progress: false`，调用主机前核对提交仍是该分支最新版本。[Actions 工作流语法](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
2. **构建并验证镜像。** GitHub 托管 runner 并行检查前后端，使用 `pnpm`、`uv` 缓存和 Buildx 的 GitHub Actions 缓存（`type=gha`）。
   - **前端**：按锁文件安装，执行 `pnpm run setup`、`pnpm test`、`pnpm exec tsc --noEmit`，在镜像构建中执行一次 `pnpm build`。**在对应构建阶段内或从候选前端镜像导出 `dist/` 后**执行 `scripts/check-bundle.mjs`（避免读到 runner 空目录），检查看板（`/analytics`）和项目目录（`/campaigns`）首屏 JS ≤ 800 KiB（gzip-6，注明是否含 `/` 重定向入口资源），且 `dist/` 中 JS/CSS 文件名均带哈希并含 `.gz` 预压缩文件；`/login` 运行时无付款页与图表预取请求通过无头浏览器冷开至网络空闲验证（仅查静态清单会漏掉运行时预取）。[前端性能基线](frontend-performance.md)
   - **后端**：按锁文件安装，在临时 PostgreSQL 18 上验证空库迁移和从上一发布版本升级，再运行 pytest。
   - **镜像**：按目标架构构建，以提交 SHA 标记并推送到同地域 ACR（UAT 使用上海可拉取的私有仓库；正式环境若用 ACR，使用企业版），再按两个 digest 拉回，在隔离环境验证迁移、`/admin-api/healthz`、登录、一次受保护读取，以及缺失的静态文件返回 404。[ACR 版本差异](https://help.aliyun.com/zh/acr/product-overview/differences-between-personal-edition-instances-and-enterprise-edition-instances)
3. **部署到对应主机。** 工作流用云助手 `InvokeCommand` 把提交 SHA 和两个 digest 传给目标 ECS 上的 `deploy.sh`：
   - **加锁、预检与启动数据库**：用 `flock` 锁定本环境，校验参数；可用磁盘低于 3 GiB 时先清理无引用的旧镜像，仍不足则停止（生产与 UAT 另按业务附件和 WAL 增长定期巡检数据盘余量）。按 digest 拉取前后端镜像，先执行 `docker compose up -d --wait db`，依赖 `db` 的 `pg_isready` 健康检查确认首次初始化完成且可接受连接。
   - **在线迁移与切换后端（不做迁移停机策略）**：UAT 与正式分属不同主机；首次安装时没有旧后端，直接执行 `docker compose --profile migrate run --rm migrate alembic upgrade head`（通过 `compose.yaml` 中迁移服务的 `mem_limit: 192m` 控峰），以迁移账号升级并核对目标 revision，确保新表与序列对应用账号具备读写权限（通过 `ALTER DEFAULT PRIVILEGES` 或迁移显式授权）。**第二次及后续升级发布**时，一次性迁移容器会短暂与运行中的旧后端并存（需在 UAT 2 GiB 主机做带业务负载的第二次发布演练，并在迁移运行期间采集整机内存与 Swap 峰值），迁移容器退出后再执行 `docker compose up -d --wait --wait-timeout 120 backend` 等待 `/admin-api/healthz` 就绪。新库首次初始化唯一超管因 `create_employee.py` 使用交互式 `getpass()`，由管理员首次接入时在终端手工执行，不放入无人值守云助手脚本。[云助手命令及参数](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-invokecommand) · [Compose 启动与等待](https://docs.docker.com/reference/cli/docker/compose/up/) · [初始化员工](../backend/README.md)
   - **同步静态文件并重建前端容器**：从目标前端镜像向命名卷 `static` 增量同步带哈希文件（含 `.gz`）与 `favicon.png` 等固定名文件——每个新文件**先写入临时名并校验后再原子 `mv`**（防止复制中断后残留半截文件且被「已有文件不覆盖」跳过），再以临时文件原子替换 `index.html`，最后**按目标前端镜像 digest 显式重建 `frontend` 容器**（`docker compose up -d --force-recreate frontend`），确保运行容器的镜像摘要与镜像内更新的 Nginx 配置同时生效。部署脚本为每个版本记录一份文件清单，卷中保留最近 5 个版本清单引用的哈希文件，其余删除。注：建议在首次上线前一次性完成 `multipart` 与分块表改造，避免上线后出现旧标签页发 JSON 到新后端的协议切口。
4. **判定结果与全路径回退。** 云助手按 `InvokeId` 查询执行结果。脚本从本环境核对：两个运行中容器对应的远端平台 manifest digest 与目标一致（区分平台 manifest digest 与本地镜像 ID）；数据库当前 Alembic revision 匹配目标版本；`/admin-api/healthz` 返回 200；用实际应用账号（或只读验权探针）确认新表可正常读写，匿名访问 `/admin-api/system/auth/get-permission-info` 返回 401 JSON；`/login` 返回 200 与 `Cache-Control: no-cache`；抽查带哈希 JS 返回 200、`Content-Encoding: gzip` 与 `immutable`；无哈希缺失路径 `/umi.missing.js` 返回 404；80 端口访问 `/admin-api/` 返回 403。全部通过后原子登记成功版本（记录 Git SHA、前后端 digest、Alembic revision、`compose.yaml` 与 `deploy.sh` 版本），并删除早于当前版和上一版的旧镜像。迁移失败时停止切换，原服务继续运行。**覆盖 `backend --wait` 失败、静态文件复制中断与 `frontend` 重建失败三个回退入口**：若库结构与上一版兼容，从上一版前端镜像回填 `index.html` 与固定名文件（同时在 5 版清单内保留刚撤回版本已打开页面所需的分块），并用上一对镜像 digest 显式重建 `backend` 和 `frontend` 容器后从 HTTPS 入口复测；首次上线失败则关闭候选入口并保留数据卷。[云助手执行结果](https://help.aliyun.com/en/ecs/developer-reference/api-ecs-2014-05-26-describeinvocationresults)

## 实施就绪复核

**可以立即开发公共流程和 UAT 发布。** 仓库已有前端 Dockerfile、Nginx 配置、FastAPI、迁移和测试。上述工作流、后端镜像、`compose.yaml`、`deploy.sh` 和 `scripts/check-bundle.mjs` 尚待实现，上云联调和发布验收均待执行。

| 验收场景 | 通过条件 |
| --- | --- |
| PR 或普通开发分支更新 | 不调用任一服务器，PR 检查（测试、类型检查、迁移、前端体积）可独立完成。 |
| 合并到 `uat` | 只有上海 UAT ECS 收到部署命令。验证首次安装与第二次升级发布（含带旧哈希和业务负载的重叠窗口）；验证测试域名登录、刷新后会话恢复、受保护业务读取、25 MiB 附件上传下载（含边下载边替换与跨清理时间点校验），并分别对比普通回访、刷新和强制刷新。核对两个运行容器 digest 与 Alembic revision；全程连续采样、`memory.peak`、`memory.events`、Swap 与 30 账号压测均达标后再确认容量结论。 |
| 合并到 `main` | 正式目标未配置时明确报错，两个环境均无部署调用。接入完成后只更新正式服务器，UAT 版本保持原值。 |
| 同时发布、迁移失败或回退 | 两个环境可独立执行，同一环境串行。迁移失败不切应用，回退使用本环境的上一版。发布和回滚前各保留一个旧标签页，打开此前未加载的付款详情，对应版本的分块仍能加载，缺失的 JS、CSS 返回 404。[发布前检查](项目优化计划.md) |

**接入前待确认。** UAT 首次实机发布需要落实测试域名与证书、服务器架构、ACR 推拉权限和云助手授权。正式部署还需采购 2 vCPU / 4 GiB 主机，并确认网络和权限信息。这些是上线条件，公共部分和 UAT 脚本可以先行开发。
