# JUMOON · MVP 首轮差异表

2026-12-03，仓库 `setup` 分支，基准提交 `8185e2d`。本轮完成设计与现状核对，供需求确认和切片排序使用。下表的验收条件均为待验证行为。

## 设计范围

在 Edge 打开 [JUMOON · MVP](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=263-2)，逐区展开图层，核对 **6 个分区、51 张画板**。下表按员工完成一件事的顺序列出全部画板链接。财务分区另有三个角色分组容器，不计作画板。视觉基准为桌面 1440 × 900。逐像素对照留到对应切片。

| 分区 | 画板数 | 核对范围 |
| --- | ---: | --- |
| 设计规范 | 4 | 视觉、导航、组件、交互验收 |
| 角色权限 | 2 | 岗位操作矩阵、系统角色和数据范围 |
| 账户 | 3 | 登录、首次改密、404 |
| 项目管理 | 4 | 项目列表、创建、成功、侧栏收起 |
| 财务 | 27 | 运营 7 张、财务 19 张、老板与管理员 1 张 |
| 系统管理 | 11 | 用户 5 张、角色 4 张、操作日志 2 张 |

## 员工进入后台

| 设计节点 | 现有入口 | 可复用部分 | 差异 | 验收条件 |
| --- | --- | --- | --- | --- |
| [账户 · 登录 267:447](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=267-447)、[修改密码 267:473](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=267-473) | `/login` → `/change-password` → 当前默认 `/home`，账号菜单可退出 | Login、ChangePassword、LanguageSwitcher、useAuth，authService 已声明登录、权限、续期、改密、退出 | 设计邮箱初始为空，现页预填管理员邮箱。前端持久化双令牌，应用启动依赖本地 access token，退出请求失败仍清理本地状态。仓库缺真实认证服务。 | 启用员工用工作邮箱登录；首次改密前仅能改密或退出。空值、错误凭据、停用、临时限制有相应反馈。改密后旧密码失效，新密码可用。 |
| [MVP 操作矩阵 278:2827](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=278-2827)、[系统与数据范围 278:2953](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=278-2953)、[布局导航 288:4895](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-4895) | 登录后的侧栏与员工菜单 | app.tsx、buildAccessMap、权限按钮与菜单树 | 首页与原型路径可被额外保留；本地演示角色还会二次裁剪真实菜单。设计有老板 executive，手册 §6.6 有实习生 intern。设计中老板和管理员均可操作全部八项，数据范围可配置；超管有全部数据。已确认 MVP 采用 Figma 的七个预置角色（含老板 executive）。员工的实际授权决定菜单，多个启用角色的数据范围按并集取数。 | **已确认**：普通登录和首次改密成功后进入菜单顺序中首个已上线且已授权的页面。零入口显示「暂无可访问功能」，仍可退出。不同员工能看到各自菜单，手输地址也受限；权限加载失败可重试，不能显示为零权限。 |
| [账户 · 404 267:504](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=267-504) | 未匹配的路径 → 404 → 当前固定返回 `/home` | 404、现有导航与登录保护 | 设计按钮为「返回首页」，原型工作台没有对应 MVP 画板。建议沿用已确认的员工默认落点。 | 登录员工从不存在的地址返回可访问入口；未登录仍需登录；无权限与地址不存在有各自反馈。 |
| [视觉基础 267:3](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=267-3)、[通用组件 267:144](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=267-144)、[交互验收 267:221](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=267-221) | 各路由的侧栏、列表、弹窗和表单 | Ant Design、QueryProTable、Permission、StatusTag | 设计侧栏展开 216 px、收起 72 px，表头及分页固定，表体滚动；系统列表现有表格工具及字段与稿有差异。此项随对应业务切片验收。 | 1440 × 900 同尺寸对照；切换侧栏宽度仍在原页，收起后能识别入口；弹层关闭后焦点回发起处。列表分别展示加载中、无结果、请求失败及重试；金额带币种，状态有文字。 |

## 管理员为员工开通账号

