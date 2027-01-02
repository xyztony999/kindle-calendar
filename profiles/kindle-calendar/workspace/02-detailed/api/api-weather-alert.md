# API：weather-alert（和风凭据 / 天气预警拉取与载荷 / 天气预警积木）

- 版本：v1.4（2027-01-02 JWT 密钥对管理：生成/显示公钥；历史 v1.3 双认证，v1.2 级别词色名）
- PRD：prd-weather-alert.md v1.2（标识符与本文一致：payload 字段 `weather_warning`、系统积木 id `weather_warning`、健康源 id `warning`）
- 架构锚点：BA/FL v2.2、AA v2.3（S-01-08 天气预警拉取、D-06-08 和风凭据配置、C-01-08 天气预警展示、C-01-01 页眉备注、C-08-03 系统积木 17 种、D-05-04 凭据不入备份、D-05-07 健康五源 + 历史点阵）
- 功能类型：增强（主数据配置扩展 + 集成对接（出站第三方 API）+ 展示/工具）；单聚合根（台历配置 settings 沿用，不改 settings 字段）；无数据库、无 SQL/DDL；凭据与健康历史为 data 卷 JSON 文件，预警快照为内存态。

## §1 概述与边界

**做**

- 和风凭据：管理端读取/保存（KEY + 专属 API Host）、校验、data 卷独立文件持久化、环境变量兜底、未配置引导。
- 和风预警出站：按当前城市坐标拉取、ACL 映射为四档级别 + 规范字段、过滤/排序/截断、失败保旧、语言分桶。
- 数据载荷：新增 `weather_warning` 列表字段（自动参与 data_fingerprint）。
- 画面：新系统积木 `weather_warning`（级别徽标/类型/标题/时效/空态/溢出）；页眉 notes 最高级预警置顶。
- 健康：sources_health 第五源 `warning`；健康历史点阵纳入 `warning`（不纳数值折线）；管理端健康卡第五行 + 凭据表单。

**不做**

- 预警开关/级别筛选/静音/推送通知；预警正文、防御指南、影响范围（不进 payload）。
- 自定义预警源/多数据源；预警历史归档；数值折线；设备端 `dash.sh` 改动；预设页默认版式改动；数据积木新字段；接口阅读页新块。
- 凭据进 settings.json / 配置导出 / 全量备份 / git；凭据删除入口。

**设计决策**

1. 凭据独立文件 `data/qweather_credentials.json`（不动 settings）→ 天然不入备份/导出/git、不进 settings_version、不改 schema；env 作为初始/兜底（saved > env > none）。
2. 和风出站收口在 `server/weather_warning.py`（ACL）：URL 仅由「已校验 host + 固定路径 + 数值坐标 + 枚举 lang」拼装，https + `allow_redirects=False`（Mimosa 钩子模板），KEY 只进请求头。
3. 语言分桶：`zh` 随每拍刷新；`en` 懒启用（首次英文请求即时试拉一次 + 后续节拍）；未成功回退 `zh` 桶原文；健康以 `zh` 桶为准。
4. 级别归一四档（`warning_level`，enum-pool §6）：`color.code` 优先 + `severity` 回退，海外预警与异色值也能落档排序/渲染。
5. 载荷键 `weather_warning` 与既有 `weather_alerts`（突变提醒）分开命名，互不覆盖；新键自动进 `data_fingerprint`。
6. 系统积木 id `weather_warning` 含下划线：`_normalize_block` 白名单与 `/r/<page>/<region>.png` 的 `_REGION_RE` 两处都必须同步放宽（历轮教训：漏加白名单会被静默剥离）。
7. 健康历史只纳成败点阵 + 可选 `enabled`（未配置承灰不误报失败），不纳数值（预警无自然数值，折线仍两条）。

## §2 配置与存储

### 2.1 settings（schema_version=3 不变）

- **无新顶层字段**：validate/normalize 字段链路不变；`settings_version` 不因本轮新字段变化。
- **系统积木 `weather_warning` 注册同步清单**（缺一不可）：

| 位置 | 变更 | 说明 |
|---|---|---|
| `server/layout.py` `SYSTEM_WIDGETS` | 末尾追加 `"weather_warning"` | widget-catalog 顺序即追加顺序 |
| `server/layout.py` `DESIGN` | `"weather_warning": (CONTENT_W, 132)` | 646×132；`_min_size` 自动 40% → 258×52 |
| `server/layout.py` `SYSTEM_LABELS` | `"weather_warning": ("天气预警", "Weather alerts")` | `system_label()` 自动中英 |
| `server/layout.py` `SYSTEM_OPTIONS` | 无专属项；通用 `border` 由 `for _widget in SYSTEM_WIDGETS` 循环自动挂 | 外观面板仅「显示边框」 |
| `server/settings.py` `_normalize_block` | 系统积木 id 白名单元组追加 `"weather_warning"` | 漏加 → 归一化走 `else block["id"]` → 与 `widget` 不一致 → 校验「系统积木的 id 须与类型相同」拒绝保存 |
| `server/render/placed.py` `_system_image` | 新分支 `weather_warning` → `warning_page.render_warning(payload, rect, font_path)` | 仍经 `paint_system` 分发（按 DESIGN 渲染后缩放到块尺寸，可选 border） |
| `server/app.py` `_REGION_RE` | `^[a-z0-9-]+$` → `^[a-z0-9_-]+$` | 放行 `/r/<page>/weather_warning.png`（含阅读/承载页查看） |
| `server/admin.py` `/admin/api/widget-catalog` | 无需改动 | 由 SYSTEM_WIDGETS/DESIGN/SYSTEM_LABELS/SYSTEM_OPTIONS 生成，调色板/外观自动出现 |
| `_DEFAULT_BANDS` / `default_page` | 不变 | 五预设页不预置该积木 |
| 既有 `POST /admin/api/settings/save` | 无需改动接口 | 侧栏校验/归一化接受 `widget=weather_warning` 后随 settings 保存（layout 校验自动覆盖）；保存后分区进 env |

