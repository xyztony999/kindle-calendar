# PRD：天气预警接入（weather-alert：和风天气统一源 / 管理端凭据 / 天气预警积木与页眉最高级预警备注）

- 版本：v1.5（2027-01-02 JWT 密钥对管理：管理端可生成新密钥对并显示当前公钥；API KEY + JWT 双支持；历史：v1.4 双认证，v1.3 级别词色名，v1.2 D3 对齐标识符与 Gate 1 修复）
- 模块：weather-alert（新模块冷启动；D0 需求澄清结论见 §0）
- 架构锚点：BA/FL v2.2、AA v2.3（新增 S-01-08 天气预警拉取、D-06-08 和风凭据配置、C-01-08 天气预警展示；C-01-01 页眉备注置顶；C-08-03 系统积木 16→17；D-05-04 凭据不入备份；D-05-07 健康扩五源含预警与历史点阵）
- 数据源一手核实（和风天气开发文档 dev.qweather.com）：
  - 实时天气预警：`GET /weatheralert/v1/current/{latitude}/{longitude}`（路径坐标最多 2 位小数；查询参数 `lang`、`localTime` 默认 false=UTC；覆盖全球国家和地区生效中的官方预警）。
  - 鉴权：API Host（控制台「设置」查看，随机分配的专属子域，示例 `h2a9cf3mhs.xy.qweatherapi.com`，属 `qweatherapi.com`）+ API KEY（请求头 `X-QW-Api-Key` 或查询参数 `key`，两种鉴权方式不可混用；本设计用请求头）。
  - 响应：`metadata{tag, zeroResult, attributions}` + `alerts[]`，单条含 `id`、`senderName`（可空）、`issuedTime`、`messageType{code: alert/update/cancel, supersedes}`、`eventType{name, code}`、`urgency`、`severity`（unknown/minor/moderate/severe/extreme）、`certainty`、`icon`、`color{code: white/gray/green/blue/yellow/amber/orange/red/purple/black, red, green, blue, alpha}`、`effectiveTime`、`onsetTime`（可空）、`expireTime`、`headline`、`description`、`criteria`、`responseTypes`、`instruction`。
  - 语言：`lang` 支持 BCP 47（中文 `zh-hans`、英文 `en`）；官方说明有译文的内容按所选语言返回，人工撰写的正文可能保留原文、单条响应可能混合语言；未指定时按国家/地区官方语言→英语回退。
  - 预警生命周期（官方 Alert Guide）：API 不再返回、被其它预警更新、被其它预警取消或 `expireTime` 已到，即视为过期；时间字段无固定先后顺序。

## 0. D0 澄清结论

| 项 | 结论 |
|---|---|
| 需求类型 | 增强（无新业务域；新增 3 个 L4：天气预警拉取 S-01-08、和风凭据配置 D-06-08、天气预警展示 C-01-08；系统积木 16→17） |
| 角色 | 维护者（配置和风凭据、查看健康）；家庭用户（观看画面预警积木与页眉备注，间接受益）；浏览访客（payload 原始数据可见新字段，不新增阅读区块） |
| 数据源 | 和风天气预警 API：国内 + 海外统一源，按「设备当前设置城市」经纬度查询；免费订阅 + 控制台创建项目获得专属 API Host 与 KEY |
| 凭据 | 管理端填写和风 KEY 与 API Host，保存即生效，持久化在服务器 data 卷独立凭据文件（不写宿主 .env）；环境变量 QWEATHER_KEY / QWEATHER_API_HOST 为初始/兜底值；凭据不入 git、不入备份、不进配置导出 |
| 管理端 | 不加预警开关/级别筛选；仅在既有「数据源健康」卡新增第五源「天气预警」（沿用 sources_health 机制）；未配置时给出注册开通引导与凭据表单 |
| 刷新 | 随天气刷新节拍（15 分钟，`service.refresh_seconds = 900`）联动；独立 try，失败保留旧数据、不影响其他源 |
| 渲染 | payload 新增 `weather_warning` 列表；新系统积木 `weather_warning`（级别徽标/类型/标题/时效）；页眉 notes 有预警时置顶显示最高级预警（总上限 2 条，预警占 1 条） |
| 设备端 | `dash.sh` 零改动：新积木分区键 `weather_warning` 自动进入 env（`R_{PAGE}_WEATHER_WARNING_*`），payload 变化驱动指纹与分区 ETag |
| 语言 | 和风支持 `lang`（zh-hans/en）但正文可能未翻译：中英分桶拉取，界面词本地英文，未翻译内容保留原文 |

## 1. 功能范围

**做什么**

- 和风凭据管理：管理端读取/保存凭据（KEY + API Host）、校验、持久化、环境变量兜底、未配置引导。
- 天气预警拉取：按当前城市坐标拉取并映射为统一预警列表，随天气节拍刷新、失败保旧、城市变更重拉。
- 数据载荷：新增 `weather_warning` 字段并自动参与数据指纹。
- 画面展示：新增「天气预警」系统积木（空态、级别徽标、类型、标题、时效、多预警排序与溢出提示）；页眉备注行最高级预警置顶。
- 健康观测：`/admin/api/sources` 与 `/admin/api/sources/history` 新增 `warning` 源；健康卡新增预警源、未配置引导与凭据配置区；健康历史点阵纳入预警源。
- 边界约束：备份 / 恢复 / 导出 / 恢复默认均不包含凭据。

**不做什么**

- 不加预警总开关、级别筛选或静音规则；不做推送通知/告警提醒。
- 不展示预警正文、防御指南、影响范围地图（`description`/`instruction`/`criteria`/`responseTypes` 不进 payload）。
- 不做自定义预警源 / 多数据源切换（只用和风）。
- 不做预警历史归档/查询（仅健康成败点阵）；不新增数值折线（预警无数值语义）。
- 不改设备端 `dash.sh`；不改五预设页默认版式（积木由维护者自行放置）；不新增数据积木字段；不改接口阅读页版块。
- 凭据不进入 settings.json，因此不改 schema_version、不改 settings 导出格式。
- 不提供凭据删除入口（保存覆盖即可；回退到环境变量见待复核 #10）。

## 2. 角色与核心对象

**角色**

- 维护者：在管理端「设备」分区数据源健康卡查看预警源状态/引导并配置凭据；在画布编辑器添加并摆放「天气预警」积木。
- 家庭用户：在设备画面观看预警积木与页眉预警备注（无需操作）。
- 浏览访客：通过 `/api/v1/dashboard.json`（及阅读页「原始数据」）可见 `weather_warning`，无专属界面。