| 设计节点 | 现有入口 | 可复用部分 | 差异 | 验收条件 |
| --- | --- | --- | --- | --- |
| [系统 · 用户管理 288:3099](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-3099) → [新建用户 288:3242](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-3242) | 系统管理 → 用户管理 `/system/user` → 新建 | UserFormModal、userService 的 page/create/get/update、部门树与角色选项、成功后关闭并 reload | 设计为双列表单，列表按角色筛选、邮箱/昵称同列；代码筛选邮箱/昵称/状态，单列表单多一个手册 §5.4 允许的选填部门。IAM 页面走接口，业务 Mock 不提供账号持久化。 | 有创建权的管理员填写唯一邮箱、初始密码（至少 6 位）、昵称，选角色与状态后保存；关窗后用该邮箱查询，恰有一条，刷新仍在。取消不新增；重邮箱保留填写内容并提示。仅查询的员工可看列表，不能新建。 |
| [重置密码 288:3432](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-3432)、[删除用户 298:1529](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-1529) → [用户已删除 298:3907](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-3907) | 用户列表行 → 重置密码 / 删除 | userService.updatePassword、remove、二次确认、列表刷新 | 手册要求重置后原会话失效、删除为逻辑删除；现有前端成功提示不能验证上述结果。设计示例首行没有删除操作，保护对象规则需在用户切片核对。 | 管理员确认重置后，原有会话失效，员工用新密码重新登录；取消删除后记录仍在，确认删除后查询不到且不能再登录。 |
| [角色管理 288:3597](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-3597) → [新建角色 288:3741](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-3741)；[删除角色 298:1694](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-1694) → [角色已删除 298:4046](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-4046) | 系统管理 → 角色管理 `/system/role` | RoleFormModal、roleService、permissionService、菜单与部门树 | 界面和契约已有；真实授权、多角色并集和引用检查待联调。设计有指定部门字段，依赖真实部门选项；MVP 画布未单列部门或菜单维护页。 | 保存后可回查角色。员工重新获取权限后只见获授菜单和范围内的数据；停用角色不再授予权限。无依赖的可删角色经确认后消失，取消后保留。 |
| [操作日志 288:4581](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-4581) → [操作日志详情 288:4720](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-4720) | 系统管理 → 操作日志 `/system/operate-log` → 详情 | operateLogService.page、时间筛选、行数据详情与变更展示 | 手册的导航只列用户、角色、菜单、部门，设计与路由均有日志。当前缺对应的持久化审计来源。 | 用真实管理员完成一次开通操作，有日志权限者按操作者查到同一次操作，打开详情能核对对象、结果、时间；无命中与查询失败分别显示。 |

## 从建项目到发起申请

| 设计节点 | 现有入口 | 可复用部分 | 差异 | 验收条件 |
| --- | --- | --- | --- | --- |
| [项目管理 288:2793](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-2793) → [新建项目 288:2871](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-2871) → [项目创建成功 288:2971](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-2971)；[侧栏收起 298:2620](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-2620) | 项目管理 `/campaigns` | 现有列表、编辑器入口和筛选交互 | 设计只要求项目名称，创建后用于付款和看板；现有 Campaign 区分草稿/发布，发布需结算月、市场、预算和人员等，写入本地 Mock。 | 获准员工从列表输入项目名创建，成功后可按名称找到，付款表单与财务看板均可选；空名称提示必填，取消不新增。收起侧栏保留列表与筛选。 |
| [我的申请 288:3](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-3) → [发起付款申请 288:128](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-128) | 财务管理 → 付款申请 `/finance/payment-requests` | Payments 的列表和 PaymentApplicationDrawer 的表单交互 | 设计按项目填写收款人、金额、币种、付款方式、收款资料，可附合作截图；现有表单必须选合作，币种沿用合作，浏览器按合作余额校验。技术基线也按合作控制额度。**付款切片前必须明确额度依据**，决定达人/合作是否为前置。 | 按设计候选场景：运营从自己的列表发起，选择可见项目，提交后本人列表出现一条待审核，财务待处理可查同一编号。金额或收款资料无效时保留表单且不产生记录；他人申请不可越权查看。 |
| [撤回付款申请 288:323](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-323) → [撤回后修改重提 288:471](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-471)；[已付款撤回拦截 288:666](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-666) | 我的申请 → 行操作；现有申请列表缺撤回重提链路 | 既有表单、状态标签、申请列表 | 当前状态模型有待审/通过/已付/驳回/补充，缺撤回态及重提历史。 | 本人撤回允许撤回的未付款单后，财务待办移除；修改重提后以原编号回到待办。已付款详情只读且隐藏撤回；旧页面上尝试撤回也不改变已付记录。 |

## 财务审核、登记与对账