- 既有通用校验自动覆盖：系统积木 id == widget、每页每种系统积木仅一块、时钟不重叠、尺寸 ≥ `_min_size`、options 键须在 schema 内。
- 枚举引用：`warning_level`（enum-pool §6）、`qweather_credential_source`（enum-pool §6）；既有 `ui_lang` 沿用。

### 2.2 和风凭据文件 `data/qweather_credentials.json`

- **路径**：`settings_path().with_name("qweather_credentials.json")`（与 settings.json 同目录，data 卷持久化；`SETTINGS_PATH` 派生，同 `health_history` 文件派生方式；`data/` 在 `.gitignore`）。`DashboardService.__init__` 调 `weather_warning.init(path)`（沿用 `health_history.init` 模式，便于测试注入）。
- **结构**（JSON 对象，仅两键；文档与示例不出现真实值）：

```json
{"auth_type": "apikey", "key": "<QWeather API KEY>", "api_host": "<api-host>.qweatherapi.com"}
{"auth_type": "jwt", "kid": "<Credential ID>", "iss": "<Q-prefixed Developer ID>", "sub": "<Project ID>", "private_key": "<Ed25519 PKCS8 PEM>", "api_host": "<api-host>.qweatherapi.com"}
```

- **JWT 密钥对文件** `data/qweather_jwt_keypair.json`：`{"private_key": "<Ed25519 PKCS8 PEM>", "public_key": "<PEM>"}`（同目录，0600，原子写；由 `POST /admin/api/qweather-credentials/keypair` 生成或保存 JWT 凭据时同步；`public_key` 用于 GET 状态回显给和风控制台上传；不入 git/备份/导出）。

- **写入**：校验通过 → 父目录 mkdir → 写 `qweather_credentials.json.tmp` → `os.replace` 原子替换；尽力 `os.chmod(0o600)`（`OSError` 忽略，Windows 无效果）；写失败 500 `QWEATHER_CREDENTIAL_IO_FAILED`「凭据写入失败，未改动」，内存热态不更新。
- **读取/容错**：缺失 → 无保存值；JSON 损坏 / 非对象 / 字段类型错 / 空串 → 视为无保存值并 `log.warning`（不主动删坏文件；下次成功保存覆盖）；旧文件无 `auth_type` 按 `apikey` 兼容；仅「api_host 有效 且 所选认证方式字段齐备且格式有效」才视为完整保存值。
- **环境变量**：`QWEATHER_KEY`、`QWEATHER_API_HOST`（API KEY 方式）；`QWEATHER_JWT_KID`、`QWEATHER_JWT_ISS`、`QWEATHER_JWT_SUB`、`QWEATHER_JWT_PRIVATE_KEY`（Ed25519 私钥 PEM，支持字面 `\n` 转义）+ `QWEATHER_API_HOST`（JWT 方式）。`QWEATHER_API_HOST` 经同一规范化与域名校验，非法视为未配置并 `log.warning`；API KEY 与 JWT 环境变量同时齐备时 API KEY 优先；进程内不热更新 env。
- **优先级**：saved > env > none（`credential_source` 枚举，enum-pool §6）。
- **边界**：不进 settings.json / `settings_version` / 配置导出 JSON / 全量备份 zip / git / 日志 / payload；恢复默认与导入配置不改动该文件；备份白名单（`settings.json`、`quotes_library.json`、`quotes_meta.json`、`quotes_personal.json`）不变——zip 偷带 `qweather_credentials.json` 仍被 `allowed` 校验拒绝 400 `BACKUP_INVALID`。
- **校验规则**（保存时；失败 400 `QWEATHER_CREDENTIAL_INVALID`，`details: [{field, code, message}]`，field ∈ `{"auth_type","key","kid","iss","sub","private_key","api_host"}`）：

| 字段 | 规则 | 失败 message（zh；en 走 translate_message） |
|---|---|---|
| `auth_type` | 缺省/空按 `apikey`；否则须为 `apikey` 或 `jwt` | 「认证方式须为 API KEY 或 JWT」 |
| `key` | 仅当凭据文件**已有保存 API KEY** 且本次 `key` 缺省/空串/仅空白 → 保持原 KEY；否则去首尾空白后 1–128 字符、仅可见 ASCII（`\x21-\x7e`，禁空白/换行/控制字符） | 「KEY 须为 1–128 位可见字符」 |
| `kid` | JWT 必填；去首尾空白后 1–64 字符、仅可见 ASCII | 「凭据 ID 须为 1–64 位可见字符」 |
| `iss` | JWT 必填；`^Q[A-Za-z0-9]{9}$`（Q 开头 10 位） | 「开发者 ID 须为 Q 开头的 10 位字符」 |
| `sub` | JWT 必填；去首尾空白后 1–64 字符、仅可见 ASCII | 「项目 ID 须为 1–64 位可见字符」 |
| `private_key` | JWT：已有保存私钥或已生成密钥对且本次为空/仅空白 → 沿用（密钥对优先）；否则须可被 `cryptography` 解析为 Ed25519 私钥 PEM（PKCS8） | 留空且无可用私钥：「请先生成密钥对或粘贴 Ed25519 私钥」；格式非法：「私钥须为 Ed25519 PEM 私钥」 |
| `api_host` | 必填；去空白 → 去大小写不敏感的 `https://` 前缀 → 转小写 → 去末尾点 → 匹配域名正则且总长 ≤253；不匹配即报错（`http://`、IP、端口、路径、查询串、用户名、下划线、`..` 均不匹配） | 「API Host 须为和风专属域名（*.qweatherapi.com）」 |

- **API Host 域名正则**：`^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,3}qweatherapi\.com$`（1–3 级子域，如 `abcxyz.qweatherapi.com`、`h2a9cf3mhs.xy.qweatherapi.com`；不含裸 `qweatherapi.com`）。
- **请求期二次校验**：发起请求前 `urlsplit(url)` 必须 `scheme == "https"`、`hostname == 凭据 host`、`port is None`、且 host 仍匹配正则（防内存/文件被篡改），否则不发起请求并置错误「和风 API Host 无效」。
- 备注：`env` 来源时管理端留下 `key` 为空**不会**把环境变量里的 KEY 拷进文件（「已有保存 KEY」专指凭据文件已有 key）；要覆盖 env 需同时填入 KEY 与 Host 保存。

