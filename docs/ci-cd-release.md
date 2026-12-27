# JUMOON 上海 UAT 发布与回退

**日常只需把 `setup` 的 PR 合并到受保护的 `uat`。** 首次接入完成后，任意设备都可以通过 GitHub 合并。该次合并的 [Actions](https://github.com/zhYAO/jumoon/actions/workflows/uat.yml) 中 `UAT checks` 和 `Shanghai UAT` 均成功，即表示上海已验收。后者跳过表示仅验证，没有部署。无需在开发电脑上运行 Docker、保存云端凭证或启动常驻进程。

`Public HTTPS` 从 GitHub 单独核对 [UAT 版本](https://uat.zimage.store/admin-api/healthz)、[登录页](https://uat.zimage.store/login)和 [ZImage 健康状态](https://www.zimage.store/api/health/ready)，不使用云凭证。该作业使用 [Ubuntu 26.04](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2604-Readme.md) 的系统 Python 和 OpenSSL。构建和上海部署仍使用 Ubuntu 24.04。

验收时检查公网作业日志中的 Python、OpenSSL 版本和三条 `Verified`。若某个地址连续两次连接失败，作业会告警并在摘要中标记 `Unverified`。此时从实际使用网络复核对应地址，必要时仅重跑 `Public HTTPS`，无需重新部署。证书错误、异常 HTTP 响应、版本不符、登录页异常或共机不健康仍会标红。

| 事件 | [工作流](../.github/workflows/uat.yml) 的行为 |
| --- | --- |
| 推送至 `release/setup-uat`、向 `setup` 或 `uat` 提 PR | 在临时 Linux 机器检查开发启动、前后端、数据库升级和 HTTPS 业务。使用本机临时镜像仓库和独立卷。无云端调用 |
| 推送至 `uat`，发布开关关闭 | 运行相同检查。不会更新服务器 |
| 推送至 `uat`，发布开关开启 | 按合并 SHA 构建[单个应用镜像](../Dockerfile.uat)，推到上海 ACR，按摘要拉回并测试。通过 OIDC 调用指定云助手命令，按同一摘要切换。最后从外部核对 HTTPS、提交和共机健康 |
| 其他分支，包括 `main` | 本工作流不会推送镜像或部署。正式环境另行接入 |

本版 UAT 镜像要求数据库 0021，保留 `pnpm dev:all` 和现有附件格式。日常验收覆盖员工、权限、项目、付款、常用 Excel 与 **6 MiB** 附件。UAT 镜像固定 [glibc 大块内存分配阈值](https://sourceware.org/glibc/manual/latest/html_node/Memory-Allocation-Tunables.html)为 128 KiB，隔离测试会连续新增、下载并校验 9 份 6 MiB 附件，每 3 份重测登录，核实服务没有重启。25 MiB 经过 Base64 编码会超过当前 28 MiB 入口限制，另行验证。切换期间有短暂中断，旧标签页可能需要刷新。

登录高峰由 [Nginx 排队](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)，首个请求直接处理，最多再排 4 个，间隔约 1.5 秒放行。登录、改密、付款写入、附件和 Excel 共用[一次一个重请求的限制](https://nginx.org/en/docs/http/ngx_http_limit_conn_module.html)。队列已满或放行时仍有重请求在执行，会收到 429 和中文提示，请稍后重试。

## 首次接入

1. **先关闭发布。** 设仓库变量 `UAT_RELEASE_ENABLED=false`，核对在途任务与分支头。若旧 `uat` 含需移除的提交，先在单独获准的维护窗口按已确认的 `setup` 基线重建，复核分支差异。禁止把旧交付链合回。保护 `uat`，要求 PR、禁止直推、强推和删除。工作流的 `push` 包括直接提交，必须用分支规则限制。
2. **配置发布身份。** GitHub 用已有 ACR 凭证推拉指定仓库，镜像验证后按 [Docker Registry 授权流程](https://docs.docker.com/reference/api/registry/auth/) 为本次拉取申请目标仓库的 `pull` 令牌。主机不需要常驻镜像密码，也无需为拉取另开 RAM 控制台登录。真实授权与拉取在受保护的首发中核验，失败时保留原服务。
3. **核对主机与数据库。** 按下文完成安装、卷与角色核验、站点测试。若任一项失败，保持开关关闭。将交付代码通过 PR 合入 `setup`，再发 `setup → uat` 的首个 PR。确认 PR 上确实有 `UAT checks` 后，将其设为必需检查。
4. **值守首发。** 只有前述条件通过才将开关设为 `true` 并合并。记录实际 OIDC 换票、InvokeId、镜像摘要、容器与公网版本。首次缺少管理员时，在已核实的应用容器中交互运行 `python -m app.create_employee '<邮箱>' '<昵称>' --admin` 并首次改密。使用两个设备验收，验证下一次合并与回退。同机 3 人、5 人各测 10 分钟，覆盖读写、附件和 Excel，同时观察 ZImage 延迟、内存、换页、OOM 与重启。隔离检查无法证明上海共机容量。

| 仓库设置 | 要求 |
| --- | --- |
| Variables | `UAT_REGION=cn-shanghai`、`UAT_PLATFORM=linux/amd64`、`UAT_DOMAIN=uat.zimage.store`、已核实的 `UAT_INSTANCE_ID` 和新 `UAT_APP_COMMAND_ID`。旧四参数 `UAT_COMMAND_ID` 不参与新流程 |
| Variables | `UAT_BACKEND_REPO` 为上海私有应用仓库完整路径，结尾为 `/jumoon-backend`，不带协议、标签或摘要。主机保存完全相同的值 |
| Secrets | `UAT_ACR_USERNAME` 和 `UAT_ACR_PASSWORD` 仅供已启用的 `uat` 推送作业登录私库、申请本次拉取权限 |
| Variables | `UAT_PULL_CERT` 为主机专用公开证书的 Base64 DER，只上传公钥证书 |
| Variables | `UAT_ROLE_ARN` 指向 `jumoon-uat-deploy`，`UAT_OIDC_PROVIDER_ARN` 指向同账号的 `github-actions-jumoon` |

预检要求 [GITHUB_REF_PROTECTED](https://docs.github.com/en/actions/reference/workflows-and-actions/variables) 为 `true`，具体保护规则仍需管理员核对。比对[仓库的不可变主体配置](https://api.github.com/repos/zhYAO/jumoon/actions/oidc/customization/sub)与 [GitHub 分支主体规则](https://docs.github.com/en/actions/reference/security/oidc#immutable-subject-claims)。RAM 仅信任发行者 `https://token.actions.githubusercontent.com`、受众 `sts.aliyuncs.com` 和精确主体 `repo:zhYAO@9971884/jumoon@1468214731:ref:refs/heads/uat`。仅部署作业申请令牌，不声明 GitHub Environment。保留指定实例与命令的调用和结果查询权限。

把 [command.sh](../ops/uat/command.sh) 原文保存为上海云助手 Shell 命令，使用 root、900 秒超时并开启[自定义参数](https://help.aliyun.com/zh/ecs/user-guide/use-custom-parameters-in-cloud-assistant-commands)。只允许 `sha` 和 `app_digest` 两个参数。同步修改命令 ID 与 RAM 授权。部署作业用 [CLI 环境凭证](https://help.aliyun.com/zh/cli/environment-variables) [调用一次](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-invokecommand)，按调用 ID 与实例[查询结果](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-describeinvocationresults)。

## 主机安装与更换配置

首次安装时在 UAT 目录使用 OpenSSL 3 生成独立加密证书。私钥留在主机，权限为 600，不复用 SSH 或网站证书。已安装的机器切勿覆盖密钥。下列命令最后一行只输出用于 `UAT_PULL_CERT` 的公开证书。

```bash
set -eu
umask 077
cd /opt/jumoon/uat
test ! -e pull.key
test ! -e pull.crt
openssl req -x509 -newkey rsa:3072 -noenc -keyout pull.key -out pull.crt \
  -subj /CN=jumoon-uat-pull -days 3650 -addext keyUsage=critical,keyEncipherment
openssl x509 -in pull.crt -outform DER | base64 -w0
```

固定命令的参数仍为 `sha` 与 `app_digest`。后者由摘要、点号和加密授权组成。[授权步骤](../scripts/uat/grant.py)先核对认证地址、仓库以及摘要，再用 CMS 和 AES-256-GCM 加密。主机只接受 15 分钟内与本次提交和镜像一致的授权，通过本机 Docker Engine 拉取。成功记录仅保留版本信息，回退使用已验收的本机镜像。授权过期请核对调用状态后重跑完整工作流。

从审核通过的同一提交取得 [主机文件](../ops/uat/)，与 Actions 摘要中列出的 SHA-256 对照。仅主机文件变化时重复安装。候选镜像会校验脚本、Compose、站点配置的联合摘要，主机文件未同步会拒绝切换。

| 路径 | 核对内容 |
| --- | --- |
| `/opt/jumoon/uat/` | root 所有、权限 700。安装 `release.py`、`compose.uat.yaml`。将单行仓库路径写入 `repository` |
| `/opt/jumoon/.env.uat` | root 所有、权限 600。包含 `POSTGRES_USER`、`POSTGRES_DB`、`POSTGRES_PASSWORD`、`PG_IMAGE`、`DATABASE_URL`、`MIGRATE_DATABASE_URL`。将 `PG_IMAGE` 固定为现有镜像对应的 `postgres:18@sha256:…`。应用镜像由脚本指定 |
| `/etc/nginx/conf.d/uat.zimage.store.conf` | 保留旧站点副本在加载目录外。核实证书、入口和 `127.0.0.1:18443`，只换 UAT 站点。执行 `nginx -t` 再平滑重载。验证 `/__jumoon_uat_vhost`、明文 API 403、ZImage 本机与公网健康。失败立即还原站点 |

- **只复用已核实的库。** 项目 `jumoon-uat` 的现有 `db` 容器须挂载外部卷 `jumoon-uat_pgdata` 到 `/var/lib/postgresql`，PGDATA 为其下的 `18/docker`。核实原始 PG 版本、镜像 ID、容器限制、库名与用户、实际数据、无其他挂载者。已有 0021 直接复用，0018、0019 或 0020 按下文单次升级。卷、版本或权限不明时停止。容器若需调整，单独安排维护，核实数据一致后再放行。脚本不会为缺失的数据库容器建库。
- **区分三个账号。** 两个 URL 使用 `postgresql+psycopg://用户:密码@db/库名` 格式，指向同一 UAT 库。独立的迁移用户可建表，独立的应用用户只使用 schema、读写业务表、使用序列并读取 `alembic_version`。核对已有对象授权及迁移用户的默认授权。只有亲自确认这是待初始化的空库后，才由 root 一次性创建 `/opt/jumoon/uat/approved-empty-db` 空文件。标记在迁移前消耗。已有数据只允许下文指定的升级，不自动降级。
- **共享资源。** 预留至少 3 GiB 磁盘和镜像解压空间。冷启动要求可用内存至少 720 MiB。升级停旧版前，可用内存加上旧应用能释放的独占匿名内存保守估计须达到 464 MiB。若无法测算，只计可用内存。仅数据库运行时、启动应用前均须实测可用内存至少 464 MiB。运行中至少 128 MiB。应用 320 MiB、数据库 256 MiB、迁移 192 MiB。迁移和应用分时运行。不得执行全局清理或删除 UAT 卷。

## 由 0018、0019 或 0020 单次升级至 0021

0021 为 `finance_import_match` 添加项目达人关联外键，保留已有项目和员工的匹配。0020 新增导入员工的名称匹配表。由 0018 升级时还会执行 0019，新增达人、项目关联及变更记录，并为付款申请增加收款人和两个合作日期字段。升级前核对迁移账号能够修改付款申请表和名称匹配表、创建表和索引、引用项目、项目达人及员工表。核对应用账号可读写新表及使用序列。在隔离库演练带数据迁移，核对历史付款、流水、附件及操作记录。

1. 先通过 PR 检查。按上文校验并安装同一提交的 `release.py`，保留原脚本。只在已批准升级的上海主机操作。
2. 合并至 uat 后，在发起云助手部署前，将完整的 40 位合并提交 SHA 单独一行写入 `/opt/jumoon/uat/approved-0021`（root，600）。不匹配时脚本在停服前退出。
3. 脚本核对原库对应的上一版镜像和候选镜像，停止旧应用，用同一候选摘要运行迁移，再验证数据库为 0021 并启动应用。成功后清除标记。后续 0021 版本间切换无需此标记。
4. 若升级失败且数据库仍为原版本，脚本尝试恢复旧应用。已升到 0021 后禁止切回旧版镜像。若首次启动失败，先查明失败原因，确认旧应用已停、库为 0021 且发布状态仍记录原版本，再用核准的 0021 镜像向前恢复。标记必须匹配重试的提交。重试不会再次迁移。

## 故障处理

1. **结果未知先查终态。** 看 Actions 日志和摘要，按 InvokeId 查云助手，核对运行容器摘要、`/admin-api/healthz` 的版本和 `/opt/jumoon/uat/versions.json`。外网检查失败时复核另一个网络。未确认终态前不重复调用。过期提交不重新部署。
2. **切换失败。** 预检未通过时保留原服务。切换后验收失败且库兼容时自动恢复上个已验收摘要，本次运行仍失败。首发没有旧版本时停止新应用并恢复数据库原启停状态。切换时共机告急优先停 UAT、保留卷、复测 ZImage。
3. **人工回退。** 确认无在途任务、当前与上一版镜像仍在、两个镜像记录的数据库版本一致且匹配现库。运行 `sudo /usr/bin/python3 -I /opt/jumoon/uat/release.py --rollback`，核对 HTTPS 登录、业务数据、版本和 ZImage。脚本持同一把锁，验收后原子交换 `versions.json` 的 `current` 与 `previous`。再次执行会切回另一版。若主机文件变更，先确认兼容，必要时恢复对应文件。保留两版镜像和配置。项目沿用不备份决定，镜像回退无法恢复数据库内容。

## 历史设计

<details>
<summary>保留正式环境的规划背景。以下早期双镜像设计已退出本版 UAT，不作为操作步骤。</summary>

### 原测试与正式自动发布方案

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

</details>
