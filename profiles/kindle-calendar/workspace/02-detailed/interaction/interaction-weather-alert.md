# 管理端天气预警接入交互增量（weather-alert）

v1.4 / 2027-01-02，继承 interaction-admin-content-pack 与 interaction-quote-library-refresh 的侧栏工作台定稿（docs/v2-design.md §12）。视觉零变更：暖纸 tokens、胶囊按钮、分区头语言全部沿用；本轮只在「设备」分区数据源健康卡内新增预警源行、凭据设置区与点阵一行，并让画布编辑器自动出现「天气预警」积木。

契约依据：api-weather-alert.md v1.4（§4.2 凭据接口 / §4.7 健康 / §4.5 页眉 / §4.6 积木 / §2.1 积木注册）。下文 `T.xxx` 为 `locale.py` `admin_ui` 词条（zh/en 同提交，见 i18n 节）。

## 1. 设备分区：数据源健康卡（#section=device → #card-sources）

```
数据源
● 天气      [正常]   3 分钟前
● AQI       [正常]   3 分钟前
● 一言      [正常]   1 小时前 · 7,684 条  [刷新语料库]
● 日程 ICS  [未配置]
● 天气预警  [未配置]
  还没有配置和风天气。去和风天气控制台注册免费订阅并创建项目，拿到专属 API Host 与 KEY 后填入下方，保存即生效。
  和风天气凭据                         来源：未配置
  KEY        [（password，不回填）           ]
  API Host   [ abcxyz.qweatherapi.com        ]
  [保存凭据]
────────────────────────────────────────────
（折线：AQI / 温度 两条不变）
（点阵：天气 / AQI / 一言 / 日程 ICS / 天气预警 五行）
```

### 1.1 预警源行（.source-row 第五行）

- `/admin/api/sources` 返回第五项 `{id:"warning", ok, at, error, enabled}`，`renderSources` 循环自动多出一行；名称取 `T.source_warning`。
- 三态（`renderSources` 对 `item.id === "warning"` **先判** `enabled === false`，不走 quote 的 `library_count` 分支）：

| 条件 | 徽标（.badge） | 右侧文本 | 行下附加 |
|---|---|---|---|
| `enabled === false` | 空样式 + `T.source_off`（未配置） | **不显示**（隐藏 `when`，不显示「从未刷新」） | 引导文案 + 凭据表单（见 §2） |
| `enabled && ok` | `ok` + `T.source_ok`（正常） | `relTime(item.at)`（无则 `T.source_never`） | — |
| `enabled && !ok` | `bad` + `T.source_fail`（失败） | `relTime(item.at)`（无则 `T.source_never`） | 灰字错误摘要 `.source-error`（截 80 字符，`title` 全文；英文按 zh 原文映射 `T.warning_err_*`，未命中显示原文） |

- 轮询沿用 `refreshSources()` 30 秒节拍 + `visibilitychange`；不新增请求节拍。

### 1.2 健康历史点阵（#sources-history）

- `renderHistory` 遍历 `/admin/api/sources/history` 的 `sources` 键自动多出 `warning` 行（标签 `T.source_warning`，48 格点阵、14px 高不变）。
- 颜色：无该拍点 → `var(--line)`（现状）；`point.enabled === false` → `var(--line)` 中性灰，`<title>` 显示 `point.at + " · " + T.warning_history_off`（不误报失败）；否则沿用 `point.ok ? 绿 : 红`，`<title>` 追加 `point.error`。
- `#sources-lines` 折线区不改（仍 AQI / 温度两条；`data/verify_admin_ui.cjs` 的 `.sl-row == 2` 断言不变）。

## 2. 凭据设置区（#qweather-cred，位于 #sources-body 与 #sources-lines 之间）

DOM 结构（放入 #card-sources，data-section 沿用 device）：

