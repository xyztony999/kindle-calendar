# Gate 2 验证报告 — 代码→交付门控

**模块**：weather-alert（天气预警接入：和风天气官方预警 + 管理端凭据 + 天气预警系统积木与页眉最高级预警备注）
**检查时间**：2027-01-02
**Profile**：kindle-calendar（business，无激活技术栈；`ACTIVE_PROFILE=kindle-calendar`、`ACTIVE_STACKS=""`，见 `.claude/settings.json`）
**设计基线**：prd-weather-alert.md v1.2 · api-weather-alert.md v1.1 · interaction-weather-alert.md v1.1 · BA/FL v2.2 · AA v2.3 · enum-pool v1.5（Gate 1 WARN）
**扫描路径**：`server/weather_warning.py`（新）、`server/render/pages/warning.py`（新）、`server/admin.py`、`server/app.py`、`server/data.py`、`server/health_history.py`、`server/layout.py`、`server/locale.py`、`server/render/pages/common.py`、`server/render/placed.py`、`server/service.py`、`server/settings.py`、`server/templates/admin.html`；`tests/test_weather_alert.py`（新）、`tests/test_layout.py`、`tests/test_web_admin.py`、`tests/ui_admin_refinement.cjs`；`README.md`、`README.en.md`、`DEPLOY.md`、`.env.example`；`profiles/kindle-calendar/doc-center.json`、`enum-pool.md`、BA/AA/FL
**单测门禁**：流水线脚本运行 `D:/Project/kindle-calendar/.venv/Scripts/python.exe -m unittest discover -s tests` → **exitCode=0**（按 ask 说明，本报告未重跑全量套件）

## 总结

**判定**：**WARN**

- 通过项：引擎规则 ER/GR/DR（适用项）全部通过；HTTP 回归 161/161；两套 E2E PASS；编译/语法检查通过；敏感信息扫描零命中；契约（API v1.1 + interaction v1.1 + enum-pool v1.5）与实现逐项对齐
- CRITICAL 违规：0 项
- WARN（建议项）：3 项（均非阻塞，见 §7）：
  1. 页眉预警级别词：PRD R4.4 示例「大风蓝色预警」与 API §4.5 / interaction §8.3 的单字公式不一致；实现按 API/interaction 取单字（`大风蓝预警`），待用户确认口径
  2. 真实和风 API 与 Kindle 真机未验证（本环境无真实凭据/设备，出站契约由 mock 与本地 fake 断言覆盖）
  3. 环境变量来源下打开凭据表单后，`#qweather-key` 的 `aria-describedby="qweather-env-hint"` 被清掉（interaction §7 细节偏离）

## §1 规则扫描（激活链组装：引擎机制 ⊕ 项目规范）

> 激活链只有引擎层（`engine-rules.md`）与项目规范（INDEX.md、docs/v2-design.md、README）；无技术栈 rules 与业务 rules 目录（`profiles/kindle-calendar/rules/` 不存在），下表即全部适用规则。