**核心对象（业务字段见 R3，领域模型见文末）**

- 和风凭据：KEY、API Host、来源（saved / env / none）。
- 天气预警：`id`、`level`（蓝/黄/橙/红）、`type`（类型）、`title`（标题）、`start_at`/`end_at`（起止时间）、`sender`（发布机构）、`issued_at`（发布时间）。
- 天气预警快照：按语言分桶（zh / en）的当前生效预警列表（内存态）。
- 预警源健康状态：`ok` / `at` / `error` / `enabled`。
- 借用既有对象：台历配置 settings（聚合根，沿用，不改字段）、sources_health 集合、health_history 快照、payload。

## R1 和风凭据配置（D-06-08）

- R1.1 **有效凭据解析优先级**：管理端保存值（`data/qweather_credentials.json`）> 环境变量 > 未配置。认证方式 `auth_type` 二选一（enum-pool.md §6 `qweather_auth_type`）：`apikey`（KEY + API Host；环境变量 `QWEATHER_KEY` + `QWEATHER_API_HOST`）或 `jwt`（Ed25519 私钥签发 JWT；字段 kid/iss/sub/private_key + API Host；环境变量 `QWEATHER_JWT_KID` / `QWEATHER_JWT_ISS` / `QWEATHER_JWT_SUB` / `QWEATHER_JWT_PRIVATE_KEY` + `QWEATHER_API_HOST`；两者同时齐备时 API KEY 优先）。所选认证方式字段与 API Host 必须同时齐备才算已配置；只有其一（或空串/仅空白/格式无效）按未配置处理，不走半套。来源枚举 `qweather_credential_source`：`saved` / `env` / `none`（enum-pool.md §6）。
- R1.2 **存储**：独立文件 `data/qweather_credentials.json`（与 settings.json 同目录、data 卷持久化，容器重启不丢；`data/` 已在 .gitignore）。整份原子写（tmp + os.replace）；可选尽力设 0600 权限（Windows 忽略权限位）。内容：`{"auth_type": "apikey", "key": "...", "api_host": "..."}` 或 `{"auth_type": "jwt", "kid": "...", "iss": "...", "sub": "...", "private_key": "<PEM>", "api_host": "..."}`；旧文件无 `auth_type` 按 `apikey` 兼容。JWT 密钥对另存 `data/qweather_jwt_keypair.json`（`{"private_key": "<PEM>", "public_key": "<PEM>"}`，0600，data 卷，不入 git/备份/导出）：可由管理端「生成新密钥对」生成，保存 JWT 凭据时与私钥保持一致。不写宿主 .env；不进 settings.json、不进 `settings_version`、不进配置导出、不进全量备份（R7）；恢复默认 / 导入配置不改动凭据文件。
- R1.3 **管理端接口**：
  - `GET /admin/api/qweather-credentials`（会话守卫）返回 `credential_source`、`auth_type`（`apikey`/`jwt`/空）、`api_host`、`has_key`（bool）、`has_private_key`（bool）、`kid`、`iss`、`sub`、`public_key`（当前 JWT 公钥 PEM，来自密钥对文件或已保存 JWT 私钥派生，供复制到和风控制台；无则空串）；**不返回 KEY 与私钥（明文与掩码均不返回）**。
  - `POST /admin/api/qweather-credentials/keypair`（`require_write` 守卫，无请求体）生成新的 Ed25519 密钥对：私钥落盘 `data/qweather_jwt_keypair.json`（0600），返回 `{"public_key": "<PEM>"}`；不改变已保存凭据（如需生效仍要保存 JWT 凭据）。
  - `POST /admin/api/qweather-credentials`（`require_write` 守卫）请求 JSON `{"auth_type": "apikey|jwt", "api_host": "...", ...}`：`auth_type` 缺省/空按 `apikey`（兼容旧调用）；apikey 带 `key`，jwt 带 `kid`/`iss`/`sub`/`private_key`；`key` 留空且已有同认证方式保存值表示「保持原 KEY 不变」；JWT 的 `private_key` 留空时优先使用已生成的密钥对（无密钥对再用已保存私钥），提供私钥时同时写入密钥对文件使显示公钥与保存私钥一致；切换认证方式时必须提供新方式的凭据（不跨方式沿用）；`api_host` 必填；凭据表单独立保存（不走 settings 分区脏点/全局保存）。
- R1.4 **校验**（失败 400 `QWEATHER_CREDENTIAL_INVALID`，details 逐字段，文案人话且中英可译）：KEY 去首尾空白后 1–128 字符、仅可见 ASCII（禁换行/空白/控制字符）；JWT：`kid` 1–64 位可见 ASCII、`iss` 为 Q 开头的 10 位字母数字（`^Q[A-Za-z0-9]{9}$`）、`sub` 1–64 位可见 ASCII、`private_key` 必须可解析为 Ed25519 私钥 PEM（`cryptography` 加载校验，PKCS8 PEM），留空且无已保存/已生成密钥时报「请先生成密钥对或粘贴 Ed25519 私钥」，格式非法报「私钥须为 Ed25519 PEM 私钥」；`auth_type` 须为 `apikey`/`jwt`；API Host 接受 `https://<host>` 或裸 `<host>`，规范化为裸主机名（去协议、转小写、去末尾点），须匹配 `*.qweatherapi.com`（允许 1–3 级子域标签，如 `h2a9cf3mhs.xy.qweatherapi.com`；禁 IP、端口、路径、查询串、用户名、下划线与 `..`），总长 ≤ 253。校验不通过不落盘、不改内存、不改变现有有效凭据、不触发拉取。
- R1.5 **保存即生效**：校验通过 → 原子写凭据文件 → 热替换内存凭据 → 立即触发一次预警拉取（不等下个 15 分钟节拍）；保存本身成功返回 200（含新凭据状态与本次拉取结果摘要）；拉取失败不回滚凭据，在健康卡显示错误。**保存响应、错误信息、日志均不得包含 KEY 与私钥原文**；和风请求凭据只放请求头（API KEY：`X-QW-Api-Key`；JWT：`Authorization: Bearer <token>`），不进 URL/查询串。
- R1.6 **落盘失败** 500 `QWEATHER_CREDENTIAL_IO_FAILED`「凭据写入失败，未改动」，内存与磁盘保持旧值。
- R1.7 **未配置引导**（`none`）：数据源健康卡预警源行状态「未配置」，行下显示引导——去和风天气控制台注册免费订阅并创建凭据（选 API KEY 或 JWT；在「选择启用的 API」中启用天气预警 API），获取专属 API Host 与凭据后填入表单保存即生效；未配置时不展示错误信息。`env` 来源标注「来自环境变量」并允许管理端保存值覆盖；`saved` 来源标注「已保存」+ 认证方式（API KEY / JWT）。
- R1.8 **环境变量**：`QWEATHER_KEY`、`QWEATHER_API_HOST`（API KEY 方式）；`QWEATHER_JWT_KID`、`QWEATHER_JWT_ISS`、`QWEATHER_JWT_SUB`、`QWEATHER_JWT_PRIVATE_KEY`（Ed25519 私钥 PEM，支持字面 `\n` 转义）+ `QWEATHER_API_HOST`（JWT 方式）（初始/兜底值；部署文档与 README 在代码阶段同提交补键名与说明，不含真实值；本仓库任何文件不得出现真实凭据）。env 只在无保存值时生效；进程内不热更新 env。
- R1.9 **安全约束（Mimosa 钩子）**：预警请求 URL 必须 https 且主机等于有效凭据中的 Host（域名格式白名单校验），`allow_redirects=False`；凭据（KEY/私钥）不得输出到日志、异常信息、payload、前端 HTML/JS；管理端表单 KEY 为密码类型、私钥为 textarea 且均不回填值；JWT 每次请求即时签发（有效期 15 分钟，提前 60s 重签，内存缓存）。