### 2.3 健康历史快照 `data/health_history.json`

- `record()`：每源条目在 `{ok, error}` 与可选 `value`/`cn_value` 外，新增可选 `enabled`（仅 `bool` 才存；旧文件无该字段载入兼容，按已配置处理）。
- `series()`：键集合由 `("weather","aqi","quote","ics")` 扩为 `("weather","aqi","quote","ics","warning")`；`**state` 自动透传 `enabled`。
- 保留规则不变（`RETAIN_DAYS=7`、`MAX_POINTS=672`、15 分钟采样、原子写、坏文件即弃）。
- 预警源不存数值字段（无 `value`/`cn_value`），不新增折线。

## §3 外部接口契约：和风天气预警（出站，ACL）

一手依据：dev.qweather.com 实时天气预警 `/weatheralert/v1/current/{latitude}/{longitude}`、鉴权（API Host + 两种方式：API KEY 头 `X-QW-Api-Key` 或 JWT `Authorization: Bearer <EdDSA token>`）、语言说明（BCP 47，有译文才翻译，可能原样/混合语言）、Alert Guide（过期规则）。

### 3.1 请求构造

| 项 | 值 |
|---|---|
| 方法 / URL | `GET https://{api_host}/weatheralert/v1/current/{latitude:.2f}/{longitude:.2f}?lang={lang}` |
| 头部 | API KEY 方式：`X-QW-Api-Key: {key}`；JWT 方式：`Authorization: Bearer {token}`（不放 query；两种方式不混用）。JWT 签发：header `{"alg":"EdDSA","kid":kid}`，payload `{"sub":sub,"iss":iss,"iat":now-30,"exp":now+900}`，Ed25519 私钥签名；token 按凭据指纹内存缓存，到期前 60s 重签 |
| 查询参数 | `lang` ∈ {`zh-hans`（zh 桶）, `en`（en 桶）}；**不传** `localTime`（默认 false=UTC，服务端按城市时区换算） |
| 坐标 | `settings.location.latitude/longitude` 按 `:.2f` 格式化（和风要求最多 2 位小数） |
| 超时 | 默认 8.0s；城市变更同步重拉取剩余预算（≤4.0s）；首次英文按需拉取 3.0s；凭据保存即时拉取 6.0s |
| 重定向 / 重试 | `allow_redirects=False`；单次请求不重试（下个 15 分钟节拍再试） |
| 语言支持说明 | `zh-hans` / `en` 为和风 BCP 47 合法值；和风按「指定语言 → 其基础语言 → 官方语言 → 英语」回退，人工撰写正文可能保留原文——本设计按「未翻译保留原文」处理，不新造翻译 |

### 3.2 响应 → 规范预警映射

响应顶层：`metadata{tag, zeroResult, attributions}`、`alerts[]`。
**成功判定**：HTTP 2xx 且响应为 JSON 对象、`metadata` 为对象、`alerts` 为 list；`metadata.zeroResult == true` 或 `alerts == []` → 成功且列表为空。不满足 → 解析失败（§3.4）。

| 规范字段 | 和风来源 | 转换 / 兜底 |
|---|---|---|
| `id` | `alerts[].id` | 字符串去空白；空/非字符串 → 丢弃该条 |
| `level` | `color.code` 优先，其次 `severity` | 见 §3.3（`warning_level`） |
| `type` | `eventType.name` → `eventType.code` → `""` | 字符串去空白；非字符串忽略回退 |
| `title` | `headline` | 去空白；缺失/空：zh `{type}{级别中文}预警`（type 空 → `气象{级别中文}预警`）、en `{Level} warning` |
| `start_at` | `effectiveTime` → `onsetTime` → `issuedTime` | ISO 8601 解析（支持 `Z`/偏移）→ 转 `settings.location.timezone` 的 ISO 带偏移（秒精度）；全无效 → `null` |
| `end_at` | `expireTime` | 同上转换；缺失/非法 → `null`（不参与本地过期过滤） |
| `sender` | `senderName` | 去空白；缺失/非字符串 → `""` |
| `issued_at` | `issuedTime` | 同时间转换；缺失/非法 → `null` |

- **时间转换**：`datetime.fromisoformat(s.replace("Z", "+00:00"))`（无时区按 UTC）→ `.astimezone(ZoneInfo(tz_name))` → `.isoformat(timespec="seconds")`。
- **过滤**：① 剔除 `messageType.code == "cancel"` 的取消通知；② 按 `id` 去重（后出现者覆盖先出现者）；③ 剔除 `end_at` 非 null 且 `end_at <= now`（已过期）。
- **排序**：`(-level_rank, start_at 升序且 null 排末, id 升序)`；`level_rank = {"red":3,"orange":2,"yellow":1,"blue":0}`。
- **截断**：保留前 10 条。
- **载荷元素**：`{"id","level","type","title","start_at","end_at","sender","issued_at"}`（8 字段；`description`/`instruction`/`criteria`/`responseTypes` 不采用）。

### 3.3 级别映射（`warning_level`，enum-pool §6）

| 输入 | 输出 |
|---|---|
| `color.code == "blue"` | `blue` |
| `color.code ∈ {"yellow", "amber"}` | `yellow` |
| `color.code == "orange"` | `orange` |
| `color.code == "red"` | `red` |
| 其它（white/gray/green/purple/black/未知/缺失/非字符串） | 按 `severity`：`extreme`→`red`；`severe`→`orange`；`moderate`→`yellow`；`minor`/`unknown`/缺失/其它→`blue` |

- 四档全序 red > orange > yellow > blue；标签：zh 积木徽标用单字（蓝/黄/橙/红）、标题/页眉用色名（蓝色/黄色/橙色/红色）；en Blue/Yellow/Orange/Red。

### 3.4 失败分类与错误文案（`health.error`）