| 编号 | 检查项 | 结果 | 证据 |
|------|--------|------|------|
| ER-01 | 叠加原则（引擎文件无 profile 专名） | ✅ PASS | 本模块未改引擎文件；改动集中在项目仓 `server/`、`tests/`、`README*`、`DEPLOY.md`、`.env.example` 与 profile 工作区 |
| ER-02 | 槽位纪律 | ✅ PASS | 无新增引擎侧硬编码路径；本模块为项目实现产物 |
| ER-03 | 绑定第 0 步 | ✅ PASS | `.claude/settings.json`：`ACTIVE_PROFILE=kindle-calendar`、`ACTIVE_STACKS=""`；已读 `profiles/kindle-calendar/profile.yaml`、INDEX.md、Gate 1 报告与设计文档 |
| ER-04 | 人话文案 | ✅ PASS | 新文案逐条对照 interaction §8.1/§8.2：引导、错误、toast、placeholder、空态直白无 emoji/感叹号堆叠、无系统腔；例：`warning_cred_guide`（locale.py:785）、`warning_cred_saved_failed`（locale.py:796）、设备空态 `暂无生效预警`（warning.py:109） |
| ER-05 | 敏感信息零明文、零入库 | ✅ PASS | 见 §8 扫描 6/7：真实凭据无字面量，`.env.example:32-33` 仅留键名空值；`data/` 已 gitignore（`.gitignore:9`）；测试夹具用明显假值（`testkey1234567890`/`goodkey1`/`test-only-not-a-secret`，test_weather_alert.py:33-34）；文档/测试中的 `abcxyz.qweatherapi.com`、`h2a9cf3mhs.xy.qweatherapi.com` 为官网公开示例域名（PRD:8,293 注明「示例」）；无 `.wrangler/`、`*.key`、`*.pem` 入库 |
| GR-01 | 提交前必须执行激活层规则扫描 | ✅ PASS | 本节扫描覆盖本次全部改动文件；扫描动作与输出见 §8 |
| GR-02 | 代码变更必须编译通过 | ✅ PASS（无栈等价检查） | 无 `stack.build.command`；执行 `./.venv/Scripts/python.exe -m compileall -q server tests` → 退出 0（`PY_COMPILE_OK`）；`node --check tests/ui_admin_refinement.cjs` → 0（`JS_SYNTAX_OK`） |
| GR-03 | 新增/修改接口必须补 E2E 测试 | ✅ PASS | 新接口 `GET/POST /admin/api/qweather-credentials`（admin.py:397-439）在单测 `AdminApiTests`（test_weather_alert.py:1066-1365，含守卫/校验/保存即拉取/500/留空 KEY/备份导出边界）与 HTTP 回归（161/161）覆盖；管理端表单/积木流程在 `tests/ui_admin_refinement.cjs` 新增 11 组断言（未配置/saved/env/保存两态/400/500/中英/点阵/画布/移动端）；`data/verify_admin_ui.cjs` 同步更新并通过 |
| GR-04 | 测试代码必须编译通过 | ✅ PASS | `compileall` 覆盖 `tests/`（含新增 `test_weather_alert.py` 1366 行 / 55 个 `def test_`，静态计数）；`node --check` 覆盖 E2E 脚本；全量单测门禁 exitCode=0（脚本运行） |
| GR-05 | 前后端契约逐一对齐 | ✅ PASS（1 条文档措辞 WARN） | 接口路径、请求/响应字段、枚举 code、错误码逐项对齐见 §5；唯一不一致为 PRD 示例措辞（§7 #1） |
| GR-06 | 对齐检查在标记完成前执行并记录 | ✅ PASS | 本节 AL-001~AL-005 已记录；INDEX.md code note 与本节一致 |
| DR-01 | RELEASING.md | N/A | 本模块不改发版机制/工作流/产物形态；仓库已有 `docs/RELEASING.md` |
| DR-02 | 开源发布前检查 | N/A | 非首次公开发布；LICENSE/CONTRIBUTING/README 徽章已在既有提交齐备 |
| DR-03 | 功能调整同步项目文档 | ✅ PASS | 用户可见能力/配置项/接口同步：`README.md:40,65-66`、`README.en.md:41,66-67`、`DEPLOY.md:172`、`.env.example:29-33`（只写键名与说明）；`docs/v2-design.md` 为 2026-09 定稿设计记录（§7 数据源表未随历轮 AQI/语料库等同步，非活文档），无需改；`docs/quote-library.md` 等无涉及 |
| DR-04 | 设计架构变更同步领域视图 | ✅ PASS | `profiles/kindle-calendar/doc-center.json` 已于 2027-01-02T02:54:04.479Z 重生成（`_generated.version` 3→4）；本模块只加 L4 功能（D-06-08/S-01-08/C-01-08），不改业务域/应用域/鱼骨 L2，故正文无差异，仅元数据变化（diff 仅 4 行） |