## R2 天气预警拉取（S-01-08）

- R2.1 **请求**：`GET {host}/weatheralert/v1/current/{latitude:.2f}/{longitude:.2f}?lang={lang}`；认证头二选一：API KEY → `X-QW-Api-Key: {key}`，JWT → `Authorization: Bearer {token}`（Ed25519 签发，见 R1.9）；不传 `localTime`（UTC，服务端按当前城市时区换算展示）；坐标来自当前 `settings.location`，按 2 位小数格式化；`lang`：中文桶 `zh-hans`、英文桶 `en`。超时 8 秒；不跟随重定向；单次拉取不重试（下个节拍自然重试；凭据保存触发的即时拉取同样单次）。
- R2.2 **触发节拍**：挂在天气刷新链路——`_refresh_weather` 在天气拉取成功后（与 AQI 同级并列、独立 try）拉预警；`_sync_weather`（城市变更重拉）同样拉预警；保存凭据触发即时拉取；首次页面/设备请求触发首次天气拉取时一并拉预警。默认节拍 15 分钟（`refresh_seconds = 900`）。天气拉取本身失败时不额外拉预警（沿用现有节拍语义，下拍重试）。
- R2.3 **语言分桶**：缓存按语言 `zh` / `en` 分别维护（threading 锁保护）。`zh` 桶随每次节拍刷新；`en` 桶仅在英文画面曾被请求过（进程内出现过 lang=en 的 payload / env / 渲染请求）后才纳入节拍。首次英文请求时若 `en` 桶为空，立即尝试拉取一次（短超时）；未成功前英文画面**回退使用 `zh` 桶原文**（界面词仍英文），不空白；`en` 成功则热替换并进入后续节拍。单语言桶失败只保留该桶旧数据并写日志；健康状态以 `zh` 桶为准（R6.1）。
- R2.4 **成功判定与解析**：HTTP 2xx 且响应含 `metadata`/`alerts` 结构视为成功；`metadata.zeroResult == true` 或 `alerts` 为空数组 → 成功且列表为空（清空该桶旧预警）。响应非 JSON、缺 `alerts` 字段或结构异常 → 失败（「和风预警数据解析失败」）。HTTP 401/403 → 「和风凭据无效，请检查 KEY 与 API Host」；429 → 「和风接口请求过于频繁」；其他非 2xx → 「和风预警接口返回 {status}」；超时/连接错误 → 「和风预警接口连接失败」。错误文案人话、中英可译、不含 KEY 与凭据。
- R2.5 **失败兜底（旧数据）**：拉取失败时该语言桶保留上次成功列表（不覆盖、不置空）；组装载荷时仍应用过期过滤（R3.3）——旧列表全部过期则输出空（空态），不展示已过期预警。天气 / AQI / 一言 / 日程与渲染不受影响。
- R2.6 **城市变更**：城市/经纬度/时区变更生效时清空全部语言桶预警缓存（旧城市预警不得沿用或误显示），并以新坐标重拉；重拉失败则列表为空（空态），不显示旧城市数据，下个节拍重试；仅时区变更按最新时区格式化展示时间。
- R2.7 **缓存与持久化**：预警快照仅内存态（进程重启后首次请求重拉，除凭据外不新增持久化文件）。
- R2.8 **安全 / 合规**：请求 URL 只由校验通过的 https Host + 固定路径 + 数值坐标 + 枚举 lang 拼装（防 SSRF）；`requests.get(..., allow_redirects=False)`；KEY 只进请求头；日志不得打印 KEY 或完整鉴权头。

## R3 预警映射、过滤与排序规则

- R3.1 **级别映射**（enum-pool.md §6 `warning_level`：blue=蓝 / yellow=黄 / orange=橙 / red=红；英文 Blue/Yellow/Orange/Red；全序 red > orange > yellow > blue）：
  1) 先看 `color.code`：`blue`→blue；`yellow` 或 `amber`→yellow；`orange`→orange；`red`→red；
  2) `color.code` 为其它值（white/gray/green/purple/black）或缺失时按 `severity` 回退：`extreme`→red、`severe`→orange、`moderate`→yellow、`minor` / `unknown` / 缺失→blue；
  3) 任何预警都必须落四档之一（保证排序与灰阶徽标可渲染）。国内预警通常 color 直接命中蓝/黄/橙/红；海外预警缺色或异色走 severity 回退。
- R3.2 **字段映射**：
  - `id` ← 和风 `id`（去空白，空则丢弃该条）；
  - `type` ← `eventType.name`（缺失/空用 `eventType.code`，均为空用 `""`）；
  - `title` ← `headline`（去空白；缺失时兜底：中文 `{type}{级别中文}预警`，`type` 为空用 `气象{级别中文}预警`；英文 `{Level} warning`）；
  - `start_at` ← `effectiveTime`，缺失/非法依次退回 `onsetTime`、`issuedTime`（仍无则 null）；
  - `end_at` ← `expireTime`（缺失/非法则 null，表示不本地判定过期）；
  - `issued_at` ← `issuedTime`（缺失则 null）；`sender` ← `senderName`（缺失则 `""`）；
  - 所有时间转为当前 `settings.location.timezone` 的 ISO 8601 带偏移字符串（如 `2026-10-17T18:00:00+08:00`）；解析失败按缺失处理。
