# UAT 共机部署与验收

`uat.zimage.store` 使用现有上海 ECS 的 Nginx。宿主 Nginx 收到 HTTPS 后转发到本机 `127.0.0.1:18443`，再由 UAT 前端容器处理静态资源和 `/admin-api/`。后端和 PostgreSQL 只走 Compose 网络。所有容器运行在 ECS，开发机可离线。

## 首次接入

1. **核对基础环境。** 实测 2 核、约 822 MiB 可用内存、1 GiB Swap 和约 26 GiB 可用系统盘。安装 Docker Engine 28+、Compose 2.24.4+、`jq` 和 `curl` 后重新采样，首发前至少可用 720 MiB、磁盘至少可用 3 GiB，并确认 `127.0.0.1:18443` 未被使用。启动 Docker 前后分别检查现有 ZImage HTTPS 页面和本机 `http://127.0.0.1:3100/api/health/ready`。
2. **配置域名和证书。** DNS 将 UAT 子域名指向 ECS，证书 SAN 须覆盖 `uat.zimage.store`。没有证书时用 DNS 验证签发，或先仅添加 UAT 的 80 端口 ACME 校验站点再签发；不要让证书工具改写 ZImage 配置。将专用证书放到 [UAT 站点配置](../ops/nginx/uat.zimage.store.conf) 指定路径，或同步调整站点与 UAT 环境文件。只把该文件加入当前宿主 Nginx 的 `http` 配置目录，先用 `nginx -T` 核对同域名没有其他站点，再用 `nginx -t` 验证后平滑重载。用 `curl --resolve uat.zimage.store:443:127.0.0.1 https://uat.zimage.store/__jumoon_uat_vhost` 确认为 `jumoon-uat`，并复测 ZImage。证书续签后平滑重载宿主和 UAT 前端 Nginx。
3. **准备独立运行身份。** 用 [环境模板](../.env.uat.example) 生成仅 root 可读的 `.env.uat`，填入独立测试库密码、应用和迁移账号，不提交实值。安装 [基础编排](../compose.yaml)、[UAT 覆盖](../compose.uat.yaml) 和 [发布脚本](../deploy.sh) 到同一目录（示例 `/opt/jumoon`）。先创建 PostgreSQL 应用和迁移角色，授予应用角色 schema 使用权限和迁移角色未来创建的表、序列权限。采用测试数据。ECS 使用只读 ACR 身份拉取镜像。
4. **核对云助手实际执行内容。** UAT 命令在上述工作目录运行固定版本的脚本，传入工作流给出的 SHA、前后端 digest 和数据库 revision。入口为 `bash deploy.sh --uat-shared --env-file .env.uat --sha <sha> --frontend-image <digest> --backend-image <digest> --alembic-revision <revision>`。确认 `UAT_COMMAND_ID` 指向这条命令，`UAT_DOMAIN=uat.zimage.store`、`UAT_REGION=cn-shanghai`、`UAT_PLATFORM=linux/amd64`，且 OIDC 与 ACR 权限可用。先完成主机验收，再将 GitHub 仓库变量 `UAT_RELEASE_ENABLED` 设为 `true`。开关默认关闭，合并只触发 CI。启用后重跑该分支最新一次推送的工作流或等待下一次合并。

## 资源、发布与回退

| 容器 | 内存上限 | CPU 上限 |
| --- | ---: | ---: |
| 前端 | 48 MiB | 0.15 核 |
| FastAPI，1 worker、1 路密码哈希 | 288 MiB | 0.65 核 |
| PostgreSQL，64 MB 共享缓冲、20 个连接 | 256 MiB | 0.45 核 |
| 迁移，仅发布窗口 | 192 MiB | 0.40 核 |

常驻容器合计 592 MiB，容器不使用 Swap，保留现有主机 1 GiB Swap。发布脚本先拉取镜像，再暂停 UAT 前后端；数据库单独就绪后至少留 464 MiB 可用内存，再运行迁移。迁移检查结束后恢复前后端，通过 HTTPS、数据库 revision、镜像和 ZImage 健康检查后登记成功。上线后留至少 128 MiB 可用内存。入口将大附件和工作簿操作合计限制为一次一项，多余请求返回 429。

首发失败保留数据库卷并停止 UAT。升级失败且数据库仍兼容时，恢复上一版镜像与首页文件。若 ZImage 异常或内存持续低于 128 MiB，先停止加压，再通过 UAT 项目执行 `docker compose --env-file .env.uat -f compose.yaml -f compose.uat.yaml stop frontend backend db`（提供当前镜像变量），复测 ZImage。若需撤销入口，只撤下 UAT 站点，运行 `nginx -t` 后重载。现有 ZImage 站点配置不参与 UAT 发布和回退。

## 容量验收

首批开放 10 个账号，按 3–5 人同时操作组织，预计可供 10–15 人分时使用。按 3、5、8 人各持续测试 10 分钟，覆盖同时登录、查询、写入、25 MiB 附件、5,000 行工作簿和一次升级。持续采集主机可用内存、Swap 活动、cgroup 内存峰值与 OOM、容器重启、请求 p95 和 429。通过标准为内存至少 128 MiB、无持续换页、无 OOM 或重启、ZImage 持续可用且 p95 相比基线不增加超过 20%。5 人档通过才开放首批，8 人档通过后再放到 8 人。容量为待验证估算。