## §2 栈规则扫描（技术栈 N/A 说明 + 项目实际等价检查）

- **后端/前端栈规则**：未激活任何技术栈（`ACTIVE_STACKS=""`），validation skill 中假定 Java 业务系统的 BE-xx/FE-xx 清单（统一 POST、Result\<T\>、`{module}_id`、MQ、审批、DDL、前端组件库自查等）**判不适用**，原因：本项目为 Flask v2 + 单页 Jinja/vanilla JS 管理端、无数据库、无技术栈 rules 文件。
- **等价检查按项目实际执行**（全部落在下表）：

| 等价检查项 | 结果 | 证据 |
|---|---|---|
| 全量单测 | ✅（脚本 exitCode=0） | 流水线脚本运行 `python -m unittest discover -s tests`；静态计数 277 个 `def test_`（含新增 55） |
| 管理端 HTTP 回归 | ✅ 161/161 | `data/ui-redesign/http_regression_weather_alert.py`（本轮实跑，见 §8 扫描 2） |
| 管理端 E2E 脚本同提交更新 | ✅ | `tests/ui_admin_refinement.cjs`（tracked，+219 行）+ `data/verify_admin_ui.cjs`（本地 harness，已更新并实跑）；`tests/ui_data_styles.cjs` 无受影响断言（grep 无 sources/widget-catalog 命中） |
| README/文档同步（DR-03） | ✅ | 见 §1 DR-03 |
| INDEX 状态更新 | ✅（本次写入） | 本报告落盘后更新 `INDEX.md` 的 `code` note、`gates.gate2` 与 `artifacts.reports` |
| 敏感信息不入库 | ✅ | §8 扫描 6/7 |
| Mimosa 合规（出站请求） | ✅ | 见下 |
| 不 commit/push | ✅ | 最新提交仍为 `6082f84`（2026-12-23）；`git status` 显示全部改动未提交；`git diff --name-only -- kindle/` 为空（`dash.sh` 零改动，符合 PRD R8.1） |

**Mimosa 合规（出站模板对照 `server/aqi.py`）**
- 唯一新增出站调用：`server/weather_warning.py:410-423`。URL 仅由「已校验 host + 固定路径 `/weatheralert/v1/current/{lat:.2f}/{lon:.2f}` + 数值坐标 + 枚举 lang」拼装（`:410,419`）；发起前 `urlsplit` 二次校验 `scheme == "https"`、`hostname == host`、`port is None`、`HOST_RE.match(host)`（`:413-415`，正则 `:28`）；`requests.get(..., allow_redirects=False)`（`:422`）；KEY 只进请求头 `X-QW-Api-Key`（`:420`），不进 URL/查询串；日志只记 host/状态码/异常类型（`:425-454`），无 KEY。
- 主机校验为后缀正则白名单（1–3 级子域 `*.qweatherapi.com`，`HOST_RE` `:28`），符合 PRD R1.9 / API §2.2。代码中无 `http://` 出站字面量（`admin.html:1866,1916` 仅为 SVG 命名空间）。
- 本地 fake 对每次出站做合约断言（https / 白名单 / 无端口 / URL 不含 key / 坐标 2 位小数 / `allow_redirects is False` / 头带 key / lang 枚举 / 超时 ≤8s），见 `data/verify_weather_alert_server.py:84-105`。本轮 HTTP 回归 161/161 期间服务器日志出现 6 条 `FAKE CONTRACT VIOLATION`，逐条核对全部来自既有 `holidays.py` 的节假日年度 JSON 拉取（`raw.githubusercontent.com` / `raw.giteeusercontent.com`，因 fake 以 `requests.get` 全局 patch 顺带拦截，属本地 harness 现象，失败后走内置数据兜底）；和风调用（`*.qweatherapi.com`）无违规。

## §3 测试与验证执行（本轮实际运行）