- `#qweather-cred`（常驻不隐藏；凭据状态未加载前来源文本显示 `—`）
  - `.qweather-cred-head`：`h3`（`T.warning_cred_h3`）+ `#qweather-source`（来源标注）+ `#qweather-edit`（切换按钮，`T.warning_cred_edit` / 展开时 `T.warning_cred_close`，仅已配置时出现）
  - `#qweather-guide`（`p.muted`，仅 `credential_source === "none"` 显示；`T.warning_cred_guide`）
  - `#qweather-env-hint`（`p.muted`，仅 `credential_source === "env"` 显示；`T.warning_cred_env_hint`）
  - `#qweather-form`
    - `.qweather-auth` 认证方式：`span.qweather-auth-label`（`T.warning_cred_auth_type`）+ 胶囊分段 `#qweather-auth-types`（`.radios`），`input[name="qweather-auth"]` 两档：`apikey`（`T.warning_cred_auth_apikey`「API KEY」）/ `jwt`（`T.warning_cred_auth_jwt`「JWT」）；默认 `apikey`；`label:has(input:checked)` 高亮当前档，radio 保持原生（`width:auto` 不换行）；切换仅显隐下方字段组
    - `#qweather-apikey-fields`（API KEY 方式显示）：`label.field` KEY：`#qweather-key`（`type="password"`、`maxlength="128"`、`autocomplete="off"`、`data-field="key"`）
    - `#qweather-jwt-fields`（JWT 方式显示，默认 hidden，发丝线小面板）：`p#qweather-jwt-hint`（`T.warning_cred_jwt_hint`）；`.qweather-pubkey-head`（`T.warning_cred_pubkey_label` + `.qweather-pubkey-actions`：`#qweather-pubkey-copy`（`T.warning_cred_pubkey_copy`，无公钥隐藏）+ `#qweather-keypair-gen`（`T.warning_cred_keypair_gen`））；`.qweather-pubkey-row`：`pre#qweather-pubkey`（等宽只读展示当前公钥，无则隐藏）+ `span#qweather-pubkey-empty`（`T.warning_cred_pubkey_empty`，有公钥隐藏）；`.qweather-jwt-id` 三列网格：`#qweather-kid`（`maxlength="64"`、`data-field="kid"`）、`#qweather-iss`（`maxlength="10"`、`data-field="iss"`）、`#qweather-sub`（`maxlength="64"`、`data-field="sub"`）；`#qweather-private-key`（`textarea rows=3`、`autocomplete="off"`、`spellcheck="false"`、`data-field="private_key"`、`T.warning_cred_private_key`，placeholder 取 `T.warning_cred_private_key_ph` / `T.warning_cred_private_key_saved_ph`；可留空使用服务器已生成/已保存的私钥）
    - `label.field` API Host：`#qweather-host`（`type="text"`、`maxlength="253"`、`autocomplete="off"`、`data-field="api_host"`、placeholder 取 `T.warning_cred_host_ph`「例如 abcxyz.qweatherapi.com」/ "e.g. abcxyz.qweatherapi.com"）
    - `#qweather-cred-error`（`aria-live="polite"`，默认 `hidden`）
    - `#qweather-save`（`button.btn` 描边次按钮，非主按钮；`T.warning_cred_save`）

### 2.1 来源标注与表单显隐（默认策略）

| `credential_source` | `#qweather-source` | 引导 / 提示 | 表单默认 | `#qweather-edit` |
|---|---|---|---|---|
| `none` | `T.warning_cred_source_none`（未配置） | 引导可见（env 提示隐藏） | **展开**（不可收起） | 隐藏 |
| `saved` | `T.warning_cred_source_saved`（已保存）· 认证方式（`API KEY`/`JWT`）· `api_host` | 均隐藏 | **收起** | 显示「修改凭据」；点击展开→文案变「收起」 |
| `env` | `T.warning_cred_source_env`（来自环境变量）· 认证方式 · `api_host` | env 提示可见（引导隐藏） | **收起** | 同上 |

- 认证方式 radio 按 `data.auth_type` 预选（`saved`/`env` 的认证方式；`none` 默认 `apikey`）；切到 `jwt` 显示 JWT 字段组、隐藏 KEY 字段，切回 `apikey` 反之。
- KEY 输入框与私钥 textarea **永不由服务端/轮询回填**；placeholder 规则：`credential_source === "saved" && has_key` → `T.warning_cred_key_saved_ph`（「已保存，留空不修改」）；否则 `T.warning_cred_key_ph`（「填写和风 KEY」）；私钥同理（`has_private_key` → `T.warning_cred_private_key_saved_ph` / `T.warning_cred_private_key_ph`）。
- `kid` / `iss` / `sub` 非机密，`loadCredentials()` 时回填（未配置为空）；API Host 输入框：`loadCredentials()` 时回填 `api_host`（未配置为空）；**30 秒轮询不回写输入框**（避免打断编辑）。

### 2.1.1 JWT 公钥展示与生成（`#qweather-jwt-fields` 内）