| 情形 | 健康 error（zh 原文存 `_status`） | 管理端英文文案（`_EXACT`/`_PATTERNS`） |
|---|---|---|
| HTTP 401 / 403 | 和风凭据无效，请检查 KEY 与 API Host | QWeather credentials are invalid. Check the KEY and API Host. |
| HTTP 429 | 和风接口请求过于频繁 | QWeather rate limit reached. Try again later. |
| 其它非 2xx | 和风预警接口返回 {status} | QWeather alert API returned {status} |
| 超时 / 连接异常（`requests.RequestException`） | 和风预警接口连接失败 | Could not reach the QWeather alert API |
| 非 JSON / 结构不合法 | 和风预警数据解析失败 | Could not parse the QWeather alert response |
| 内部 URL/Host 校验失败 | 和风 API Host 无效 | QWeather API Host is invalid |

- 任何 error 文案、日志、响应**不得包含 KEY**、完整带鉴权头的请求信息；日志仅记状态码 / 异常类型与 host（脱敏）。
- 英文界面：`locale.py` `_EXACT` 增加固定文案映射，`_PATTERNS` 增加 `^和风预警接口返回 (\d+)$` → `QWeather alert API returned {0}`；`admin.html` 对 `warning` 源错误做同表映射（未命中显示原文）。

## §4 服务行为

### 4.1 新模块 `server/weather_warning.py`

| 函数 | 说明 |
|---|---|
| `init(path: Path) -> None` | 注入凭据文件路径并尝试载入（坏文件即弃、记日志）；由 `DashboardService.__init__` 调 `weather_warning.init(settings_path().with_name("qweather_credentials.json"))` |
| `credentials_status() -> dict` | `{"credential_source": "saved|env|none", "has_key": bool, "api_host": str}`；不返回 key |
| `resolve_credentials() -> tuple[str, str] | None` | 按 saved > env 返回 `(key, api_host)`；两者须齐备且 host 通过正则；否则 None |
| `validate_credentials(key: object, api_host: object, has_saved_key: bool) -> list[dict]` | 纯校验（单测入口），返回 `_detail` 形态 `[{field, code, message}]`，空列表=通过 |
| `save_credentials(key: str | None, api_host: str) -> dict` | 校验 → 规范化 → 原子写文件 → 短锁热替换热态 → 返回 `credentials_status()`；失败抛 `CredentialError(code, message, details)`（`QWEATHER_CREDENTIAL_INVALID`/`QWEATHER_CREDENTIAL_IO_FAILED`） |
| `health() -> dict` | `{"ok": bool, "at": iso|None, "error": str, "enabled": bool}`（§4.7 三态） |
| `parse_alerts(payload: object, tz_name: str, lang: str, now: datetime) -> list[dict]` | 纯映射（§3.2/§3.3/过滤/排序/截断；单测入口）；`now` 为城市时区当前时间 |
| `refresh(latitude, longitude, tz_name, langs, timeout=8.0) -> dict` | 解析凭据：未配置 → 置 `enabled=false, ok=false, at=null, error=""`，不发起请求，返回 `{"ok": False, "error": "", "configured": False}`；已配置 → 对每个 `lang` 单独 try 拉取并 `parse_alerts`，成功替换该桶 + 清 error，失败保留旧桶 + 记 error；返回 `{"ok": bool, "error": str, "configured": True}` |
| `current(lang: str, now: datetime) -> list[dict]` | 取该语言桶并做过期过滤（`end_at` 非 null 且 ≤ now 剔除），返回副本；`en` 桶从未成功 → 用 `zh` 桶（仍按 now 过滤）；`zh` 桶也未成功 → `[]` |
| `note_language_requested(lang: str) -> bool` | 记进程级 `_requested_langs`；返回是否首次请求（仅 `en` 有意义） |
| `english_requested() -> bool` | `en` 是否已纳入刷新语言集合 |
| `reset_city() -> None` | 清空全部语言桶与成功标记（保留 `_requested_langs`）；城市变更时调用 |
| `health()` / `_status` | 同其他数据源模式（模块级状态 + `threading.Lock`） |

- 语言桶内部结构：`{"zh": {"items": [...], "ok": bool, "attempted": bool, "at": iso|None, "error": ""}, "en": {...}}`；`en` 的 `attempted` 为 False 时 `current("en")` 回退 `zh` 桶；`attempted=True` 且成功为空 → 返回 `[]`（不误回退）。
- 并发：凭据热态与桶读写用模块锁；网络请求不持锁（先快照凭据/参数 → 请求 → 短锁写回）；service 层以既有 `_refreshing`/`_weather_cond` 串行天气刷新，不并发重入。

### 4.2 管理端凭据接口

#### GET /admin/api/qweather-credentials

- 守卫：`require_session`（未启用 503 `ADMIN_DISABLED`、未登录 401 `ADMIN_AUTH_REQUIRED`，同 `/admin/api/sources`）；响应 `_api_ok` 包裹 + `Cache-Control: no-store`。
- 响应 200：