| # | 检查 | 命令 | 实际输出 |
|---|------|------|---------|
| 1 | 全量单测门禁（脚本运行，未重跑） | `D:/Project/kindle-calendar/.venv/Scripts/python.exe -m unittest discover -s tests` | 由 ask 给出：**exitCode=0** |
| 2 | 管理端 HTTP 回归 | `ADMIN_PASSWORD=local-ui-verification ./.venv/Scripts/python.exe data/ui-redesign/http_regression_weather_alert.py`（隔离服务器 `./.venv/Scripts/python.exe data/verify_weather_alert_server.py`，127.0.0.1:8899，天气/AQI/和风全部本地 fake） | `161/161 passed`（exit 0） |
| 3 | E2E 1（tracked） | `PLAYWRIGHT_MODULE="D:/Project/kindle-calendar/data/verify-libs/playwright/driver/package" UI_TEST_BROWSER="C:/Users/zhang/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe" UI_TEST_BASE="http://127.0.0.1:8899" UI_TEST_PASSWORD="local-ui-verification" UI_TEST_OUTPUT="D:/Project/kindle-calendar/data/ui-refinement" node tests/ui_admin_refinement.cjs` | `PASS: cancel/new page/prior draft/card create+place/arrow nudge/card deletion/oss gating/late upload/search race/IME/keyboard/zh-en/themes/mobile/sticky actions + weather-alert credentials/sources/widget` |
| 4 | E2E 2（本地 harness，已更新） | 干净状态（无保存凭据）重启隔离服务器后 `node data/verify_admin_ui.cjs` | `PASS: zh/en, light/dark, independent device state display, keyboard selection, manual preview, mobile overflow, logout, no settings writes, no JS errors` |
| 5 | 编译/语法 | `./.venv/Scripts/python.exe -m compileall -q server tests`；`node --check tests/ui_admin_refinement.cjs` | `PY_COMPILE_OK`（exit 0）；`JS_SYNTAX_OK`（exit 0） |
| 6 | 敏感信息扫描 | `grep -rn -E "QWEATHER_KEY=[^ ]+\|X-QW-Api-Key: [A-Za-z0-9]{20,}\|AKIA[0-9A-Z]{16}\|sk-[A-Za-z0-9]{20,}\|BEGIN (RSA \|EC )?PRIVATE KEY\|wrangler\|\.cloudflare\|api[_-]?token\s*[:=]\s*['\"][A-Za-z0-9]{16,}" <改动/新增文件>` | 零命中；`grep -rn -E "QWEATHER_KEY\s*=\s*[^<\s]"`（排除 `os.environ` 与 data/）零命中；`.env.example` 仅 `QWEATHER_KEY=` / `QWEATHER_API_HOST=` 空值 |
| 7 | 敏感文件入库检查 | `git ls-files \| grep -iE "^\.env$\|\.wrangler\|\.key$\|\.pem$\|qweather_credentials"` | 无匹配（`NO_TRACKED_SENSITIVE_PATHS`）；`data/` 被 `.gitignore:9` 忽略 |
| 8 | 不 commit/push | `git log -1 --format="%h %ad %s"`；`git diff --name-only -- kindle/` | `6082f84 2026-12-23 21:35:39 +0800 fix: 跨天页眉/月历不自动更新…`（无新提交）；`kindle/` 改动 0 个文件 |

> 验证污染处理：HTTP 回归用隔离服务器（`SETTINGS_PATH=data/verify-weather-alert-settings.json`），本轮跑完已停止服务器并删除它生成的 `data/qweather_credentials.json` 与 `data/verify-weather-alert-settings.json`（`data/` 本身被 gitignore）。`data/health_history.json` 为本地 gitignored 运行态文件，本轮验证服务器向其写入过一条快照（未纳入交付物）。

## §4 测试覆盖率

**覆盖率未测（项目未声明门槛）**。已核对 `README.md`、`README.en.md`、`CONTRIBUTING.md`、`docs/RELEASING.md`：只写「跑全量单测」，未声明覆盖率百分比门槛，按 validation skill 口径不报数、不自行定指标。