- R3.3 **过滤与幂等**：剔除 `messageType.code == "cancel"` 的取消通知；按 `id` 去重（保留后出现者）；剔除 `end_at` ≤ 当前时间（已过期）的条目。成功拉取整份替换该桶列表（重复拉取同结果不累加）。
- R3.4 **排序**：级别降序（red > orange > yellow > blue）；同级按 `start_at` 升序（早生效在前，null 排后）；再按 `id` 升序保证稳定。`weather_warning[0]` 即最高级预警（页眉使用）。
- R3.5 **数量上限**：每桶最多保留排序后前 10 条（防异常数据撑大载荷）；积木展示前 2 条，超出显示「另 N 条」（N = 列表长度 − 2，按截断后的列表计）；页眉只用第 1 条。
- R3.6 **载荷字段 `weather_warning`**（list，可为空；无预警 / 未配置 / 失败且无旧数据时为 `[]`）：每项 `{id, level, type, title, start_at, end_at, sender, issued_at}`。新键自动参与 `data_fingerprint`（预警新增/升级/过期均使指纹变化、驱动分区 ETag 轮转）；`weather_alerts`（降温/降水突变提醒）字段与语义保持不变，两者并行互不覆盖。英文载荷的 `weather_warning` 取 `en` 桶（未成功回退 `zh` 桶原文），`localize_payload` 不再改写该字段。

## R4 页眉备注优先级（C-01-01）

- R4.1 **备注池原顺序不变**：节日/纪念日（`date.festivals`）→ 假期/班休（`holiday`）→ 天气突变提醒（`weather_alerts` 的较昨日降温 / 降水概率）；总上限 2 条（`notes[:2]`）。
- R4.2 **有生效预警且 `show_notes` 为真（默认真）**：在备注池最前插入**最高级预警短备注**，整行只取 2 条——即 `[预警备注] + 原备注池首条`；原备注池为空则只有预警备注。预警占 1 条后，剩余 1 条按原顺序给节日/班休（无节日/班休时才是突变提醒）。
- R4.3 **无生效预警**（含未配置、失败且无旧数据、旧数据全过期）：完全维持现状（原 `notes[:2]` 逻辑与输出不变，含突变提醒）。
- R4.4 **预警备注文案**：中文 `{type}{级别中文}预警`（级别中文=蓝色/黄色/橙色/红色，如「大风蓝色预警」；`type` 为空用「气象{级别中文}预警」）；英文 `{Level} warning`（Blue/Yellow/Orange/Red）。积木上的级别徽标仍用单字「蓝/黄/橙/红」。使用短文案，不直接拼 `title`（防长标题压到右侧页签/农历行）；组合后仍超出可用宽度时截断预警备注加「…」，不改变其他备注顺序。
- R4.5 **`show_notes=false`**：所有备注（含预警备注）都不显示（沿用现有开关语义，与 `weather_alerts` 一致）。
- R4.6 预警备注不影响日期/星期/农历/页签；`weather_alerts` 突变提醒仍走原分支，仅优先级让位于预警。

## R5 天气预警系统积木（C-01-08 / C-08-03）

- R5.1 **新系统积木 `weather_warning`**：标识 `weather_warning`（SYSTEM_WIDGETS 追加；与 D3 契约标识一致）；中文名「天气预警」、英文名「Weather alerts」（SYSTEM_LABELS）；设计尺寸 646×132（CONTENT_W×132，与倒计时/日出月相同档）；五预设页默认版式不预置（维护者自行放置）；每页最多一块（沿用系统积木规则）；最小尺寸沿用 `_min_size`（40%）。
- R5.2 **外观选项**：无专属选项（仅通用「显示边框」由边框循环自动挂载）；不提供预警开关、级别筛选或条数配置。
- R5.3 **空态**：`weather_warning` 为空（无生效预警、未配置凭据、失败无旧数据、旧数据全过期）时显示居中灰字空态「暂无生效预警」/「No active alerts」（沿用日程/倒计时空态惯例）；不显示错误细节或配置引导（运维信息不进设备画面）。空态与有数据态同样输出分区（ETag 随内容变化）。
- R5.4 **有预警时布局**（设计尺寸 646×132）：按 R3.4 排序展示前 2 条（仅 1 条则单行）；每条一行：
  - 左侧**级别徽标**：灰阶可辨的级别标识——中文单字「蓝/黄/橙/红」，英文「Blue/Yellow/Orange/Red」（过长缩字）；以文字 + 灰阶样式（如高等级实心底、低等级描边等）区分四档；
  - 右侧首行：**类型**（如「大风」）+ **标题**（`title`，按语言桶返回）；过长先缩字再截断加「…」；
  - 右侧次行：**时效**（按城市时区的本地时间；优先展示「至 MM-DD HH:MM」到期时间，跨年含年份；可展示起–止完整时段，空间不足时保留到期时间）；
  - 行间以发丝线分隔（沿用现有风格）；
  - 超过 2 条时在第二行尾部/右下角小字「另 N 条」/「+N more」。
- R5.5 **发布机构**（`sender`）不占积木版面（留在 payload 供接口阅读/调试）；`description`/`instruction`/`criteria` 不进 payload。
- R5.6 **多语言**：英文画面下级别徽标、空态、时效前缀、「另 N 条」等界面词用英文；`type`/`title` 取 `en` 桶（未成功回退 `zh` 桶原文）；未翻译内容保留原文，不新造术语。
- R5.7 **渲染接入**：`render_placed` 经 `paint_system` 分发 `weather_warning` → `render_warning(payload, rect, font_path)`（新渲染函数，按设计尺寸渲染后沿用现有缩放到目标块尺寸）；新分区键 `weather_warning` 自动进入 `draw_region_keys`/env（`R_{PAGE}_WEATHER_WARNING_URL/ETAG/X/Y/W/H`），设备端无需改动。因分区名含下划线，`app.py` 的 `_REGION_RE` 需由 `^[a-z0-9-]+$` 放宽为 `^[a-z0-9_-]+$`（否则 `/r/<page>/weather_warning.png` 404）。
- R5.8 **同步点（历轮铁律，缺一不可）**：
  - `server/layout.py`：SYSTEM_WIDGETS / DESIGN / SYSTEM_LABELS（SYSTEM_OPTIONS 的 border 由循环自动补）；
  - `server/settings.py`：`_normalize_block` 的系统积木 id 白名单追加 `"weather_warning"`（否则保存后被校验拒绝/归一化丢 id）；无新 settings 字段，validate/normalize 其余不变，schema_version 保持 3；
  - `server/render/placed.py`：`_system_image` 添加 `weather_warning` 分支；`server/app.py` `_REGION_RE` 允许下划线；
  - `server/admin.py`：`/admin/api/widget-catalog` 自动来自 SYSTEM_WIDGETS/DESIGN/SYSTEM_LABELS/SYSTEM_OPTIONS，管理端调色板与外观面板自动出现「天气预警」（E2E 断言）。