```json
{"ok": true, "data": {"credential_source": "saved", "auth_type": "apikey", "api_host": "abcxyz.qweatherapi.com", "has_key": true, "has_private_key": false, "kid": "", "iss": "", "sub": "", "public_key": ""}}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `credential_source` | string | `qweather_credential_source`：`saved` / `env` / `none`（enum-pool §6） |
| `auth_type` | string | `qweather_auth_type`：`apikey` / `jwt`；`none` 时 `""` |
| `has_key` | bool | 当前有效凭据是否为 API KEY 方式（**不回显明文或掩码**） |
| `has_private_key` | bool | 当前有效凭据是否为 JWT 方式且已存私钥（**不回显私钥**） |
| `kid` / `iss` / `sub` | string | JWT 非机密标识（回显预填）；非 JWT 时 `""` |
| `public_key` | string | 当前 JWT 公钥 PEM（密钥对文件优先，否则由已保存 JWT 私钥派生；无则 `""`），供复制到和风控制台；公钥非机密 |
| `api_host` | string | 当前有效 API Host（规范化裸主机名）；`none` 时 `""` |

#### POST /admin/api/qweather-credentials/keypair

- 守卫：`require_write`（同写接口）；无请求体。
- 处理：`weather_warning.generate_keypair()` 生成新的 Ed25519 密钥对 → 私钥+公钥原子写 `data/qweather_jwt_keypair.json`（0600，data 卷，不入 git/备份/导出）→ 200。**不改变已保存凭据**（要让新密钥生效须再保存 JWT 凭据）。
- 响应 200：`{"ok": true, "data": {"public_key": "-----BEGIN PUBLIC KEY-----\n…\n-----END PUBLIC KEY-----"}}`（不返回私钥）。
- 错误：写盘失败 500 `QWEATHER_CREDENTIAL_IO_FAILED`「凭据写入失败，未改动」；守卫 503/403/401。

#### POST /admin/api/qweather-credentials

- 守卫：`require_write`（`X-Requested-With: kindle-admin` + 登录会话；503/403/401 同现有写接口）。
- 请求：`Content-Type: application/json`，体 `{"auth_type": "apikey|jwt", "api_host": "...", ...}`：`auth_type` 缺省/空按 `apikey`；apikey 带 `key`（可缺省/空 = 保持已保存 KEY）；jwt 带 `kid`/`iss`/`sub`/`private_key`（`private_key` 留空 = 使用已生成密钥对 `qweather_jwt_keypair.json`，无密钥对再用已保存私钥；提供私钥时同时写入密钥对文件；`kid`/`iss`/`sub` 必填回显）；`api_host` 必填；切换认证方式时必须提供新方式的凭据（不跨方式沿用）；请求体 >2048 字节或非 JSON 对象 → 400 `QWEATHER_CREDENTIAL_INVALID`（「请求体须为不超过 2048 字节的 JSON 对象」）。
- 处理：`validate_credentials`/`validate_jwt_credentials` → 失败 400 `QWEATHER_CREDENTIAL_INVALID`（details 逐字段，原凭据不变、不触发拉取）→ `save_credentials`（原子写 + 热替换）→ `service.refresh_weather_warning(timeout=6.0)` 即时拉取（独立 try，失败不回滚保存）→ 200。
- 响应 200：

```json
{"ok": true, "data": {"credential_source": "saved", "has_key": true, "api_host": "abcxyz.qweatherapi.com", "refreshed": true, "warning": {"ok": true, "at": "2027-01-02T02:00:00+00:00", "error": "", "enabled": true}}}
```

| 字段 | 说明 |
|---|---|
| `credential_source` / `auth_type` / `has_key` / `has_private_key` / `kid` / `iss` / `sub` / `public_key` / `api_host` | 同 GET（保存后为 `saved`） |
| `refreshed` | 本次即时拉取是否成功（`weather_warning.refresh().ok`；失败为 false，保存已生效） |
| `warning` | 拉取后的 `weather_warning.health()` 快照 |

- 错误码：400 `QWEATHER_CREDENTIAL_INVALID`（details，field ∈ `auth_type`/`key`/`kid`/`iss`/`sub`/`private_key`/`api_host`）；500 `QWEATHER_CREDENTIAL_IO_FAILED`「凭据写入失败，未改动」；守卫 503/403/401。
- 安全：响应/日志不含 key 与私钥；保存串行（模块锁）；不写 settings.json、不改 `settings_version`。

### 4.3 拉取时机（`service.py` 接入）

- **`_refresh_weather`**（天气成功后）：在 aqi 获取并写回 `_weather/_aqi/_weather_at/_last_error`、记 log 之后 → `self._refresh_weather_warning()`（独立 try，永不抛出）→ 再 `health_history.record(self.sources_health())`（快照含 warning）→ 启动 ics 线程（现状）。天气拉取失败提前 return 时不拉预警（下拍重试）。
  - `_refresh_weather_warning(timeout=8.0)`：`langs = ["zh"] + (["en"] if weather_warning.english_requested() else [])`；`weather_warning.refresh(self.config["latitude"], self.config["longitude"], self.config["timezone"], langs, timeout=timeout)`；任何异常仅 `log.warning`。
- **`_sync_weather`**（城市变更）：`apply_settings` 在 `location_was_changed` 为真时先 `weather_warning.reset_city()`（无论后续天气成败，旧城市预警不残留），再 `_sync_weather`；`_sync_weather` 在 aqi 获取后追加 `self._refresh_weather_warning(timeout=min(4.0, remaining))`（独立 try）。`_sync_weather` 返回值/异常语义不变。
- **保存凭据**：`POST /admin/api/qweather-credentials` 成功后调 `service.refresh_weather_warning(timeout=6.0)`（公开方法，封装 `_refresh_weather_warning`），使用当前 `config` 坐标/时区，不依赖 `_weather` 是否已载入。
- **首次英文**：`get_payload("en")` 开头 `first = weather_warning.note_language_requested("en")`；若 `first` 且 en 桶从未尝试 → 同步 `weather_warning.refresh(lat, lon, tz, ["en"], timeout=3.0)`（独立 try；超时/失败即回退 zh 原文）；后续节拍由 `english_requested()` 纳入 en。
- **健康快照**：`sources_health()` 顺序 `weather, aqi, quote, ics, warning`（`{"id": "warning", **weather_warning.health()}`）；`sources_history()` 换算循环不变（warning 无值）。

### 4.4 载荷字段 `weather_warning`

- `payload["weather_warning"]`：list（可为空 `[]`）；元素 8 字段（§3.2），已按 §3.2 排序（`[0]`=最高级）。
- `data_mod.build_payload(..., warning: list[dict] | None = None)` 新增可选关键字参数（默认 None → `[]`，旧调用/测试夹具兼容）；返回 `"weather_warning": list(warning or [])`。
- `get_payload(lang)`：`now = datetime.now(ZoneInfo(tz))`；`warnings = weather_warning.current(lang, now)`；传入 `build_payload`；`lang=="en"` 时 `localize_payload` 不改写 `weather_warning`（已取 en 桶或 zh 回退；`ui_lang="en"` 由现有逻辑写入）。
- **指纹**：`data_fingerprint(payload)` 现有逻辑自动包含 `weather_warning` → 预警内容变化（新增/升级/过期/清空）使指纹变化、分区缓存失效与 ETag 轮转；`weather_alerts` 字段与逻辑不变。
- 接口可见：`/api/v1/dashboard.json`（含 `?lang=en`）返回新字段；`/api/v1/dashboard.env` 机制不变（不嵌 payload）；接口阅读页不新增预警区块（非目标）。

### 4.5 页眉备注置顶（`server/render/pages/common.py` `render_header`）

- 现有顺序：`notes = festivals + [holiday] + ([weather_alerts cool/rain])`（后段受 `show_notes` 控制）→ `notes[:2]` 拼到 `weekday_line` 后。
- 新逻辑（仅在 `show_notes` 为真时）：
  1. `warnings = payload.get("weather_warning") or []`；取首条合法 dict（`level` ∈ 四档）构造 `warning_note`：
     - zh：`LEVEL_ZH = {"blue":"蓝色","yellow":"黄色","orange":"橙色","red":"红色"}`（标题/页眉色名；积木徽标仍用单字 `蓝/黄/橙/红`）；`type` 非空 → `f"{type}{LEVEL_ZH[level]}预警"`，否则 `f"气象{LEVEL_ZH[level]}预警"`；
     - en：`LEVEL_EN = {"blue":"Blue","yellow":"Yellow","orange":"Orange","red":"Red"}` → `f"{LEVEL_EN[level]} warning"`。
  2. 有 `warning_note` → `notes = [warning_note] + notes[:1]`（预警置顶占 1 条，剩 1 条按原顺序取原备注池首条：节日/纪念日优先，其次假期/班休，再次突变提醒）；无预警 → 维持 `notes[:2]` 原逻辑。
  3. 整行 `weekday_line + " · " + " · ".join(notes)`；若预警备注使整行超出左侧可用宽（`show_tabs` 时页签起点−12，否则 `rect.w−12`），对 `warning_note` 尾部逐字截断加「…」直到放下，其他备注项不截不改；判宽用 `style.tracked_width`。
- `show_notes=False`：所有备注（含预警）不显示（沿用现有包裹）。
- 无预警：代码路径与输出与现状逐字节一致（回归断言 `tests/test_system_options.py::test_header_weather_alerts` 等）。
- 无其他字段/布局改动。

### 4.6 天气预警积木渲染（`server/render/pages/warning.py` + `placed` 分发）

- 分发：`placed._system_image` 加

```python
if widget == "weather_warning":
    return warning_page.render_warning(payload, rect, font_path)