## §5 前后端接口对齐（AL-001~AL-005）

| 编号 | 检查项 | 结果 | 证据 |
|------|--------|------|------|
| AL-001 | 后端接口路径 vs API 文档 | ✅ PASS | `GET/POST /admin/api/qweather-credentials` → `server/admin.py:397-439`（`@bp.get` / `@bp.post`，`require_session` / `require_write`，`_api_ok` 自带 `Cache-Control: no-store` `admin.py:97-100`）；`GET /admin/api/sources` 五源 → `admin.py:388` + `service.py:194-215`；`GET /admin/api/sources/history` 含 `warning` → `admin.py:389-395` + `service.py:220-240` + `health_history.py:82-87`；`/admin/api/widget-catalog` 自动出现 `weather_warning`（646×132、仅 `border`）→ `layout.py:42,73,240` + `layout.py` `SYSTEM_OPTIONS` 循环；`POST /admin/api/settings/save` 接受 `widget=weather_warning` → `settings.py:383` 白名单 + `placed.py:45-46` 分发；`GET /r/<page>/weather_warning.png` → `app.py:90` `_REGION_RE` 放宽 + `app.py:355`；`/api/v1/dashboard.json` 新字段 `weather_warning` → `data.py:35,139` + `service.py:381-384` |
| AL-002 | 前端 Action 调用路径 vs 后端接口路径 | ✅ PASS | interaction §5 八条 Action 全部对应：`loadCredentials`/`saveCredentials` → `admin.html:2046/2079` 调 `/admin/api/qweather-credentials`；`refreshSources`/`refreshHistory` 既有轮询自动含第五源与 `warning` 键；`loadWidgetCatalog` 自动（`layout.py` 驱动）；`saveLayout` 既有（E2E 断言提交载荷含 `{widget:"weather_warning", id:"weather_warning", w:646, h:132}`）；`renderWarningRegion` → `/r/today/weather_warning.png` 由 HTTP 回归断言 200/ETag 轮转；`readPayload` → `/api/v1/dashboard.json` 断言 8 字段与排序 |
| AL-003 | 接口入参/返回字段 vs 前端字段 | ✅ PASS | GET 响应 `{credential_source, has_key, api_host}` ↔ `applyCredentials`（`admin.html:2030-2042`）与 E2E 三态断言；POST 请求 `{key, api_host}`（`admin.html:2079`）↔ `admin.py:421` `body.get("key")/body.get("api_host")`；POST 响应 `+{refreshed, warning}` ↔ toast 两态（`admin.html:2081`）与 `warning` 健康快照；`sources` 第五项 `{id:"warning", ok, at, error, enabled}` ↔ `admin.html:1790-1858` 三态与错误摘要；`history.sources.warning[]` 透传 `enabled` ↔ `admin.html:1884-1904` 点阵灰/绿/红；payload 8 字段（`id/level/type/title/start_at/end_at/sender/issued_at`）↔ `weather_warning.py:367-376` 与 HTTP 回归 `payload item has exactly 8 fields` |
| AL-004 | 枚举值前后端一致 | ✅ PASS | `warning_level` blue/yellow/orange/red（enum-pool.md:42）↔ `weather_warning.py:34-36`、`warning.py:13-15`、`common.py:12,23-37`；`qweather_credential_source` saved/env/none（enum-pool.md:43）↔ `weather_warning.py:180-189` ↔ `admin.html:2030-2031` 三分支；健康源 id `warning` 与 `T.source_warning`（`locale.py:459,778`）一致 |
| AL-005 | 错误码前端可识别 | ✅ PASS | `QWEATHER_CREDENTIAL_INVALID`：`admin.py:419-427`（body 非法）/`weather_warning.py:208-210`（字段校验，`details[{field,code,message}]`）→ `admin.html:2088-2107` 按 field 映射 `key`→`#qweather-key`、`api_host`→`#qweather-host`，其余/无 details 显示 `error.message`；`QWEATHER_CREDENTIAL_IO_FAILED` → `admin.py:425-427` 500 + `admin.html:2104-2106` 错误框；英文走 `locale.py:139-159` `_EXACT`/`_PATTERNS` 与 `admin.html:1763-1774` `warningErrorText`；HTTP 回归断言 400 双语 details、500；E2E 断言 `#qweather-host + .field-error` 与 500 文案 |