## R6 数据源健康与历史点阵（D-05-07）

- R6.1 **`service.sources_health()`** 在 weather/aqi/quote/ics 之后追加第五源 `{"id": "warning", **qweather.health()}`；health 结构 `{ok: bool, at: ISO|null, error: str, enabled: bool}`：
  - 未配置：`enabled=false, ok=false, at=null, error=""`；
  - 已配置成功：`enabled=true, ok=true, at=最近拉取时间(UTC ISO), error=""`；
  - 已配置失败：`enabled=true, ok=false, at=最近拉取尝试时间, error=人话错误`（旧缓存仍在，见 R2.5）；
  - 健康以 `zh` 桶拉取结果为准；`en` 桶失败只记日志。
- R6.2 **管理端健康卡**新增第五行「天气预警」（i18n `source_warning`：天气预警 / Weather alerts）：正常→「正常」+ 相对刷新时间；失败→「失败」+ 最近错误（截断、title 全文）；未配置→「未配置」+ 引导文案 + 凭据配置表单（KEY 密码输入 + API Host 输入 + 保存按钮；已保存时 KEY 留空表示不修改；环境变量来源时标注「来自环境变量」）。保存成功后行内即时刷新状态与提示（不刷新整页）。表单位于数据源健康卡内/紧邻，归「设备」分区（D4 定版式）。
- R6.3 **健康历史点阵**：`health_history.series()` 增加 `"warning": []` 键并透传可选 `enabled`；`record()` 快照条目在 `{ok, error}` 外保留可选 `enabled`（仅 bool；旧文件无该字段按已配置处理）；7 天保留 / 15 分钟采样 / 原子写 / 坏文件即弃不变。管理端点阵新增「天气预警」行：`enabled === false` 拍画中性灰点（不误报失败，tooltip「未配置」）；已配置拍按绿/红显示。**不新增数值折线**（仍为 AQI/温度两条，`units` 口径不变）。
- R6.4 `GET /admin/api/sources` 与 `GET /admin/api/sources/history` 路径与响应包裹不变：`/sources` 的 `sources` 数组多一项 `warning`；`/sources/history` 的 `sources` 对象多 `warning` 键，`units` 不变。

## R7 备份 / 导出 / 恢复默认边界（D-05-04、D-05-03、D-05-05）

- R7.1 **全量备份** zip 成员保持 `settings.json`、`quotes_library.json`、`quotes_meta.json`、`quotes_personal.json` 白名单；**不写入 `qweather_credentials.json`**；恢复时 zip 若偷带 `qweather_credentials.json` 仍按现有白名单校验拒绝（400 BACKUP_INVALID，不落盘）——凭据不随备份迁移。
- R7.2 配置导出（settings JSON）天然不含凭据（凭据不在 settings）；导入不触碰凭据。恢复默认只重置 settings，不清除也不覆盖凭据文件。
- R7.3 新环境部署：可用环境变量 `QWEATHER_KEY`/`QWEATHER_API_HOST` 作初始值，或在管理端重新填入凭据。

## R8 缓存 / 设备端 / 兼容

- R8.1 **设备端零改动**：维护者放置积木后，新分区自动进入 env（通用 build_env 逻辑生成 `R_{PAGE}_WEATHER_WARNING_*`）；分区 ETag 依据渲染字节哈希，预警变化 → payload 指纹变化 → 重渲染 → ETag 变化 → 设备 GC16 重绘该区；页眉预警备注变化同样通过 header 分区 ETag 生效。`dash.sh` 不改。
- R8.2 **旧设备/旧配置兼容**：无 `weather_warning` 积木的既有版式行为完全不变；未配置凭据时全站画面与现状一致（仅管理端健康卡多一行未配置）；`weather_warning` 空数组不影响既有指纹稳定性（新代码首次上线指纹一次性变化，设备多拉一次分区，可忽略）。
- R8.3 **与现有 `weather_alerts` 互不冲突**：字段名不同（`weather_warning` vs `weather_alerts`）；无预警时页眉逻辑与输出逐字节一致（回归断言）。
- R8.4 **验证纪律**：`settings.normalize` 白名单（`_normalize_block` 加 `weather_warning`）与 `_REGION_RE` 放宽必须有单测；新增 admin API 需 HTTP 回归；管理端 UI 改动同提交更新 ui E2E 脚本；Windows 本地验证注意绝对路径 playwright、ADMIN_PASSWORD 环境变量、端口 8899、`sys.stdout.reconfigure`；无新依赖（仅现有 requests/Pillow）。

## 非目标

见 §1「不做什么」。另：不纳入「多城市切换」（排轮 2）；不做旧版 `/v7/warning/now` 兼容分支（若账号仅支持旧接口，D3 在适配层处理并回写待复核 #1）；不做预警正文/防御指南展示；不做预警推送通知。

## 异常路径总表