```

- `render_warning(payload: dict, rect: Rect, font_path: str) -> Image.Image`（按传入 rect 的 `sx = rect.w / 646` 缩放字号，同现有渲染器惯例；通常为 646×132）：
  - **数据**：`items = [x for x in (payload.get("weather_warning") or []) if isinstance(x, dict) and x.get("level") in LEVEL_ZH]`。
  - **空态**：`not items` → 居中灰字 `style.MID`，字号基准 24：「暂无生效预警」/「No active alerts」（`is_en(payload)`）。
  - **行布局**：`rows = min(2, len(items))`（取 `items[:2]`）；行高 `rect.h // rows`（2 条 = 66、1 条 = 132）；相邻行间 `style.hairline`。
    - **级别徽标**：左侧方框（约 `int(52*sx)` 见方，行内垂直居中）：`orange`/`red` 用 `style.INK` 实心底 + `style.PAPER` 字；`blue`/`yellow` 用 `style.INK` 描边 + `style.INK` 字；文字 zh 单字（蓝/黄/橙/红，基准 26px）或 en「Blue/Yellow/Orange/Red」（基准 15px，过长缩至 ≥11px）。
    - **文案区**：起点 `x0 = int(64*sx) + 8`，可用宽 `rect.w - x0 - 8`：
      - 首行（基准 26px → 下限 17px，先缩字再截断加「…」）：`type` 与 `title`——两者皆非空且 `title` 不以 `type` 开头 → `f"{type} · {title}"`；否则取非空者（`title` 已含 `type` 不重复）。
      - 次行（基准 20px，`style.MID`）：时效——`end_at` 非 null → 中文「至 MM-DD HH:MM」/ 英文「Until MM-DD HH:MM」；仅 `start_at` 非 null → 中文「MM-DD HH:MM 起」/ 英文「From MM-DD HH:MM」；两者皆 null → 省略次行（首行垂直居中）。时间按 ISO 字符串自带的城市时区偏移展示；年份 ≠ 当前城市年份时显示 `YYYY-MM-DD HH:MM`。
    - **溢出**：`extra = len(items) - 2`；`extra > 0` 时在第二行右侧（或次行末尾）绘制 `style.MID` 小字（基准 16px）：「另 N 条」/「+N more」（N=extra）。
  - 不绘制 `sender`、`description`；不新增外观选项。
- 单测断言点：空态中英文案、1/2/3+ 条、四档徽标灰阶与文字、长标题缩字/截断、时效三种形态、缺键/None 容错、payload 无 `weather_warning` 键即空态。

### 4.7 健康状态与 sources 接口

- `weather_warning.health()` 结构 `{"ok": bool, "at": ISO|null, "error": str, "enabled": bool}`：
  - 未配置（none）：`enabled=false, ok=false, at=null, error=""`；
  - 已配置成功：`enabled=true, ok=true, at=最近一次 zh 桶拉取时间(UTC ISO), error=""`；
  - 已配置失败：`enabled=true, ok=false, at=最近一次 zh 桶尝试时间(UTC ISO), error=§3.4 文案`。
- `service.sources_health()` 追加 `{"id": "warning", **weather_warning.health()}`（第五位）；`GET /admin/api/sources` 响应包裹不变：`{"ok": true, "data": {"sources": [weather, aqi, quote, ics, warning]}}`。
- `GET /admin/api/sources/history`：`data.sources` 多 `"warning": [{"at","ok","error","enabled"?}...]`；`data.units` 仍 `{"temp","aqi"}`；无换算逻辑；未配置拍 `{"at","ok":false,"error":"","enabled":false}`。
- **health_history 纳值结论**：纳成败点阵 + 可选 `enabled`；**不纳数值**（无 value/cn_value，不新增折线）；`series()` 结构变化仅加 `warning` 键。
- `en` 桶失败只写日志、不改 `health()`（健康反映 `zh` 桶，即主画面源）。