## §6 实现对照（简要）

| 设计点 | 落点 | 核对 |
|---|---|---|
| 凭据文件 + 优先级 saved > env > none | `server/weather_warning.py:27-30,88-154,180-189,203-235` | 原子写 tmp+`os.replace`（:217-222）、尽力 0600（:230-233）、坏文件/缺文件容错不删（:113-139）、不写 settings；`service.py:104` 注入 `settings_path().with_name("qweather_credentials.json")` |
| 凭据接口 | `server/admin.py:397-439` | GET 不回显 KEY；POST ≤2048 字节/JSON 对象、400 字段 details、500 落盘失败、保存后即时拉取 `timeout=6.0` 且失败不回滚（:429-435） |
| 和风出站 ACL | `server/weather_warning.py:288-454,457-491` | 级别/字段/时间/过滤/去重/排序/截断/失败分类与 API §3.1–§3.4 逐条一致（单测 `ParseAlertsTests`/`FetchRefreshTests`） |
| 拉取时机与语言分桶 | `server/service.py:142-178,270-300,352-384`；`weather_warning.py:250-267,494-516` | 天气成功后拉预警（独立 try）、城市变更先 `reset_city()` 再重拉、保存凭据即时拉取、en 懒启用 3s 回退 zh、健康以 zh 桶为准 |
| 载荷与指纹 | `server/data.py:35,139,147-155`；`service.py:381-384` | `weather_warning` 自动入 `data_fingerprint`；`localize_payload`（`locale.py:278-325`）不改写该字段；`weather_alerts` 不变 |
| 页眉备注置顶 | `server/render/pages/common.py:23-58,96-107,123-126` | 有预警 `[预警] + notes[:1]`；无预警/`show_notes=false` 与旧输出逐字节一致（单测 `test_render_header_warning_priority_and_show_notes` 断言 `empty_warned == plain_bytes`）；超宽只截预警备注 |
| 系统积木注册与渲染 | `layout.py:42,73,240`；`settings.py:383`；`placed.py:45-46`；`app.py:90`；`render/pages/warning.py:100-166` | 白名单/设计尺寸/标签/分发/路由放宽同步；空态、四档徽标（橙/红实心反白、蓝/黄描边）、类型·标题、时效（至/起、跨年含年）、另 N 条均按 API §4.6 |
| 健康五源与历史点阵 | `service.py:194-215`；`health_history.py:53-61,82-87`；`admin.html:1790-1858,1884-1904` | 五源顺序 weather/aqi/quote/ics/warning；`enabled` 透传、旧文件兼容；折线仍 AQI/温度两条 |
| 管理端凭据表单与三态 | `admin.html:968-986,1763-1774,2018-2112,2241,4188`；`locale.py:459-484,778-806,139-159` | 未配置展开+引导；saved/env 收起+「修改凭据」；KEY 永不回填、成功后清空；轮询不覆盖输入；zh/en 词条与 interaction §8.1 逐字一致（单测 `test_validation_and_health_messages_en` 覆盖 25 键 + 文案） |
| 备份/导出/恢复默认边界 | `admin.py` 白名单未加凭据；`test_weather_alert.py:1252-1292`；HTTP 回归 §10 | 备份 zip 不含凭据；偷带 `qweather_credentials.json` 的 zip → 400 `BACKUP_INVALID`；导出不含；reset 保留凭据 |

## §7 建议项（WARN，非阻塞）

