# JUMOON 测试与正式自动发布方案

**合并到 `uat` 发布到测试环境，合并到 `main` 发布到正式环境。** UAT 首次接入前只构建和检查，完成主机验收后设置 `UAT_RELEASE_ENABLED=true` 开启自动发布。GitHub Actions 构建和检查镜像，ECS 拉取已验证的镜像 digest 并运行。

| 合并目标 | 发布环境 | 服务器 | 当前可实施范围 |
| --- | --- | --- | --- |
| `uat` | https://uat.zimage.store | 现有上海 ECS，与 ZImage 共机，2 vCPU，实测约 1,608 MiB 内存 | 按 3–5 人同时操作试运行，实测后调整。 |
| `main` | 正式（production） | 待采购，2 vCPU / 4 GiB | 可开发触发、检查、镜像验证及目标校验。正式主机接入与首次上线待定。 |

> [!WARNING]
> 按 2026-12-09 的决定，两个环境都**不做数据库备份**。磁盘损坏、实例释放、误删数据或迁移写坏数据时，数据无法恢复。因此迁移只允许增加兼容结构（新表、新列、新索引），不在发布中删除或改写已有数据；需要破坏性迁移时，先单独决定恢复手段再发布。

## 首次接入

1. **准备分支。** 2026-12-07 核对远端时，完整应用在 `setup`，`main` 尚无 `backend/`，`uat` 尚未创建。从 `main` 建立 `uat`，将完整应用和工作流通过 PR 合入 `uat`，作为首次测试发布；需要上线的变更另行通过 PR 合入 `main`。保护两个目标分支，禁止直接推送，因为 GitHub 的 `push` 事件也会响应直接提交。[GitHub 分支触发规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#push)
2. **补齐交付文件。**
   - **前端 `Dockerfile`**：构建环境改为 Node 24 LTS、`pnpm@9.15.9`，开启 Umi `hash: true`，构建后对 `.js`、`.css`、`.svg` 生成 `gzip -9` 预压缩文件，运行镜像改为 `nginx:stable-alpine-slim`。根 `.dockerignore` 排除 `backend/`、`docs/`、`tests/`。[前端 Dockerfile](../Dockerfile) · [构建产物与体积方案](构建产物体积优化方案.md)
   - **后端 `backend/Dockerfile`**：基于固定 digest 的 `python:3.14-slim`，先按 `backend/uv.lock` 安装非开发依赖，再复制 `app/`、`migrations/` 和 `alembic.ini`，以非 root 用户运行单个 worker：`uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log`。[后端技术基线](backend-architecture.md)
   - **Compose**：基础文件定义前端、后端、PostgreSQL 18 以及按需迁移容器。UAT 叠加 [共机覆盖文件](../compose.uat.yaml)，替换端口映射并限制内存、CPU 和容器 Swap。正式环境使用基础文件和正式环境变量。数据库以 `pg_isready` 判定启动完成，后端以 `/admin-api/healthz` 判定就绪。
   - **静态文件目录**：Nginx 从命名卷 `static` 读取页面，不直接使用镜像内的 `dist/`，以便保留旧版本的哈希文件（见「正常发布」第 3 步）。
   - 另新增主机脚本 `deploy.sh`、工作流 `.github/workflows/release.yml`，以及 CI 中检查前端体积的脚本 `scripts/check-bundle.mjs`（读取 `dist/index.html` 和 Umi 预加载清单，计算各路由首屏 JS 的 gzip-6 大小）。
3. **接入 UAT。** 先按 [UAT 共机部署与验收](uat-shared-deployment.md) 准备域名、证书、Nginx、Docker 和云助手命令。现有 Nginx 继续接收 80 和 443 流量，UAT 使用独立域名转发到本机容器。前端容器负责缓存和 API 转发：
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
   - **加锁、预检与启动数据库**：用 `flock` 串行发布并按 digest 拉取镜像。UAT 在可用磁盘低于 3 GiB 或低于相应内存门槛时中止，由管理员检查占用。数据库启动后由 `pg_isready` 验证。
   - **迁移与恢复入口**：共机 UAT 先暂停本项目的前后端，待 192 MiB 迁移容器结束并核对数据库版本后再恢复。正式环境按兼容迁移流程运行。首次启动后由管理员手工初始化超管。[共机发布顺序与回退](uat-shared-deployment.md) · [初始化员工](../backend/README.md)
   - **同步静态文件并重建前端容器**：从目标前端镜像向命名卷 `static` 增量同步带哈希文件（含 `.gz`）与 `favicon.png` 等固定名文件——每个新文件**先写入临时名并校验后再原子 `mv`**（防止复制中断后残留半截文件且被「已有文件不覆盖」跳过），再以临时文件原子替换 `index.html`，最后**按目标前端镜像 digest 显式重建 `frontend` 容器**（`docker compose up -d --force-recreate frontend`），确保运行容器的镜像摘要与镜像内更新的 Nginx 配置同时生效。部署脚本为每个版本记录一份文件清单，卷中保留最近 5 个版本清单引用的哈希文件，其余删除。注：建议在首次上线前一次性完成 `multipart` 与分块表改造，避免上线后出现旧标签页发 JSON 到新后端的协议切口。
4. **判定结果与全路径回退。** 云助手按 `InvokeId` 查询执行结果。脚本从本环境核对：两个运行中容器对应的远端平台 manifest digest 与目标一致（区分平台 manifest digest 与本地镜像 ID）；数据库当前 Alembic revision 匹配目标版本；`/admin-api/healthz` 返回 200；用实际应用账号（或只读验权探针）确认新表可正常读写，匿名访问 `/admin-api/system/auth/get-permission-info` 返回 401 JSON；`/login` 返回 200 与 `Cache-Control: no-cache`；抽查带哈希 JS 返回 200、`Content-Encoding: gzip` 与 `immutable`；无哈希缺失路径 `/umi.missing.js` 返回 404；80 端口访问 `/admin-api/` 返回 403。全部通过后原子登记成功版本（记录 Git SHA、前后端 digest、Alembic revision、`compose.yaml` 与 `deploy.sh` 版本），并删除早于当前版和上一版的旧镜像。UAT 迁移失败时尝试恢复兼容的上一版；首次发布失败或检测到现有业务受影响时停止 UAT 容器，保留数据卷。**覆盖 `backend --wait` 失败、静态文件复制中断与 `frontend` 重建失败三个回退入口**：若库结构与上一版兼容，从上一版前端镜像回填 `index.html` 与固定名文件（同时在 5 版清单内保留刚撤回版本已打开页面所需的分块），并用上一对镜像 digest 显式重建 `backend` 和 `frontend` 容器后从 HTTPS 入口复测；首次上线失败则关闭候选入口并保留数据卷。[云助手执行结果](https://help.aliyun.com/en/ecs/developer-reference/api-ecs-2014-05-26-describeinvocationresults)

## 实施就绪复核

共机部署文件和工作流已准备。主机接入、HTTPS、首发、第二次升级和实机容量均需验收。

| 验收场景 | 通过条件 |
| --- | --- |
| PR 或普通开发分支更新 | 不调用任一服务器，PR 检查（测试、类型检查、迁移、前端体积）可独立完成。 |
| 合并到 `uat` | 发布开关关闭时只构建和检查。开启后只调用上海 UAT ECS，验证首次发布和一次升级，按 3、5、8 人逐档压测并同步检查 ZImage。[共机验收](uat-shared-deployment.md) |
| 合并到 `main` | 正式目标未配置时明确报错，两个环境均无部署调用。接入完成后只更新正式服务器，UAT 版本保持原值。 |
| 同时发布、迁移失败或回退 | 两个环境可独立执行，同一环境串行。迁移失败不切应用，回退使用本环境的上一版。发布和回滚前各保留一个旧标签页，打开此前未加载的付款详情，对应版本的分块仍能加载，缺失的 JS、CSS 返回 404。[发布前检查](项目优化计划.md) |

**接入前待确认。** UAT 核实域名解析和证书、可用内存、ACR 只读拉取及云助手脚本；正式环境独立完成主机和权限配置。