| 场景 | 期望行为 |
|---|---|
| 未配置 KEY/Host（none） | 不发起和风请求；payload `weather_warning=[]`；积木空态「暂无生效预警」；页眉维持现状；健康第五源「未配置」+ 引导 + 凭据表单 |
| 只配了 KEY 或只配了 Host（含空串/空白） | 视为未配置，不走半套 |
| 保存凭据非法（KEY 空/超长/非 ASCII；Host http/非 `*.qweatherapi.com`/IP/带路径端口） | 400 `QWEATHER_CREDENTIAL_INVALID` + 字段报错；原凭据不变；不触发拉取 |
| 凭据文件损坏/不可读 | 启动按丢弃处理（记 warning 日志）并回退环境变量；接口正常，显示 `env` 或「未配置」；保存可覆盖修复 |
| 凭据写盘失败 | 500 `QWEATHER_CREDENTIAL_IO_FAILED`，内存与磁盘不变 |
| 环境变量存在、无保存值 | 生效，来源显示「环境变量」；管理端保存后覆盖为 `saved` |
| 非中文/海外城市 | 同一接口按坐标拉取；color 非四色或缺失走 severity 回退；type/title/sender 保留原文不翻译；时间按城市时区呈现 |
| 无预警（zeroResult / alerts=[]） | 成功，列表为空 → 积木空态、页眉无预警备注（维持现状）、健康正常 |
| API 失败（超时/5xx/401/429/畸形 JSON） | 不覆盖旧数据；健康失败 + 人话错误；其他源与渲染不受影响；旧数据展示时按 `expireTime` 过滤过期；下拍自动重试 |
| 旧数据全部过期 | payload 空列表 → 空态 / 无备注（不展示过期预警） |
| 城市变更 | 清空旧城市全部语言桶 → 新坐标重拉；失败则为空，不显示旧城市预警 |
| 有预警 | 页眉：最高级短备注置顶 + 原备注首条（总 2 条）；积木按级别降序展示前 2 条 + 其余「另 N 条」 |
| 无预警 | 页眉原 `notes[:2]` 与突变提醒逻辑完全不变 |
| `show_notes=false` | 隐藏全部备注（含预警备注） |
| 英文页面 | `en` 桶按 `lang=en` 拉取；未翻译内容保留原文；未成功时回退 `zh` 桶原文；界面词英文 |
| 多预警同级别 | `start_at` 升序、`id` 升序稳定排序 |
| 取消通知 / 重复 id | 过滤 `cancel`；按 `id` 去重保留后者 |
| 预警 >10 条 | 截断保留前 10 条（载荷上限）；积木仅展示前 2 条 |
| 备份 / 导出 / 恢复默认 | 不包含、不读取、不清除凭据文件 |
| 凭据泄露面 | 日志 / 错误 / 响应 / HTML 均无 KEY；URL 无 KEY；凭据文件不进 git/备份；管理端不回显 KEY |

## 验收标准

1. **凭据**：合法保存 → 200 且立刻触发一次预警拉取；非法输入 400 字段级报错、旧凭据不变；GET 不回显 KEY；`data/qweather_credentials.json` 落盘且原子写；settings.json / 导出 JSON / 备份 zip 均无凭据；凭据热替换后立即生效；重启（重新加载）后保存凭据仍生效；env 兜底与 saved 优先断言；恢复默认后凭据仍生效。
2. **拉取与映射**：mock 和风响应覆盖国内 color=blue/yellow/amber/orange/red、海外 color=green/black/缺 color、severity 回退、cancel、重复 id、过期、zeroResult、畸形 JSON、401、429、超时——断言 `weather_warning` 字段、级别映射四档、排序、过滤、截断、时区偏移、失败保旧与过期清空；断言请求仅接受 https + `*.qweatherapi.com`（含多级子域）且 `allow_redirects=False`、URL 不含 key、请求头带 `X-QW-Api-Key`、坐标 2 位小数。
3. **节拍与城市**：随 `_refresh_weather` 联动拉取；天气失败不阻塞下次；城市变更清空旧缓存并重拉；保存凭据即时重拉；`zh` 每拍刷新、`en` 懒启用且失败回退 `zh` 原文。
4. **页眉**：有预警 → `[最高级预警备注] + 原备注首条`（含无原备注情况）；无预警 → 现有输出逐字节一致；`show_notes=false` 全隐藏；中英文案断言；长文案截断不压页签。
5. **积木**：SYSTEM_WIDGETS / DESIGN / SYSTEM_LABELS / normalize id 白名单（追加 `weather_warning`）/ placed 分发同步；无专属 options 仅 border；空态渲染为中英灰字；1 条 / 2 条 / 超 2 条（另 N 条）像素或墨量断言；级别徽标四档、类型 / 标题 / 时效渲染；中英界面词；env 出现 `R_<PAGE>_WEATHER_WARNING_*`；设备端零改动回归（`dash.sh` 未改）。
6. **健康**：`/admin/api/sources` 五源顺序与结构；未配置 / 正常 / 失败三态与错误文案；健康卡第五行 + 引导 + 凭据表单可用（保存后行内刷新）；`/admin/api/sources/history` 含 `warning` 键、未配置拍 `enabled=false` 承灰、折线仍两条；旧历史文件加载兼容。
7. **全量回归**：`python -m unittest discover -s tests` 全量通过 + 管理端 HTTP 回归 + 两套 E2E（同提交更新 `tests/ui_admin_refinement.cjs` / `tests/ui_data_styles.cjs` 受影响断言）+ `data/ui-redesign/http_regression_*.py`、`data/verify_admin_ui.cjs` 相关回归。

## D2 领域建模（范围明确，跳过战略设计）

PRD 标注模块名 weather-alert，归属明确 → 按 d2 Step 0 跳过 Step 1~3 战略设计（无新业务域、无新 DDD 分层，沿用 D1 AA v2.3 归类）；执行 Step 4~9。**无数据库**：配置与快照均为 JSON 文件 / 内存态，无表前缀、无 SQL DDL。

**本域信息（必输出）**

| 项目 | 内容 |
|------|------|
| 本域名称 | weather-alert（天气预警接入）——横跨 4 个既有业务域：台历配置（内容源配置 D-06-08 / 配置治理 D-05-07、D-05-04）、内容供给（数据聚合 S-01-08 / 载荷组装 S-01-07）、信息呈现（今日信息展示 C-01-08 / 日期与农历头 C-01-01）、设备双语（画面界面词 S-04-02） |
| 领域分层 | 沿用既有：内容源配置 / 配置治理 = 基础数据域；数据聚合 = 支撑业务域；今日信息展示 = 核心业务域（仅消费） |
| 聚合根 | 台历配置 settings（沿用，本轮不新增字段） |

**领域对象清单（业务域内）**