| # | 问题描述 | 证据 | 建议 |
|---|---------|------|------|
| 1 | 页眉预警级别词口径不一致：PRD R4.4 写中文 `{type}{级别中文}预警`（例「大风蓝色预警」），API §4.5 规定 `LEVEL_ZH={"blue":"蓝",…}` → `f"{type}{LEVEL_ZH[level]}预警"`（即「大风蓝预警」），interaction §8.3 写「级别词 蓝/黄/橙/红、页眉 `{type}{级别}预警`」。实现按 API/interaction 取单字（`common.py:23-37`、`warning.py:13`、测试 `test_weather_alert.py:742-751` 断言「大风橙预警」） | prd-weather-alert.md:113 对 api-weather-alert.md:235-236、interaction-weather-alert.md:184-185；代码 `server/render/pages/common.py:23-37`；INDEX code note 已自报「偏差…待复核」 | 由用户确认采用哪一版：若采用标准气象说法「蓝色 / 黄色 / 橙色 / 红色」，需同批改 API §4.5（及 §3.2 标题兜底公式）、interaction §8.3、`common.py`/`warning.py` 常量与相关测试；若保持现行单字，只需把 PRD R4.4 示例改为单字口径并在 PRD 更新记录注明 |
| 2 | 真实和风 API 与 Kindle 真机未验证：本环境无真实 KEY/Host 与设备；出站契约按官方文档一手核实，单测/HTTP 回归/E2E 全部走 mock 或本地 fake（`data/verify_weather_alert_server.py:84-125`），真实响应字段/语言回退/`lang=en` 返回混合语言、设备分区 GC16 刷新与页眉排版需真机确认 | prd-weather-alert.md:292-293（待复核 #1/#2 已提示旧接口/后缀风险）；§3 表 2–4 为 mock 验证 | 部署后在管理端填入真实免费订阅凭据，核对一次真实拉取（载荷排序/级别/中文标题）、健康卡三态与 Kindle 真机页面（积木 + 页眉备注不压页签）；若账号仅支持旧接口，按 API §6 风险 1 只改 `weather_warning.py` 的请求构造/解析 |
| 3 | 环境变量来源下打开凭据表单后失去 env 提示的无障碍关联：`clearQweatherErrors()`（`admin.html:2018-2028`）移除两个输入框的 `aria-describedby`，仅 `applyCredentials`（`admin.html:2041`）在 env 来源重新挂上 `qweather-env-hint`；点「修改凭据」或点保存时 `clearQweatherErrors` 先执行，表单展开后 `#qweather-key` 不再关联 env 提示（interaction §7 要求「有错误时或 env 提示」） | interaction-weather-alert.md:140；`server/templates/admin.html:2022-2023,2041,2060-2068,2071-2080` | 在 `#qweather-edit` 展开后（或 `clearQweatherErrors` 内）对 env 来源重新设置 `aria-describedby="qweather-env-hint"`；纯无障碍细节，不影响功能 |

## §8 已执行校验与证据（本轮实际运行）