### 4.8 缓存 / ETag / 指纹影响

| 变化源 | 影响 |
|---|---|
| `weather_warning` 内容变化（新增/升级/过期/清空） | `data_fingerprint` 变化 → 含 header / `weather_warning` 积木的分区重渲染 → ETag 变化 → 设备按现有机制重拉；不含该积木的页面若 header 无预警变化则分区字节不变 |
| 凭据保存 | 不触发 `settings_version` 变化；即时拉取后仅当预警内容变化才引起指纹变化 |
| 城市变更 | `apply_settings` 清预警缓存并重拉；`settings_version` 照现有变化；预警变化入指纹 |
| 积木放置/移动/缩放 | settings 变化照现有；分区键 `weather_warning` 进 `draw_region_keys` → env 变量 `R_{PAGE}_WEATHER_WARNING_{X,Y,W,H,URL,ETAG}` |
| 健康历史 / 凭据文件 | 不进 payload / 指纹，不影响任何渲染缓存 |

## §5 管理端契约（模板 / 前端）

- **健康卡第五行（设备分区）**：`renderSources` 循环遍历 `/admin/api/sources` 数组 → 自动出现第五行；`locale.py` `admin_ui` 增 `source_warning`：zh「天气预警」/ en「Weather alerts」。
- **预警源三态显示**：

| 条件（`item.id === "warning"`） | 徽标 | 附加 |
|---|---|---|
| `enabled === false` | 空样式 + `T.source_off`（未配置） | 行下引导文案 + 凭据表单（§下） |
| `enabled === true && ok === true` | `ok` + `T.source_ok`（正常） | 相对刷新时间（`item.at`；无则 `T.source_never`） |
| `enabled === true && !ok` | `bad` + `T.source_fail`（失败） | 错误文本（截断 80、title 全文；英文按 §3.4 映射） |

  - 现有 `renderSources` 的 `enabled === false` 分支会取 quote 计数（warning 无 `library_count` → 0 → `source_off`）；新代码**显式先判** `item.id === "warning" && item.enabled === false` → `source_off`（不依赖 quote 字段，防未来误判）。
- **凭据表单**（健康卡内新增小节「和风天气凭据」/ "QWeather credentials"，不纳入 settings 脏点与全局保存）：
  - 载入：`GET /admin/api/qweather-credentials` → 展示来源（`saved`「已保存」/ "Saved"；`env`「来自环境变量」/ "From environment variables"；`none`「未配置」/ "Not configured"）与 `api_host` 回填。
  - KEY 输入：`type="password"`、`autocomplete="off"`、**不回填值**；`has_key === true` 时 placeholder「已保存，留空不修改」/ "Saved — leave blank to keep"，否则「填写和风 KEY」/ "QWeather API KEY"。
  - API Host 输入：`type="text"`、placeholder 取 `T.warning_cred_host_ph`（「例如 abcxyz.qweatherapi.com」/ "e.g. abcxyz.qweatherapi.com"）。
  - 保存按钮独立：`POST /admin/api/qweather-credentials`（JSON `{key, api_host}`）；保存成功按响应 `refreshed` 两态 toast——`refreshed === true` → `T.warning_cred_saved_refreshed`「凭据已保存，天气预警已更新」/ "Credentials saved. Weather alerts updated."；`refreshed === false` → `T.warning_cred_saved_failed`「凭据已保存，天气预警暂未拉到」/ "Credentials saved, but weather alerts could not be fetched yet."；并重新拉 `/admin/api/sources` 刷新行内状态；400 按 `error.details` 把 `key`/`api_host` 错因标在对应字段旁；500/网络错误在表单错误框显示错误文案。
  - 未配置引导文案（T 词条，zh/en；措辞 D4 可微调）：zh「还没有配置和风天气。去和风天气控制台注册免费订阅并创建项目，拿到专属 API Host 与 KEY 后填入下方，保存即生效。」/ en "QWeather is not configured. Sign up for the free plan in the QWeather console, create a project, then paste its API Host and KEY below. Saving takes effect immediately."。
- **健康历史点阵**：`renderHistory` 遍历 `series` 键 → 自动出现 `warning` 行（标签 `T.source_warning`）；颜色：`point.enabled === false` → `var(--line)` 中性灰（`<title>` 追加「未配置」/ "Not configured"），否则维持 `point.ok ? 绿 : 红`。`renderLines` 不改（仍 AQI/温度两条）。
- **画布编辑器**：调色板 `palette-system`（`/admin/api/widget-catalog` 驱动）自动出现「天气预警 / Weather alerts」按钮（默认 646×132）；外观面板仅展示「显示边框」（`system_options_catalog` 自动带 `border`）；取消/保存沿用现有脏点模型。
- **i18n**：`locale.py` `admin_ui` 增 `source_warning`、凭据表单/引导/状态/错误词条（zh/en）；`_EXACT`/`_PATTERNS` 增 §3.4 错误与 §2.2 校验文案映射；`_PATTERNS` 增校验动态文案（如接口返回状态码）。

## §6 兼容与部署影响