- **当前公钥**：`loadCredentials()` 返回的 `public_key` 由 `renderQweatherPubkey()` 渲染——有值：`pre#qweather-pubkey` 显示（等宽、可滚动），`#qweather-pubkey-copy` 显示，空态文案隐藏；无值：显示 `#qweather-pubkey-empty`，复制按钮隐藏。
- **复制公钥**：点 `#qweather-pubkey-copy` → `navigator.clipboard.writeText`（非安全上下文回退 `textarea + execCommand`）→ toast `T.warning_cred_pubkey_copied`。
- **生成新密钥对**：点 `#qweather-keypair-gen`（已有公钥时先 `window.confirm(T.warning_cred_keypair_confirm)` 提示旧公钥将失效）→ `POST /admin/api/qweather-credentials/keypair` → 按钮「生成中…」→ 200 后用返回 `public_key` 刷新公钥显示、清空私钥 textarea、toast `T.warning_cred_keypair_done`；失败在 `#qweather-cred-error` 显示错误。生成不自动保存凭据（仍需填 kid/iss/sub 并点保存）。

### 2.2 加载时机（loadCredentials）

- `loadSettings()` 末尾调用一次 `loadCredentials()`（登录后/刷新页面进入工作台即拉取；`GET /admin/api/qweather-credentials`）。
- 保存成功后再次调用 `loadCredentials()` + `refreshSources()`。
- 30 秒 `refreshSources` 轮询只刷 `/admin/api/sources` 与 `/history`，不重新填表单。
- 加载失败（非 401/503）：`#qweather-source` 显示 `T.status_unavailable`，表单保持隐藏，下次 `loadSettings`/可见性刷新恢复（不阻塞健康卡其余内容）。

### 2.3 保存流程（saveCredentials）

1. 点击 `#qweather-save` → 按钮禁用 + 文案 `T.warning_cred_saving`（「保存中…」）；清空旧错误（`.bad`、`.field-error`、`#qweather-cred-error`）。
2. 取当前认证方式 `authType`（radio 选中值）；`payload = {auth_type: authType, api_host}`：`apikey` 加 `key`，`jwt` 加 `kid`/`iss`/`sub`/`private_key`；`api("POST", "/admin/api/qweather-credentials", payload)`（`api()` 自动带 `X-Requested-With` 与 JSON Content-Type）。
3. **成功 200**：
   - `refreshed === true` → toast `T.warning_cred_saved_refreshed`（「凭据已保存，天气预警已更新」）；
   - `refreshed === false` → toast `T.warning_cred_saved_failed`（「凭据已保存，天气预警暂未拉到」），健康卡预警行随即显示失败 + 错误（数据来自 `warning` 或随后 `refreshSources`）；
   - 清空 `#qweather-key` 与 `#qweather-private-key` 值（安全：不回显、不留存）；`await loadCredentials()` → 来源变「已保存」、表单收起；`await refreshSources()` 刷五行与点阵；
   - 按钮恢复可点 + 文案恢复。
4. **失败 400 `QWEATHER_CREDENTIAL_INVALID`**：
   - `error.details` 逐条映射到字段：`key`→`#qweather-key`、`api_host`→`#qweather-host`、`kid`→`#qweather-kid`、`iss`→`#qweather-iss`、`sub`→`#qweather-sub`、`private_key`→`#qweather-private-key`（限定在 `#qweather-cred` 内查询，避免与 settings 全局 `data-field` 冲突）；输入加 `.bad`，输入后插入 `.field-error`（`item.message`，已由后端 `_request_lang()` 本地化）；`auth_type` 等未映射字段错误只进顶部错误框；
   - `#qweather-cred-error` 显示首条 message（无 details 显示 `error.message`），`hidden=false`，`aria-live` 播报；
   - **输入值保留**供修正；已保存凭据与来源标注不变；按钮恢复。
5. **失败 500 `QWEATHER_CREDENTIAL_IO_FAILED` / 网络错误**：`#qweather-cred-error` 显示 `error.message`（或 `T.save_failed`）；输入值保留；按钮恢复；不改变来源标注。
6. 401/503（ADMIN_AUTH_REQUIRED / ADMIN_DISABLED）：沿用 `api()` 全局处理（跳登录/禁用视图），表单不再自行提示。

## 3. 画布编辑器（既有，无新增交互控件）

- 调色板 `#palette-system`（`/admin/api/widget-catalog` 驱动）自动出现「天气预警 / Weather alerts」按钮（默认 646×132）；点击/拖放、吸附、缩放、z 序、方向键微调、取消恢复草稿全部沿用现有系统积木行为；每页最多一块（已有该积木后再添加沿用现有禁用/提示行为）。
- 选中该积木时外观面板只显示「显示边框」开关（`border`，默认关；`system_options_catalog` 自动带出）；无其他专属选项，无数据配置。
- 保存走既有全局保存（`POST /admin/api/settings/save`）：提交的 `pages[].layout` 含 `{widget:"weather_warning", id:"weather_warning", x, y, w, h, z, options?}`；脏点沿用 `blocks` 分区；校验错误沿用现有 `showErrors` 展示。