| 对象名 | 分类 | 与上级关系 | 核心业务字段 | 关键枚举字段 | 备注 |
|--------|------|-----------|------------|------------|------|
| 台历配置 settings | 聚合根（沿用） | — | 无新字段；layout 块允许 `widget=weather_warning` | — | 一致性边界：保存即整体生效；schema_version=3 不变 |
| 和风凭据文件 | 域内对象·值对象 | settings 之外独立文件（`data/qweather_credentials.json`），预警拉取引用 | api_host, key（不回显/不落日志） | credential_source（saved/env/none 派生） | 整份保存替换；原子写；env 初始/兜底；不入备份/导出/git |
| 天气预警快照 | 域内对象（内存态，按语言分桶集合） | 预警拉取产出，载荷组装/渲染消费 | items[]（见下行）, fetched_at, 各桶状态 | lang：zh/en（沿用 ui_lang） | 成功整份替换、失败保旧；不持久化；过期过滤；最多 10 条 |
| 天气预警（单项） | 值对象 | 快照列表元素 | id, type, title, start_at, end_at, sender, issued_at | level（warning_level） | 外部预警经 ACL 映射后的不可变展示值 |
| 预警源健康状态 | 域内对象（内存态） | 预警拉取维护，sources_health 消费 | ok, at, error, enabled | — | 健康以 zh 桶为准；未配置 enabled=false |
| 健康历史快照 | 子流程（G2 历史对象，沿用） | 服务于配置治理观测 | points[{at, sources{..., warning:{ok,error,enabled?}}}] | — | I/O 见下；7 天保留 |
| payload 天气预警列表 | 过程数据 / 派生输出（P5 集成载荷） | 载荷组装输出 | weather_warning[] | level | 参与 data_fingerprint；JSON 接口可见 |

**存储映射（无数据库）**

| 对象 | 载体 | 文件 / 位置 | 写入方式 | 备份 / 导出 |
|---|---|---|---|---|
| settings | JSON | `data/settings.json` | 沿用原子写 | 备份/导出包含（不含凭据） |
| 和风凭据 | JSON | `data/qweather_credentials.json` | 整份原子写（tmp + os.replace）；可选 0600 | 不包含（zip 白名单拒绝） |
| 天气预警快照 | 内存态 | 进程内（按 lang 分桶） | 拉取成功整份替换（锁保护） | 不适用（重启重拉） |
| 健康历史快照 | JSON | `data/health_history.json` | 每节拍追加一拍（沿用） | 不包含（现状） |
| payload | 运行态 JSON / env | `/api/v1/dashboard.json`、`/api/v1/dashboard.env` | 每请求按指纹缓存 | 不适用 |

**子流程 I/O 契约**

| 子流程 | 触发条件 | 输入 | 输出 | 输出写入 |
|--------|---------|------|------|---------|
| 天气预警拉取 | 天气刷新节拍（15min）成功后 / 城市变更重拉 / 凭据保存即时 | 城市坐标与 timezone、有效凭据（KEY+Host）、语言（zh-hans/en）、当前时间 | 规范化预警列表（≤10）或失败保旧；健康状态 | 天气预警快照、预警源健康状态（内存态） |
| 健康历史快照 | 天气刷新节拍尾部（沿用） | sources_health() 五源全量（含 warning 的 ok/error/enabled） | `data/health_history.json` 追加一拍 | 独立文件，非 settings |

**关联领域对象（只列边界）**

| 关联领域对象 | 所属业务域 | 关联字段 | 需获取信息 | 触发关系 | 映射模式 |
|------------|-------------|-------------|------------------|---------|---------|
| 城市与显示单位设定 D-06-02 | 台历配置（基础数据域） | settings.location（latitude/longitude/timezone） | 拉取坐标与时区 | 每次拉取读取；变更触发清空重拉 | 遵奉者（同进程读 settings 快照） |
| 和风凭据配置 D-06-08 | 台历配置（基础数据域） | 有效凭据（key + api_host） | 是否已配置与调用凭据 | 保存即热替换并重拉 | 遵奉者（同进程读凭据解析结果） |
| 数据源健康查看 D-05-07 | 台历配置（基础数据域） | warning 健康条目 / 历史拍 | ok / at / error / enabled | 节拍上报、管理端读取 | 共享内核（sources_health 形状） |
| 全量备份恢复 D-05-04 | 台历配置（基础数据域） | 备份白名单（排除凭据） | 无（排除关系） | 备份/恢复时 | 共享内核（白名单常量） |
| 和风天气预警 API | 外部系统（QWeather） | — | `alerts[]` 原始响应（id、senderName、issuedTime、messageType、eventType、severity、color、effectiveTime/onsetTime/expireTime、headline…） | 定时拉取（出站 HTTP） | ACL（防腐层：原始结构→规范预警，级别/时间/字段映射与过滤排序封装在适配器内，不外泄给渲染与载荷） |

**过程数据分类表**

| 数据项 | 类别 | 处理方式 |
|--------|------|---------|
| 凭据保存请求 / 校验报错 | P4 请求响应结构 + P7 | 不持久化（除落盘凭据文件）；响应返回字段级 details |
| 和风原始响应 alerts（含 description/instruction/criteria/responseTypes） | P5 集成载荷 | 拉取时经 ACL 映射后丢弃未采用字段，不入载荷 |
| 级别映射中间量（color→level、severity 回退、排序键） | P7 计算中间值 | 一次性计算，不持久化 |
| 管理端健康卡 / 凭据表单展示态（徽标、来源、引导文案、输入占位） | P2 展示数据 + P3 UI 交互状态 | 由 API 数据派生，不持久化 |
| 页眉备注拼接结果（预警备注优先、notes[:2]） | P7 / P2 | 渲染时派生 |

**跨域集成与边界**：预警拉取对和风外部系统用 ACL（适配器/翻译器隔离外部字段，映射为四档级别与规范字段）；同进程内跨域引用按项目惯例「遵奉者 + 共享内核」直连（读 settings/凭据解析结果、共享 sources_health 形状），不引入新聚合根、不建新表。

## PRD 完备性检查 — 通过

功能类型：增强（主数据配置扩展 + 集成对接 + 展示/工具）
检查项：15/15（G1–G5、T1/T1a/T6/T7/T8/T9、N1–N4）；T2/T3/T4/T5 不适用（无单据状态机 / 审批 / 台账筛选 / 导出台账；预警生命周期在 R3 规则内处理）。