- **设备端零改动**：`dash.sh` 不改；env 变量沿用 `R_{PAGE}_{REGION}_*` 规则 → 新分区生成 `R_<PAGE>_WEATHER_WARNING_{X,Y,W,H,URL,ETAG}`（POSIX 变量名允许下划线，`dash.sh` 通用循环消费）。
- **路由**：`server/app.py` `_REGION_RE` 放宽为 `^[a-z0-9_-]+$`（仅 `/r/<page>/<region>.png` 的 region 校验；既有 `no-such` 等非法路径仍 404；阅读页/承载页同 URL 自动可用）。
- **旧配置 / 旧版式**：无 `weather_warning` 积木的配置渲染字节不变；未配置凭据时全站画面（含 header）与现状完全一致；旧备份/设置导入不涉及凭据；旧 `health_history.json` 兼容（无 `warning` 键 → 空列表；无 `enabled` 按已配置处理）。
- **新环境变量**：`QWEATHER_KEY`、`QWEATHER_API_HOST`（可选，初始/兜底）；README/部署文档在代码阶段同提交补键名与说明（不含真实值）。
- **凭据保密面**：`data/` 已 `.gitignore`；备份白名单不含凭据（偷带仍 400）；导出 JSON 不含凭据；GET 不回显 KEY；日志/错误/URL 不含 KEY。
- **无新依赖**（现有 requests/Pillow）；无 Docker/compose 变更（data 卷已挂载）。
- **风险与回退**：
  1. 和风账号若仅支持旧版 `/v7/warning/now` 或仅 JWT：只需改 `weather_warning.py` 的请求构造与响应解析（§3.1/§3.2），载荷/渲染/健康不动。
  2. 和风 `lang=en` 对国内预警可能返回中文正文：按「保留原文」处理，不新造翻译；单测 mock 断言请求参数与回退逻辑。
  3. 首次英文请求同步拉取最多 3s：仅每进程每语言一次；失败回退 zh 原文，不影响响应正确性。
  4. 免费订阅配额：zh 每 15 分钟 1 次（96/日）；en 启用后至多 2 次/拍（192/日）；不重试不额外请求。

## §7 变更摘要（结构化）

| 变更类型 | 目标 | 说明 |
|---------|------|------|
| enum_added | §2.1/§3.3 enum-pool §6 | 新增 `warning_level`（blue/yellow/orange/red）、`qweather_credential_source`（saved/env/none）（enum-pool v1.5） |
| field_added | §4.4 payload `weather_warning` | 预警列表字段（8 字段/项、≤10 条、自动入 data_fingerprint） |
| field_added | §2.2 `data/qweather_credentials.json` | 新凭据 JSON 文件（saved > env > none；不入 settings/备份/导出/git） |
| field_added | §2.3 health_history 快照 `enabled` | 可选 bool 透传（旧文件兼容） |
| interface_added | §4.2 `GET /admin/api/qweather-credentials` | 凭据状态读取（不回显 KEY） |
| interface_added | §4.2 `POST /admin/api/qweather-credentials` | 凭据保存（校验 + 原子写 + 热替换 + 即时拉取） |
| interface_changed | §4.7 `GET /admin/api/sources` | `sources` 数组 +warning 第五源 |
| interface_changed | §4.7 `GET /admin/api/sources/history` | `sources` 对象 +warning 键；未配置拍 `enabled=false`；折线不变 |
| interface_changed | §2.1 `GET /admin/api/widget-catalog`（自动） | 系统积木 +`weather_warning`（DESIGN 646×132；options 仅 border） |
| rule_added | §3.2–§3.4 和风出站 ACL | 请求构造、字段/时间/级别映射、过滤排序截断、失败文案 |
| rule_added | §4.5 页眉 notes 置顶 | 有预警 `[最高级备注] + 原首条`；无预警现状 |
| rule_added | §4.6 积木渲染与空态 | 四档徽标/类型/标题/时效/另 N 条/空态 |
| rule_changed | §2.1 `_normalize_block` 白名单 + `_REGION_RE` | 系统积木 id `weather_warning` 放行；region 允许下划线 |

## §8 更新记录

| 版本 | 日期 | 更新说明 |
|------|------|---------|
| v1.4 | 2027-01-02 | JWT 密钥对管理：§2.2 新增 `qweather_jwt_keypair.json` 与 private_key 校验文案；§4.2 GET 加 `public_key`；新增 `POST /admin/api/qweather-credentials/keypair`；POST 保存 private_key 留空用密钥对 |
| v1.3 | 2027-01-02 | 和风认证双支持：§2.2 凭据文件 + `auth_type`/JWT 字段/环境变量/校验；§3.1 认证头 API KEY 或 JWT Bearer；§4.2 GET/POST 契约扩展 auth_type/has_private_key/kid/iss/sub 与 JWT 字段错误码；枚举 `qweather_auth_type`（enum-pool v1.6） |
| v1.2 | 2027-01-02 | 用户拍板级别词：§4.5 标题/页眉 `LEVEL_ZH` 改为色名（蓝色/黄色/橙色/红色）；§4.3 标签注明徽标单字、标题/页眉色名；§4.6 徽标仍单字不变 |
| v1.1 | 2027-01-02 | Gate 1 修复：§5 保存成功 toast 改为 `refreshed` 两态文案（`T.warning_cred_saved_refreshed` / `T.warning_cred_saved_failed`，与 interaction 一致）；§4.6 时效格式统一 `MM-DD HH:MM`（英文 `Until MM-DD HH:MM` / `From MM-DD HH:MM`）；§5 API Host placeholder 对齐 `T.warning_cred_host_ph`；引用 PRD v1.2 / AA v2.3 / enum-pool v1.5 |
| v1.0 | 2027-01-02 | 初版：和风预警出站契约与级别映射、凭据文件/接口与优先级、拉取节拍与语言分桶、payload `weather_warning`、页眉备注置顶、`weather_warning` 积木注册与渲染、健康五源与历史点阵、兼容影响与变更摘要 |

---

### 机械自检（M1–M5）

- M1 章节结构：house 紧凑分节体例（同 api-admin-content-pack），模板映射 1→§1、2→不适用（单聚合根）、3→§2/§3/§5/§6、4→§4（聚合根 settings 沿用；子流程 I/O 见 PRD D2 领域建模）、5→§7、6→§7/§8。✅
- M2 路径格式：管理端接口沿用 `/admin/api/<resource>` house 约定（与全部既有端点一致，偏离通用三段式属 house 惯例）；出站为和风固定路径 `/weatheralert/v1/current/{latitude}/{longitude}`。✅
- M3 枚举引用：`warning_level`、`qweather_credential_source` 均在 enum-pool.md §6（v1.5）有定义、无重复；沿用 `ui_lang`（§3）。✅
- M4 占位符：无 `{按需填写}` / TODO。✅
- M5 变更记录：§7 变更摘要 + §8 更新记录齐备。✅