1. **全量单测门禁**：由流水线脚本运行 `D:/Project/kindle-calendar/.venv/Scripts/python.exe -m unittest discover -s tests` → `exitCode=0`（ask 提供；本报告未重跑）。静态计数 `grep -c 'def test_' tests/test_weather_alert.py` = 55，全仓 `grep -h 'def test_' tests/test_*.py | wc -l` = 277，与 INDEX code note 一致。
2. **管理端 HTTP 回归**：启动 `./.venv/Scripts/python.exe data/verify_weather_alert_server.py`（127.0.0.1:8899，fake 天气/AQI/和风），执行 `ADMIN_PASSWORD=local-ui-verification ./.venv/Scripts/python.exe data/ui-redesign/http_regression_weather_alert.py` → `161/161 passed`（exit 0）。覆盖：公共端点与全页/分区渲染、登录与凭据守卫（401/403）、GET `no-store` 与三态形状、sources 五源顺序、history `warning` 键与 `enabled=false` 无值拍、400 字段 details（中英）、合法保存即时拉取/载荷 8 字段排序/时区偏移/KEY 不回显、留空 KEY 幂等、五类失败保旧与错误文案、en 懒启用与 zh 保持、放置积木后 `R_TODAY_WEATHER_WARNING_*` env、分区 PNG 200 与 ETag 随预警变化三次轮转、非法 region 404、layout-preview、备份不含凭据/偷带 400/导出/reset 保留凭据。
3. **E2E 1**：`tests/ui_admin_refinement.cjs`（命令见 §3 #3）→ `PASS: … + weather-alert credentials/sources/widget`。新增断言覆盖 interaction §9 第 1–11 项（未配置/saved/env 三态显隐与文案、保存中/请求契约/toast 两态/KEY 清空/表单收起/sources 刷新、400 字段错误与输入保留、500、中英切换、点阵第五行三色与 tooltip、画布调色板添加与保存载荷、390px 不溢出）。
4. **E2E 2**：`data/verify_admin_ui.cjs`（命令见 §3 #4）→ `PASS: zh/en, light/dark, independent device state display, keyboard selection, manual preview, mobile overflow, logout, no settings writes, no JS errors`（已含第五源行、凭据表单、点阵第五行断言，`.sources-lines .sl-row == 2` 保持）。
5. **编译/语法**：`./.venv/Scripts/python.exe -m compileall -q server tests` → `PY_COMPILE_OK`（exit 0）；`node --check tests/ui_admin_refinement.cjs` → `JS_SYNTAX_OK`（exit 0）。
6. **敏感信息扫描**：见 §3 #6（零命中；`.env.example` 仅空键名；测试夹具为显性假值；公开示例域名均在文档注明示例）。
7. **敏感文件入库检查**：`git ls-files` 无 `.env`/`.wrangler`/`*.key`/`*.pem`/`qweather_credentials*`；`.gitignore:8-9` 忽略 `.env` 与 `data/`。
8. **不 commit/push 与设备端零改动**：`git log -1` = `6082f84 2026-12-23 21:35:39 +0800`；`git diff --name-only -- kindle/` 为空。
9. **文档与领域视图**：`README.md:40,65-66`、`README.en.md:41,66-67`、`DEPLOY.md:172`、`.env.example:29-33` 已同步；`doc-center.json` 已重生成（version 4，`generatedAt` 2027-01-02T02:54:04.479Z），因新增仅 L4 功能无域/鱼骨变化，diff 仅元数据。
10. **枚举池**：enum-pool.md §6（v1.5）`warning_level` blue/yellow/orange/red、`qweather_credential_source` saved/env/none 定义与引用方无重复（`:38-52`）。

## §9 备注

- 工作区另有与本模块无关的未跟踪内容 `.zcode/`（流水线草稿/运行记录）与 `docs/cf-workers-migration-assessment.md`，未纳入本次 Gate 2 判定，也不在本模块 artifact 清单中。
- `data/verify_weather_alert_server.py`、`data/ui-redesign/http_regression_weather_alert.py`、`data/verify_admin_ui.cjs` 位于 `data/`（gitignored，本地验证 harness），不随提交入库；`tests/ui_admin_refinement.cjs` 为 tracked E2E 脚本并已同提交更新。
- 设备端 `kindle/dash.sh` 零改动；新分区 env 名 `R_<PAGE>_WEATHER_WARNING_*` 由既有通用循环自动消费（HTTP 回归断言 env 含 `R_TODAY_WEATHER_WARNING_{X,Y,W,H,URL,ETAG}` 且 `R_TODAY_REGIONS` 含 `WEATHER_WARNING`）。
- 本轮 INDEX.md 更新：`stages.code` note 补 Gate 2 结果与待验收说明；`gates.gate2` 新增 `{ status: WARN, report: 05-reports/gate2-2027-01-02-weather-alert.md }`；`artifacts.reports` 追加本报告。
- WARN 处理：按引擎规则 §4，WARN 不阻断，列出建议项待用户确认后交付；其中 #1 需用户在「蓝色」与单字「蓝」之间拍板，#2 需部署后真机验收。