## 4. 设备画面状态（服务端渲染，验收/像素断言口径，详见 api §4.5/§4.6）

- **预警积木**（仅放置后出现）：空态（无预警 / 未配置 / 失败无旧数据 / 旧数据全过期）居中灰字「暂无生效预警」/「No active alerts」；有预警按级别降序展示前 2 条（四档徽标 + 类型·标题 + 时效「至 MM-DD HH:MM」/「Until MM-DD HH:MM」）+ 第 2 条尾部「另 N 条」/「+N more」。
- **页眉备注行**（`show_notes=true` 时）：有预警 → 最高级短备注置顶 + 原备注池首条（总 2 条；中文「大风蓝色预警」/英文「Orange warning」）；无预警 → 与现状完全一致；`show_notes=false` → 全部备注隐藏。无新增可交互控件。
- **管理端预览**：预览与草稿预览为整页图，自然包含新积木与页眉变化，无需新控件。

## 5. Action ↔ 契约对齐表

| Action | 控件 / 触发 | 契约接口 | 请求 | 成功 | 失败 |
|---|---|---|---|---|---|
| `loadCredentials` | `loadSettings()` 末尾 / 保存成功后 | `GET /admin/api/qweather-credentials`（§4.2） | — | 填 `credential_source`/`api_host`/KEY placeholder，表单显隐按 §2.1 | 401/503 全局；其余来源显示 `T.status_unavailable`，表单隐藏 |
| `saveCredentials` | `#qweather-save` 点击 | `POST /admin/api/qweather-credentials`（§4.2） | JSON `{key, api_host}`（`key` 可空=保持已保存 KEY） | 200 `{credential_source:"saved", has_key:true, api_host, refreshed, warning}` → toast + 清 KEY + reload + 刷 sources | 400 `QWEATHER_CREDENTIAL_INVALID` details→字段级；500 `QWEATHER_CREDENTIAL_IO_FAILED`→错误框；401/503 全局 |
| `refreshSources` | 30s 轮询 / 可见性变化 / 保存后 | `GET /admin/api/sources`（§4.7） | — | 渲染五行（warning 三态按 §1.1） | `T.status_unavailable`（现有） |
| `refreshHistory` | 30s 轮询 / 可见性变化 / 保存后 | `GET /admin/api/sources/history`（§4.7） | — | 点阵含 warning 行（enabled 灰按 §1.2），折线仍 2 行 | 清空点阵/折线容器（现有） |
| `loadWidgetCatalog` | 打开画布编辑器（现有） | `GET /admin/api/widget-catalog`（§2.1 自动） | — | `system` 数组含 `weather_warning`（DESIGN 646×132、options 仅 border） | 现有 |
| `saveLayout` | 全局「保存」（现有） | `POST /admin/api/settings/save`（§2.1） | settings，`pages[].layout` 可含 `widget=weather_warning, id=weather_warning` | 现有保存流程；`weather_warning` 分区进 env | 现有 `SETTINGS_VALIDATION_FAILED` 展示 |
| `renderWarningRegion` | 设备/预览拉分区 | `GET /r/<page>/weather_warning.png`（可带 `?lang=en`） | — | PNG（空态/有预警/溢出） | 缺积木/未知区域 404 现有 |
| `readPayload` | 设备 / 接口阅读原始数据 | `GET /api/v1/dashboard.json`（可带 `?lang=en`） | — | `weather_warning` 列表（8 字段/项） | 现有 |

> 对齐核对：请求/响应字段与 api-weather-alert.md §4.2（`key`/`api_host`；`credential_source`/`has_key`/`api_host`/`refreshed`/`warning`）、§4.7（`sources[].id=warning`、history `sources.warning`）、§2.1（`widget=weather_warning`、`SYSTEM_LABELS`）逐一一致；本模块无其他新增接口。

## 6. 状态 / 空态 / 错误 / 引导总表