| # | 检查项 | 结果 | 证据 |
|---|--------|------|------|
| G1 | 业务目标 | ✅ | 标题与 §1：把当前城市官方天气预警接入台历；为家庭用户（看）与维护者（配置/观测） |
| G2 | 功能范围 | ✅ | §1 做什么 / 不做什么 + 非目标 |
| G3 | 角色定义 | ✅ | §2 角色（维护者 / 家庭用户 / 浏览访客）与操作边界 |
| G4 | 领域对象 | ✅ | §2 核心对象 + 领域建模「领域对象清单」 |
| G5 | 对象关系 | ✅ | 领域建模「与上级关系」+「关联领域对象」表 |
| T1 | 业务字段 | ✅ | R1.1 凭据字段；R3.2 预警字段；R3.6 载荷字段；R6.1 健康字段 |
| T1a | 被引用关系 | ✅ | 领域建模关联领域对象（D-06-02 / D-06-08 / D-05-07 / D-05-04） |
| T6 | 对接系统 | ✅ | R2.1 和风预警 API（Host、路径、鉴权、参数、超时） |
| T7 | 数据映射 | ✅ | R3.1 级别映射；R3.2 字段/时间映射；R3.3 过滤 |
| T8 | 幂等策略 | ✅ | R1.3 重复保存 / KEY 留空幂等；R3.3 整份替换 + 按 id 去重；R2.1 单次拉取不重试 |
| T9 | 输入输出规格 | ✅ | R1.3–R1.6 GET/POST 契约；R3.6 payload 结构；R5 渲染规格；R6 健康结构 |
| N1 | 非功能性要求 | ✅ | R2.1 超时 8s；R3.5/R2.8 上限 10 条；15min 节拍至多 2 请求/拍（en 懒启用）；R1.4 长度上限 |
| N2 | 异常场景 | ✅ | 异常路径总表（未配置 / 非法凭据 / 失败旧数据 / 过期 / 城市变更 / 畸形响应 / 写盘失败 / 备份排除） |
| N3 | 业务规则细节 | ✅ | R3 排序过滤；R4 页眉优先级；R5 空态与多语；R1 凭据优先级与校验 |
| N4 | 历史需求 | ✅ | R6.3 健康历史点阵含预警；预警本身不归档（见非目标） |

**本次变更影响范围（供 D3 变更摘要）**：新增 payload 字段 `weather_warning`；新增管理端接口 `GET/POST /admin/api/qweather-credentials`；`GET /admin/api/sources` 与 `/admin/api/sources/history` 响应 +warning 源（历史拍 +可选 `enabled`）；`/admin/api/widget-catalog` 自动 +weather_warning 积木；`settings.layout` 允许 `widget=weather_warning`（无新 settings 字段、schema 不变）；`_REGION_RE` 放宽允许下划线；health_history 快照可选 `enabled`；备份白名单不变（明确排除凭据）；无既有状态机变更。

## 待复核（设计默认取值，D3/D4/代码期可按实际调整）

| # | 议题 | 当前默认 | 理由 / 回退 |
|---|------|---------|------------|
| 1 | 和风接口路径与鉴权 | 新版 `/weatheralert/v1/current/{lat}/{lon}` + `X-QW-Api-Key` 头 + API Host；lang=zh-hans/en；坐标 2 位小数 | 官网文档一手核实；若实际账号只有旧版 `/v7/warning/now` 或仅 JWT，D3 在适配层调整，不影响领域模型与映射规则 |
| 2 | API Host 允许域 | 主机名必须匹配 `*.qweatherapi.com`（可多级子域） | 官网示例 `h2a9cf3mhs.xy.qweatherapi.com`；若控制台给出其他后缀改常量 |
| 3 | 级别映射 | color.code 优先（blue/yellow/amber/orange/red），其余/缺失按 severity 四级回退 | 官方无 severity↔颜色显式等级表；四档保证排序与徽标 |
| 4 | 英文拉取策略 | zh 每拍刷新；en 懒启用（首次英文请求即时拉一次并纳入节拍）；en 失败回退 zh 原文；健康以 zh 为准 | 控制免费订阅调用量、避免翻译不完整导致空白 |
| 5 | 未配置健康历史 | 快照记 `enabled=false`，点阵画中性灰，不误报失败；不新增折线 | 与健康卡「未配置」一致 |
| 6 | 凭据文件与入口位置 | `data/qweather_credentials.json`；管理端「设备」分区数据源卡旁表单 | 平台惯例（data/ 已 gitignore）；D4 定版式 |
| 7 | 积木设计尺寸 / 展示条数 | 646×132，前 2 条 + 「另 N 条」 | 与日出月相 / 倒计时同档；D4 可调 |
| 8 | 积木空态文案 | 「暂无生效预警」/「No active alerts」，不区分未配置 / 失败 | 运维信息不露给家庭画面；沿用日程空态 |
| 9 | 城市变更 | 清空旧城市预警缓存（不沿用） | 防串城误报 |
| 10 | 凭据删除入口 | 不提供（保存覆盖；回退 env 需清空文件/部署操作） | D0 未要求；如需要可 D3 加 DELETE 回退 env |
| 11 | 预警正文 | 不进 payload（不展示 description/instruction/criteria） | 画面无需求、控制载荷体积 |

## 更新记录

| 版本 | 日期 | 更新说明 |
|------|------|---------|
| v1.5 | 2027-01-02 | JWT 密钥对管理：R1.2 新增 `data/qweather_jwt_keypair.json`；R1.3 新增 `POST /admin/api/qweather-credentials/keypair` 与 GET `public_key`；JWT 保存时 `private_key` 可留空（用已生成密钥对）；R1.4 校验文案补「请先生成密钥对或粘贴 Ed25519 私钥」 |
| v1.4 | 2027-01-02 | 和风认证扩展（用户拍板双支持）：R1 凭据加 `auth_type`（apikey/jwt）+ JWT 字段（kid/iss/sub/Ed25519 私钥 PEM）+ 对应环境变量；R1.4 校验、R1.9 安全、R2.1 请求头（Authorization: Bearer）同步 |
| v1.3 | 2027-01-02 | 用户拍板级别词写法：标题/页眉用色名（蓝色/黄色/橙色/红色，如「大风橙色预警」），积木徽标保持单字（蓝/黄/橙/红）；R4.4 明确「级别中文」取值 |
| v1.2 | 2027-01-02 | Gate 1 修复：R5.8 `_normalize_block` 白名单追加项 `"warning"`→`"weather_warning"`；验收 #5 env 前缀 `R_<PAGE>_WARNING_*`→`R_<PAGE>_WEATHER_WARNING_*`（与 R5.7/R8.1/API/interaction 一致） |
| v1.1 | 2027-01-02 | D3 契约对齐标识符：payload 字段 `weather_warnings`→`weather_warning`、系统积木 id `warning`→`weather_warning`、env 前缀 `R_{PAGE}_WEATHER_WARNING_*`；补 `_REGION_RE` 放宽允许下划线；无业务规则变化 |
| v1.0 | 2027-01-02 | 初版：D0 澄清结论 + R1–R8 功能规则 + 异常路径总表 + 验收标准 + DDD 领域建模（4 域 / 领域对象清单 / 存储映射 / 子流程 I/O / 关联对象 / 过程数据）+ 完备性检查 15/15 + 待复核 11 项 |
