# enum-pool（业务枚举池）

> 由 /design D3 按模块填充。API 文档引用枚举时标注「enum-pool.md §章节」。

## §1 web-admin（Web 管理端）

| 枚举名 | 取值 | 说明 | 引用方 |
|--------|------|------|--------|
| `page_id` | today / week / month / detail / almanac | 台历页面标识（与 `server/render/regions.py` PAGES 一致） | api-web-admin.md 4.1 / api-v2-pages.md 3.4（同义） |
| `quote_mode` | library / online / custom / personal | 页脚一言来源模式（offline 为兼容别名，normalize 迁移为 library；personal 为 v2.1 新增个人语录库） | api-web-admin.md 4.1 / api-admin-content-pack.md §2 |
| `delivery_state` | pending / delivered / unknown | 配置下发状态（版本比对派生） | api-web-admin.md 4.2 / A-10 |
| `online_state` | online / offline / unknown | 设备在线判定（心跳时效派生） | api-web-admin.md A-10 |

## §2 v2-pages（页面集与显示治理，回填）

| 枚举名 | 取值 | 说明 | 引用方 |
|--------|------|------|--------|
| `month_asset` | prev / cur / next | 月历三月预裁资产键 | api-v2-pages.md 3.4 |
| `waveform` | A2 / GC16 / FULL | 墨水屏刷新波形 | api-v2-pages.md 3.4 |

## §3 en-locale（双语呈现）

| 枚举名 | 取值 | 说明 | 引用方 |
|--------|------|------|--------|
| `ui_lang` | zh / en | 界面语言。zh 为默认。设备请求缺省或无法识别时按 zh，且中文响应与现在一致。网页另有浏览器语言与 Cookie，仍只落在这两个值 | api-en-locale.md 3.4 / interaction-en-locale.md |

## §4 web-chrome（网页明暗）

| 枚举名 | 取值 | 说明 | 引用方 |
|--------|------|------|--------|
| `ui_theme` | light / dark | 使用者点过明暗按钮之后记住的外观。只有这两个值会写入 Cookie `kc_theme`。没有这枚 Cookie，或值不是这两个，页面跟随系统，不另设第三态 | api-web-chrome.md 3.4 / interaction-web-chrome.md |

## §5 adaptive-data-styles（数据积木外观，2026-10-17设计）

data_style code+label：hero=突出首项，rows=逐行列表，horizontal=横向指标，grid=网格卡片。适用规则见api-adaptive-data-styles.md，不用于系统widget类型枚举。历史定义默认仍hero/rows；新覆盖使用四值。

field_kind code+label：number=数字，time=时间，date=日期，short_text=短分类，text=文本。紧凑类别为前四项；缺失值不改变类别。引用：catalog与样式适用校验。

## §6 weather-alert（天气预警，2027-01-02 设计）

| 枚举名 | 取值 | 说明 | 引用方 |
|--------|------|------|--------|
| `warning_level` | blue / yellow / orange / red | 天气预警级别（code+label：blue=蓝、yellow=黄、orange=橙、red=红；英文 Blue/Yellow/Orange/Red），全序 red > orange > yellow > blue。映射：和风 `color.code` 优先（blue→blue，yellow/amber→yellow，orange→orange，red→red），其余颜色或缺失按 `severity` 回退（extreme→red，severe→orange，moderate→yellow，minor/unknown→blue） | prd-weather-alert.md R3.1/R3.6；api-weather-alert.md §3.3 |
| `qweather_credential_source` | saved / env / none | 和风凭据来源：saved=管理端保存（data 卷独立文件，优先）；env=环境变量（API KEY 用 QWEATHER_KEY+QWEATHER_API_HOST；JWT 用 QWEATHER_JWT_KID/ISS/SUB/PRIVATE_KEY+QWEATHER_API_HOST）；none=未配置（无完整凭据） | prd-weather-alert.md R1.1/R1.3；api-weather-alert.md §2.2/§4.2 |
| `qweather_auth_type` | apikey / jwt | 和风认证方式：apikey=API KEY 请求头 X-QW-Api-Key；jwt=Ed25519 签发 JWT（Authorization: Bearer，header alg=EdDSA+kid，payload sub/iss/iat/exp）；旧凭据文件无此字段按 apikey 兼容 | prd-weather-alert.md R1.1/R1.2/R1.4；api-weather-alert.md §2.2/§3.1/§4.2 |

## 更新记录

| 版本 | 日期 | 更新说明 |
|------|------|---------|
| v1.6 | 2027-01-02 | 新增 `qweather_auth_type`（apikey / jwt）；`qweather_credential_source` 说明补 JWT 环境变量 |
| v1.5 | 2027-01-02 | Gate 1 修复：`warning_level` 引用方更正为 api-weather-alert.md §3.3（实际定义节号） |
| v1.4 | 2027-01-02 | 新增 §6 weather-alert：`warning_level`（blue/yellow/orange/red）与 `qweather_credential_source`（saved/env/none） |
| v1.3 | 2026-11-24 | `quote_mode` 更正为四态 library/online/custom/personal（补录 quote-library 轮漏记的 library，新增 personal；offline 降为兼容别名） |
| v1.2 | 2026-10-15 | 新增 §4 `ui_theme`（light / dark）。跟随系统是缺省，不入库、不入枚举值 |
| v1.1 | 2026-10-10 | 新增 §3 `ui_lang`（zh / en），供设备画面与网页共用 |
| v1.0 | 2026-10-10 | 初始填充：web-admin 四枚举；回填 v2-pages 两枚举（page_id 与 web-admin 共用） |