| 场景 | 界面表现 |
|---|---|
| 未配置（none） | 行「未配置」无时间无错误；引导文案可见；表单展开；来源「未配置」；KEY placeholder「填写和风 KEY」；API Host 空 + 占位示例 |
| 环境变量来源（env） | 行按健康显示正常/失败；来源「来自环境变量 · host」；env 提示可见；表单默认收起；KEY placeholder「填写和风 KEY」（留空提交 → 400「KEY 须为 1–128 位可见字符」） |
| 已保存（saved） | 来源「已保存 · host」；表单默认收起，可点「修改凭据」展开；KEY placeholder「已保存，留空不修改」；留空仅改 Host 可保存 |
| 保存中 | 保存按钮禁用 +「保存中…」；可重复点击被阻止 |
| 保存成功（refreshed=true） | toast「凭据已保存，天气预警已更新」；KEY 清空；表单收起；五行/点阵刷新，预警行「正常」 |
| 保存成功（refreshed=false） | toast「凭据已保存，天气预警暂未拉到」；表单收起；预警行显示「失败」+ 错误摘要（凭据已保存） |
| 保存 400 校验失败 | 字段级 `.field-error` + 输入 `.bad`；错误框显示首条并 aria-live 播报；输入保留；原来源标注不变 |
| 保存 500 / 网络错误 | 错误框显示后端 message / `T.save_failed`；输入保留；按钮恢复 |
| 加载凭据失败 | 来源显示 `T.status_unavailable`；表单隐藏；健康卡其余照常 |
| 健康卡加载失败 | 现有 `T.status_unavailable`（#sources-body） |
| 历史空白/未配置拍 | 灰点 + title「未配置」；无红点误报 |
| 编辑输入 vs 轮询 | 30s 轮询不覆盖 KEY/API Host 输入值，不自动收起/展开表单 |

## 7. 移动端与无障碍

- <768px：`.qweather-cred` 随卡片单列排布；KEY / API Host 输入框占满可用宽（沿用 `.field` 竖排）；保存按钮右对齐或全宽（沿用现有卡片按钮换行手法）；引导文案自动换行。
- 无障碍：`#qweather-cred-error` `aria-live="polite"`；输入框通过 `aria-describedby` 关联其 `.field-error`（有错误时）或 env 提示；来源标注为纯文本；引导文案为可读段落；焦点环沿用现有 input/btn 样式；无 emoji/感叹号堆叠（ER-04）。

## 8. i18n 词条（zh/en 同提交）

### 8.1 `locale.py` `admin_ui`（前端 T 词条）

| Key | zh | en |
|---|---|---|
| `source_warning` | 天气预警 | Weather alerts |
| `warning_cred_h3` | 和风天气凭据 | QWeather credentials |
| `warning_cred_source_saved` | 已保存 | Saved |
| `warning_cred_source_env` | 来自环境变量 | From environment variables |
| `warning_cred_source_none` | 未配置 | Not configured |
| `warning_cred_guide` | 还没有配置和风天气。去和风天气控制台注册免费订阅并创建凭据（选 API KEY 或 JWT，并在「选择启用的 API」里启用天气预警 API），拿到专属 API Host 与凭据后填入下方，保存即生效。 | QWeather is not configured. Sign up for the free plan in the QWeather console and create a credential (choose API KEY or JWT; under enabled APIs make sure the Weather Alert API is enabled). Paste its API Host and credentials below — saving takes effect immediately. |
| `warning_cred_env_hint` | 当前使用环境变量中的凭据；保存后将改用此处填写的值。 | Currently using credentials from environment variables. Saving here will replace them. |
| `warning_cred_auth_type` | 认证方式 | Authentication |
| `warning_cred_auth_apikey` | API KEY | API KEY |
| `warning_cred_auth_jwt` | JWT | JWT |
| `warning_cred_kid` | 凭据 ID（kid） | Credential ID (kid) |
| `warning_cred_iss` | 开发者 ID（iss，Q 开头） | Developer ID (iss, Q-prefixed) |
| `warning_cred_sub` | 项目 ID（sub） | Project ID (sub) |
| `warning_cred_private_key` | Ed25519 私钥（PEM） | Ed25519 private key (PEM) |
| `warning_cred_private_key_ph` | 留空即使用服务器已生成的私钥；粘贴已有私钥可覆盖 | Uses the generated key — or paste an existing Ed25519 private key to override |
| `warning_cred_private_key_saved_ph` | 已保存，留空不修改 | Saved — leave blank to keep |
| `warning_cred_jwt_hint` | 在和风控制台创建 JSON Web Token 凭据时上传下方公钥，然后填写凭据 ID / 开发者 ID / 项目 ID。私钥只保存在服务器，无需粘贴。 | Create a JSON Web Token credential in the QWeather console, upload the public key below, then enter its Credential ID / Developer ID / Project ID here. The private key stays on this server — no need to paste it. |
| `warning_cred_pubkey_label` | 公钥（复制到和风控制台） | Public key (upload to the QWeather console) |
| `warning_cred_pubkey_empty` | 尚未生成密钥对——点击「生成新密钥对」 | No key pair yet — click Generate new key pair |
| `warning_cred_pubkey_copy` | 复制公钥 | Copy public key |
| `warning_cred_pubkey_copied` | 已复制公钥 | Public key copied |
| `warning_cred_keypair_gen` | 生成新密钥对 | Generate new key pair |
| `warning_cred_keypair_generating` | 生成中… | Generating… |
| `warning_cred_keypair_done` | 已生成新密钥对，请把公钥复制到和风控制台 | New key pair generated — copy the public key to the QWeather console |
| `warning_cred_keypair_fail` | 生成密钥对失败 | Could not generate a key pair |
| `warning_cred_keypair_confirm` | 生成新密钥对会替换当前密钥对。若已有 JWT 凭据在用旧公钥，需要在和风控制台重新上传新公钥并保存凭据。继续？ | Generating a new key pair replaces the current one. If a JWT credential already uses the old public key, upload the new public key in the QWeather console and save the credentials again. Continue? |
| `warning_cred_key` | KEY | KEY |
| `warning_cred_key_ph` | 填写和风 KEY | QWeather API KEY |
| `warning_cred_key_saved_ph` | 已保存，留空不修改 | Saved — leave blank to keep |
| `warning_cred_host` | API Host | API Host |
| `warning_cred_host_ph` | 例如 abcxyz.qweatherapi.com | e.g. abcxyz.qweatherapi.com |
| `warning_cred_save` | 保存凭据 | Save credentials |
| `warning_cred_saving` | 保存中… | Saving… |
| `warning_cred_edit` | 修改凭据 | Change credentials |
| `warning_cred_close` | 收起 | Close |
| `warning_cred_saved_refreshed` | 凭据已保存，天气预警已更新 | Credentials saved. Weather alerts updated. |
| `warning_cred_saved_failed` | 凭据已保存，天气预警暂未拉到 | Credentials saved, but weather alerts could not be fetched yet. |
| `warning_history_off` | 未配置 | Not configured |
| `warning_err_auth` | 和风凭据无效，请检查 KEY / JWT 凭据与 API Host | QWeather credentials are invalid. Check the KEY / JWT credential and API Host. |
| `warning_err_rate` | 和风接口请求过于频繁 | QWeather rate limit reached. Try again later. |
| `warning_err_status` | 和风预警接口返回 {status} | QWeather alert API returned {status} |
| `warning_err_net` | 和风预警接口连接失败 | Could not reach the QWeather alert API |
| `warning_err_parse` | 和风预警数据解析失败 | Could not parse the QWeather alert response |
| `warning_err_host` | 和风 API Host 无效 | QWeather API Host is invalid |