| 设计节点 | 现有入口 | 可复用部分 | 差异 | 验收条件 |
| --- | --- | --- | --- | --- |
| [待处理 288:941](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-941)、[付款方式筛选 288:1308](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-1308)、[已付款 288:1068](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-1068)、[全部记录 288:1171](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-1171)、[管理员全部视图 288:2609](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-2609) | `/finance/payment-requests`、`/finance/approvals`、`/finance/payments` | 共用 Payments 与 paymentViews | 稿中是一个「付款管理」入口，按身份展示默认标签；代码为三项菜单，本地演示角色决定可见视图。 | 运营进「我的申请」，财务进「待处理」，老板/管理员能切换获授视图；按方式查询与重置有可见结果，仅有本人权限者看不到他人记录。 |
| [审核付款申请 288:1464](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-1464) → [填写退回原因 298:731](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-731) → [财务已退回 298:885](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-885) → [我的待补充申请 298:1027](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-1027) → [补充资料并重提 298:1152](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-1152) → [补充后待复审 302:488](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=302-488) → [补充后再次审核 298:1355](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-1355) | 财务审批、付款申请 | 审批列表、状态标签、申请抽屉 | 当前「通过/补充/驳回」直接修改 Mock 状态；缺原因、原单修改和处理历史。 | 财务查看收款资料后填写原因退回，运营看到原因，补充后原单回到财务待办；复审可核对两次资料和处理记录。别人不能替该员工修改。 |
| [登记付款 288:1621](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-1621) → [已付款详情 288:1783](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-1783) | 财务审批 → 已通过行 → 标记已付 | Payments 中的操作入口、已付列表 | 现为一次状态修改；设计须实际付款后登记完成时间，可附凭证。 | 财务确认登记后，该单退出待办，已付详情显示完成时间、登记资料；重复提交只产生一次付款结果。审批通过本身不计已付。 |
| [项目已付支出 288:850](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-850)、[导入后项目支出 302:2](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=302-2) | 看板 `/analytics` 的财务视图 | Analytics、现有图表渲染与延迟加载 | 原型从本地数据汇总，部分统计使用固定美元符号；设计按项目、币种统计已付支出，并可转到已付款明细。 | 同一项目同一币种的已付明细之和等于看板；切换币种不混加，跳转明细保留筛选，零记录有明确空态。 |
| [Excel 上传 288:1945](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-1945) → [预览并校验 288:2108](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-2108) → [导入结果 288:2299](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-2299) → [导入后全部记录 298:3731](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=298-3731)、[导入后已付款 302:114](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=302-114) | 稿中入口在付款管理；当前财务页无对应导入流程 | 现有筛选、状态和列表展示 | 缺工作表预览、逐行校验、导入与幂等结果。历史已付行要保留原发起人和付款完成时间。 | 用稿中 6 行样例验证：新增待审核 1 行、历史已付 1 行，跳过重复 2 行、失败 2 行。逐行显示工作表、行号和原因；缺完成时间、项目不存在的行不入账。再导入不会增加支出。 |
| [财务看板 · 导出 Excel 288:2489](https://www.figma.com/design/wDSnjeE2cYlD98Tmq07hxx/jumoon?node-id=288-2489) | 看板 → 项目支出明细；操作矩阵另列付款数据导出权限 | 看板筛选与已付明细 | 当前页面缺 Excel 导出。画板弹窗显示项目、币种及已付款状态；操作矩阵区分运营本人导出和财务可导入导出。 | 财务先核对弹窗的筛选范围，导出文件的项目、币种、状态及金额和当前结果相符；空结果可识别，越权记录不出现在文件中。回导文件的字段与入口须随导入切片核实。 |

## 仓库证据与范围边界

- **员工认证与系统管理**已有前端契约。开发代理将 `/admin-api` 指向本机 8000 端口，Umi 配置关闭 Mock。认证服务已有 login、get-permission-info、refresh-token、change-password、logout。系统管理服务已有用户分页和写入、角色和权限分配、菜单/部门树、操作日志分页。仓库没有 `backend/` 或 PostgreSQL 迁移，手册中的“已上线”不足以证明本仓库可独立联调。[路由](../config/routes.ts) · [代理](../config/proxy.ts) · [IAM 服务](../src/domains/iam/services) · [后端技术基线](backend-architecture.md)
- **产品原型**在开发模式下另有「进入产品原型（Mock）」按钮。项目、达人、合作、付款由浏览器本地存储保存。项目详情、达人库、合作管理、AI 助手和 KPI 工作台在当前路由中存在，263:2 未给出对应的独立画板。部门、菜单维护则有手册和现有入口，但缺独立画板。以上入口不能仅凭存在就纳入本期交付；权限所需的菜单与部门数据仍然是依赖。[原型存储](../src/domains/product/mockStore.ts) · [付款表单](../src/pages/Payments/PaymentApplicationDrawer.tsx) · [产品手册](系统管理产品手册.md)
- **系统菜单的具体风险**：叠加 `filterMenusForPrototypeRole` 后，默认本地商务角色会隐藏系统管理，即使员工获授对应权限；同时原型路径可被保留。列表的权限标识沿用手册和代码的 `system:user:query`。[布局](../src/app.tsx) · [菜单过滤](../src/domains/product/prototypeNavigation.ts) · [权限映射](../src/domains/iam/utils/accessFactory.ts)

## 建议第一片 S1 · 员工用真实身份进入后台

本片交付一个结果：员工用公司邮箱进入被授权的后台，在当前会话中继续工作或安全退出。先完成账号、会话和权限菜单，后续创建用户、发起申请及审批才有可验证的操作者。验收使用 PostgreSQL 18 的真实员工记录，准备正常、首次改密、停用和零可用菜单账号。使用同源 HTTPS，记录正常入口操作与对应的服务端结果。

1. **正常进入。** 正常员工登录后显示自己的身份，按已确认规则落地。用两种不同授权的账号验证菜单不同，本地原型角色不影响结果。已上线的授权目标可打开；无可用入口显示「暂无可访问功能」并保留退出。未上线的 Mock 写入页在生产菜单和直接路由均不可用。
2. **登录或权限读取失败。** 空邮箱、无效邮箱及空密码就地提示。错误密码、停用、临时限制按原因提示。权限加载失败给出可重试反馈，不显示上一个员工的菜单；无权读的受保护资源返回 403。
3. **首次改密。** 临时密码登录只能改密或退出。旧密码不符、新密码少于 6 位或确认不一致时留在表单；成功后进入正常落点，原受限会话失效。管理员重置或停用后的原会话同时失效，首片可用测试夹具触发相关变化，不依赖用户管理写页面先上线。
4. **恢复与退出。** 刷新和新开标签能恢复同一员工，两个标签并发续期仍能继续操作。退出本端后再打开受保护页需登录，旧会话请求返回 401；另一台独立登录的设备仍有效。退出服务异常不能显示已完成服务端撤销。
5. **验收证据。** 浏览器从登录页走完上述流程，登录和改密页按 1440 × 900 对照。记录 `pnpm test`、`pnpm build`、pytest、真实 PostgreSQL 和 HTTPS Cookie 的结果，以及访问令牌仅存内存、跨标签续期及旧会话撤销的检查。改公共布局时按性能基线比较受影响生产路由：首页、看板分别 ≤ 800 KiB（gzip-6），图表延迟时主操作可用；相同角色、数据、环境交错各测至少 5 次，报告提交、样本与首屏、主操作、图表交互中位数及差值。[性能基线](frontend-performance.md)

**后续口径更新。** 新建员工必须至少选择一个岗位，可以多选。菜单、操作及数据范围取启用岗位的并集。各岗位权限固定，唯一超管仅受控初始化，老板可多人。[现行员工需求](../requirements.md)

## 本轮进度

| 检查 | 本轮结果 |
| --- | --- |
| 设计 | Edge 核对了 51 个画板名称和子节点 ID，并查看登录、改密、导航与角色、用户列表与新建、项目创建、付款申请、登记、导入等关键画面。 |
| 本地 Mock | 从正常路由 `/login` 点击「进入产品原型（Mock）」，商务工作台显示 3 个项目。点击「新建 Campaign」先进入 `/campaigns` 列表，再点「创建 Campaign」打开含客户、预算等字段的表单，底部为「保存草稿」「发布并分配」。本次只打开表单。 |
| 既有单测 | `pnpm test` 共 9 个文件、68 项通过。 |
| 真实联调 | 仓库没有后端实现，本轮未执行真实账号登录、pytest 或 PostgreSQL 集成验证。 |
| 生产与性能 | 本轮仅新增本文档，未运行生产构建、产品页面同尺寸视觉验收或候选性能测量。相关验收随实现切片执行。 |

S1 待开发，本轮新增已实现 0 片、已验收 0 片。下一步将已确认的员工行为写入根目录 `requirements.md`，其他业务冲突按切片确认，再进入技术方案。