复用既有：`source_ok` 正常 / OK、`source_fail` 失败 / Failed、`source_off` 未配置 / Not configured、`source_never` 从未刷新 / Never refreshed、`save_failed` 保存失败 / Save failed、`status_unavailable` 状态不可用 / Status unavailable。

### 8.2 `locale.py` `_EXACT` / `_PATTERNS`（后端 translate_message：校验与健康错误）

- `_EXACT`：`KEY 须为 1–128 位可见字符` → "The KEY must be 1–128 visible characters"；`API Host 须为和风专属域名（*.qweatherapi.com）` → "API Host must be a QWeather host (*.qweatherapi.com)"；`请求体须为不超过 2048 字节的 JSON 对象` → "Request must be a JSON object of at most 2048 bytes"；`凭据写入失败，未改动` → "Could not save credentials. Nothing was changed"；`认证方式须为 API KEY 或 JWT` → "Authentication must be API KEY or JWT"；`凭据 ID 须为 1–64 位可见字符` / `开发者 ID 须为 Q 开头的 10 位字符` / `项目 ID 须为 1–64 位可见字符` / `私钥须为 Ed25519 PEM 私钥` 及 §8.1 六条 `warning_err_*` 的中文原文 → 对应英文。
- `_PATTERNS`：`^和风预警接口返回 (\d+)$` → `QWeather alert API returned {0}`。
- 前端健康卡错误摘要映射：`admin.html` 内建 zh 原文 → `T.warning_err_*` 小表（含前缀匹配「和风预警接口返回 N」），未命中显示原文。

### 8.3 渲染层文案（设备 PNG，沿用 schedule.py 内联先例，不入 admin_ui）

- zh：`暂无生效预警`、`另 N 条`、`至 {MM-DD HH:MM}`、`{MM-DD HH:MM} 起`、积木徽标级别词 `蓝/黄/橙/红`（单字）、标题/页眉级别词 `蓝色/黄色/橙色/红色`（色名）、页眉 `{type}{级别}预警`（type 空 `气象{级别}预警`，如「大风橙色预警」）。
- en：`No active alerts`、`+N more`、`Until {MM-DD HH:MM}`、`From {MM-DD HH:MM}`、级别词 `Blue/Yellow/Orange/Red`、页眉 `{Level} warning`。
- 积木名称/边框选项来自 `layout.py` `SYSTEM_LABELS`（天气预警 / Weather alerts）与通用 `border`（显示边框 / Show border），不在 admin_ui 重复定义。

## 9. E2E 断言点（ui 脚本同提交更新）

现有脚本改动：`tests/ui_admin_refinement.cjs` 健康卡段（~L283–297）的 `historyPayload.data.sources` 增 `warning: [{at:at(3),ok:false,error:'',enabled:false},{at:at(2),ok:true,error:''},{at:at(1),ok:false,error:'和风预警接口连接失败'}]`，`.sources-history .sh-row` 预期由 4 改 5；`data/verify_admin_ui.cjs` 的 `.sources-lines .sl-row == 2` 保持。新增（可入 `tests/ui_admin_refinement.cjs` 或独立脚本）：

1. **未配置态**：路由 stub `/admin/api/sources` 返回 `{ok:true,data:{sources:[…既有四源…, {id:"warning", ok:false, at:null, error:"", enabled:false}]}}`，`/admin/api/qweather-credentials` 返回 `{ok:true,data:{credential_source:"none", has_key:false, api_host:""}}`；`tab('device')` 后断言：第五行文本含「天气预警」与 badge「未配置」；引导 `#qweather-guide` 可见；`#qweather-form` 可见且 `#qweather-key` type=password；`#qweather-host` 为空；无「从未刷新」文本；`#qweather-edit` 隐藏。
2. **saved 态显隐**：GET 返回 `{ok:true,data:{credential_source:"saved", has_key:true, api_host:"abcxyz.qweatherapi.com"}}` → 来源含「已保存」与 host；引导隐藏；表单默认隐藏；点 `#qweather-edit` 后表单可见、按钮文案变「收起」；`#qweather-key` 值为空、placeholder 命中「已保存，留空不修改」；`#qweather-host` 回填 host。
3. **env 态**：GET 返回 `{ok:true,data:{credential_source:"env", has_key:true, api_host:"abcxyz.qweatherapi.com"}}` → 来源「来自环境变量」；`#qweather-env-hint` 可见；表单默认收起。
4. **保存成功**：stub POST 200 `{ok:true,data:{credential_source:"saved", has_key:true, api_host:"abcxyz.qweatherapi.com", refreshed:true, warning:{ok:true,at:"…",error:"",enabled:true}}}`；填 KEY+Host 点保存 → 断言请求 method=POST、URL 后缀 `/admin/api/qweather-credentials`、JSON body `{key, api_host}`、带 `X-Requested-With: kindle-admin`；toast 命中「凭据已保存，天气预警已更新」；`#qweather-key` 值被清空；`/admin/api/sources` 被重新请求；来源变「已保存」、表单收起。保存中态（stub 延迟）断言按钮 disabled +「保存中…」。
5. **保存成功但拉取失败**：POST 200 `{ok:true,data:{credential_source:"saved", has_key:true, api_host:"abcxyz.qweatherapi.com", refreshed:false, warning:{ok:false,error:"和风预警接口连接失败",enabled:true,at:"…"}}}` → toast 命中「凭据已保存，天气预警暂未拉到」；随后 sources 刷新后预警行 badge「失败」+ 错误摘要。
6. **400 字段错误**：POST 400 `{ok:false,error:{code:"QWEATHER_CREDENTIAL_INVALID",message:"…",details:[{field:"api_host",code:"QWEATHER_CREDENTIAL_INVALID",message:"API Host 须为和风专属域名（*.qweatherapi.com）"}]}}` → `#qweather-host` 有 `.bad`、紧邻 `.field-error` 文案命中；错误框可见；KEY 输入值保留；来源标注不变。
7. **500**：POST 500 `{ok:false,error:{code:"QWEATHER_CREDENTIAL_IO_FAILED",message:"凭据写入失败，未改动"}}` → 错误框显示「凭据写入失败，未改动」；按钮恢复可点、文案「保存凭据」。
8. **点阵颜色**：`historyPayload` 含 warning 三拍（enabled:false / ok:true / ok:false）→ 第五 `.sh-row` 存在且标签命中「天气预警」；三格 rect fill 分别为 `var(--line)`、绿、红（或对应属性断言）；第 1 格 `<title>` 含「未配置」。
9. **中英切换**：切 en（Cookie/`?lang=en`）重载 → 第五行「Weather alerts」、按钮「Save credentials」、引导/占位/en 错误文案命中英文。
10. **画布编辑器**：打开编辑器 → `#palette-system` 含「天气预警」按钮；点击添加 → 画布出现 `#stage .block[data-block-id="weather_warning"]`（系统积木 id=widget 既有规则）；选中后外观面板仅「显示边框」一项；保存 → 拦截 `POST /admin/api/settings/save` 断言提交 layout 含 `{widget:"weather_warning", id:"weather_warning"}`。
11. **移动端 390px**：设备分区凭据表单字段与按钮不溢出（可沿用现有盒子几何断言）。
12. **HTTP/像素回归（非浏览器）**：放置积木后 `GET /r/today/weather_warning.png` 200 且内容变化时 ETag 变化；env 含 `R_TODAY_WEATHER_WARNING_*`；payload `weather_warning` 排序/字段断言；空态/有预警像素或墨量断言见 api §4.6 与 PRD 验收。

## 10. 待复核（无人值守默认取值）

| # | 确认项（D4 七项 / 交互默认） | 本次默认 | 说明 |
|---|---|---|---|
| 1 | 模块元信息 | weather-alert；管理端设备分区增量 + 设备画面渲染；业务类型=主数据配置扩展/工具；页面类型=config | 不新增页面/路由 |
| 2 | 查询条件 | 不适用（无列表查询）；健康卡沿用 30s 轮询 | 不加筛选/搜索 |
| 3 | 表格列 | 不适用（行式 .source-row） | 沿用现有健康卡排版 |
| 4 | operList | 不适用（无 operList 机制）；GET=require_session、POST=require_write | 单管理员口令模型 |
| 5 | 表单分组 | 凭据表单 2 字段内联在数据源卡内（<5 字段不弹窗）；独立保存按钮不进全局脏点；未配置默认展开、已配置默认收起 +「修改凭据」切换 | 若希望始终展开可改为常显 |
| 6 | 详情 Card | 不适用（无详情页） | — |
| 7 | 页面类型覆盖 | 不需 hybrid/code 覆盖（画布编辑器为既有 code 态，仅新增积木条目） | — |
| 8 | 保存按钮样式 | 次按钮 `btn` 描边（同 quote 上传，非全局主按钮） | 若要求主按钮可改 `btn primary` |
| 9 | 未配置行时间 | 不显示「从未刷新」（隐藏 `when`） | 与「未配置」语义一致 |
| 10 | 保存后 toast 两态 | refreshed 决定「已更新」/「暂未拉到」两条文案 | 契约已返回 `refreshed` |
| 11 | 轮询与输入 | 30s 轮询不回写 KEY/API Host 输入框；`loadSettings`/保存成功后 `loadCredentials` | 防打断编辑 |
| 12 | KEY 成功后清空 | 保存成功清空 KEY 输入并收起表单（已配置） | 安全默认 |
| 13 | 点阵未配置拍 | 中性灰 +「未配置」tooltip | 契约 `enabled=false` 透传 |
| 14 | 积木外观选项 | 仅通用「显示边框」，无专属选项 | 与 PRD R5.2 一致 |

## 更新记录

| 版本 | 日期 | 更新说明 |
|------|------|---------|
| v1.4 | 2027-01-02 | JWT 密钥对管理：§2 表单加公钥展示/复制/生成新密钥对（§2.1.1）；认证方式改胶囊分段（修复 radio 换行）；i18n 词条与 API v1.4 同步 |
| v1.3 | 2027-01-02 | 和风认证双支持：§2 凭据表单加认证方式 radio（API KEY / JWT）与 JWT 字段组（kid/iss/sub/私钥 textarea），保存/错误字段映射、i18n 词条、`_EXACT` 同步；E2E 断言点补 JWT 场景 |
| v1.2 | 2027-01-02 | 用户拍板级别词：§8.3 标题/页眉级别词改为色名（蓝色/黄色/橙色/红色），积木徽标仍单字（蓝/黄/橙/红）；与 API v1.2 / PRD v1.3 一致 |
| v1.1 | 2027-01-02 | Gate 1 修复：时效格式统一 `MM-DD HH:MM`（英文 `Until/From MM-DD HH:MM`，与 API §4.6 一致）；§2 API Host placeholder 改为引用 `T.warning_cred_host_ph`（与 §8.1 一致）；§9 E2E stub 补齐 `{ok:true,data:{…}}` 响应外层；契约依据升级 api-weather-alert.md v1.1 |
| v1.0 | 2027-01-02 | 初版：数据源健康卡预警源三态 + 凭据设置区（空态/引导/错误/保存流程）+ 点阵 warning 行 + 画布积木自动出现 + Action↔契约对齐 + i18n zh/en 清单 + E2E 断言点 + 待复核 14 项 |
