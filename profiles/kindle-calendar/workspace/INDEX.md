---
pipeline:
  - module: weather-alert
    title: "天气预警接入：和风天气官方预警（管理端凭据）+ 天气预警系统积木与页眉最高级预警备注"
    stages:
      design:
        status: complete
        note: "2027-01-02 D1+D2 完成（Gate 1 修复 1 轮）：BA/FL v2.2、AA v2.3、PRD v1.2；枚举池 v1.5；完备性 15/15；修白名单 weather_warning、env 前缀、展示去发布机构。"
      api:
        status: complete
        note: "2027-01-02 D3 完成（Gate 1 修复）：api-weather-alert.md v1.1（toast 两态、时效 MM-DD HH:MM、placeholder）；PRD v1.2/AA v2.3；M1–M5 全过。"
      interaction:
        status: complete
        note: "2027-01-02 D4 完成（Gate 1 修复 1 轮）：interaction-weather-alert.md v1.1（时效统一、placeholder、E2E stub 外层）；契约依据 API v1.1。"
      code:
        status: complete
        note: "2027-01-02 已实现并自测：和风凭据/预警 ACL/载荷/积木/页眉/健康五源/管理端表单；277 单测全过，HTTP 161/161，两 E2E PASS；Gate 2 WARN（真实和风 API/真机待部署验收、env 提示 aria-describedby 细节）。用户拍板级别词：标题/页眉色名（如「大风橙色预警」）、徽标单字（蓝/黄/橙/红），已同步代码（weather_warning.py/common.py/warning.py）与 277 单测全过；未提交，待用户验收后自行 commit & push。"
    gates:
      gate1: { status: WARN, report: 05-reports/gate1-2027-01-02-weather-alert.md }
      gate2: { status: WARN, report: 05-reports/gate2-2027-01-02-weather-alert.md }
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v2.2)
        - 00-architecture/application-arch.md (v2.3)
        - 00-architecture/function-list.md (v2.2)
      prd:
        - 02-detailed/prd/prd-weather-alert.md (v1.3)
      api:
        - 02-detailed/api/api-weather-alert.md (v1.2)
      interaction:
        - 02-detailed/interaction/interaction-weather-alert.md (v1.2)
      conventions:
        - 01-solution/common-spec/enum-pool.md (v1.5, §6 weather-alert)
      reports:
        - 05-reports/gate1-2027-01-02-weather-alert.md
        - 05-reports/gate2-2027-01-02-weather-alert.md
  - module: fix-day-rollover
    title: "fix：跨天页眉/月历不自动更新（want.full 被 envfail 消费 + 凌晨拉取失败退避 15 分钟）"
    stages:
      fix:
        status: complete
        note: "2026-12-23 /fix 完整修（用户拍板）。服务器日志实锤根因：0 点跨天拉取常因 WiFi 按需唤醒/链路抖动失败，fetch_consume envfail 分支消费 want.full 并画旧缓存，全刷请求丢失只能等退避/下轮定时（12-21 拖到 00:13、12-20 拖到 00:15）。修复：跨天逻辑抽 day_rollover_tick()（spawn 成功才写 want.full+记账，在途下一秒重试）、envfail 不再消费（保持旧画面）、want.full 残留 60s 压平重拉；dash.sh v2.3。新增 2 单测，全量 222/222 OK；sh -n 过。真机待验收（次日 0 点看 dash.log）。报告 05-reports/fix-day-rollover-2026-12-23.md"
    artifacts:
      reports:
        - 05-reports/fix-day-rollover-2026-12-23.md
  - module: admin-content-pack
    title: "管理端内容包轮 1：个人语录库上传（quote.mode 第四态 personal，预留规范落地）+ 健康数值折线（AQI/温度七日，随 units 换算）"
    stages:
      design:
        status: complete
        note: "2026-11-24 /design 全流程（D0→D4+Gate 1）。讨论拍板：分两轮（轮 2=多城市切换，管理端切换设备零改动）/新增个人库模式（不覆盖官方库）/在线自定义接口地址不纳入。BA/AA/FL v2.1：新增 L4 个人语录库上传（D-06-07）、备份纳入个人库、健康加数值折线、一言获取扩四源；11 项机械校验全过。关键勘察：aqi._status.value 已存 us_aqi（补 cn_value 即可）、record() 只存 ok/error 需扩值、series() **state 透传、端点实为 /admin/api/sources/history。enum-pool quote_mode 更正四态（v1.3）。"
      code:
        status: complete
        note: "2026-11-24 断点续跑会话编排轨已实现并验证：QUOTE_MODES+personal（normalize 链路单测覆盖）；quotes_personal.json 懒加载+单锁原子写+热替换，V1–V6 整份校验逐条 index 报错，上传不偷跑 mode；get_quote/english_quote personal 按日轮换+空库兜底，health+personal_count/updated；备份白名单+恢复同校验先验后写+restored_personal；aqi._status+cn_value（失败清值断点）、weather+value、record 存值过滤、sources/history 按当前 units 换算（aqi_view/temp_number）+units 标签；admin.html 四态 radio+个人库面板+双 SVG 折线（断线/刻度/空态/aria）+zh/en 词条；docs/quote-library.md 注记已实现。220 单测+两 E2E+150 端点 HTTP 全过（24℃→75℉、42 美标→57 国标数值断言+path 段数断点）。Gate 2 PASS，2026-11-24 用户确认验收；未提交，用户自行 commit & push。报告 05-reports/gate2-admin-content-pack.md"
    gates:
      gate1: { status: PASS, report: 05-reports/gate1-admin-content-pack.md }
      gate2: { status: PASS, report: 05-reports/gate2-admin-content-pack.md }
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v2.1)
        - 00-architecture/application-arch.md (v2.1)
        - 00-architecture/function-list.md (v2.1)
      prd:
        - 02-detailed/prd/prd-admin-content-pack.md (v1.0)
      api:
        - 02-detailed/api/api-admin-content-pack.md (v1.0)
      interaction:
        - 02-detailed/interaction/interaction-admin-content-pack.md (v1.0)
      reports:
        - 05-reports/gate1-admin-content-pack.md
        - 05-reports/gate2-admin-content-pack.md
  - module: landing-mono-font
    title: "首页 API 清单与阅读页原文视图统一品牌等宽字体栈"
    stages:
      design:
        status: complete
        note: "2026-11-12 /pipeline 增量，会话编排轨。用户报首页 API URI 字体异常；勘察根因：.endpoints code 与阅读页 pre 未声明字体族，落浏览器默认 fixed（用户环境命中 Courier New 打字机衬线）。两题全推荐拍板：会话编排；两处统一等宽栈（否决仅修首页/改无衬线）。"
      code:
        status: complete
        note: "2026-11-12 已实现并验证：index.html/.endpoints code 与 reading.html pre 各加 ui-monospace→Cascadia/SF Mono→Consolas/Menlo→Courier New 栈；computed font-family 断言两处命中，亮暗/移动端截图目检协调；195 单测 + 80 端点 HTTP 全过。Gate 2 PASS 待 commit。勘察坑：阅读页 pre 在 details 折叠块内且仅 dashboard.env 视图内嵌 source；Playwright goto 默认 Accept:*/* 走机器原文需 ?format=html；本机 8766 落入 Windows 保留端口段改用 8899。"
    artifacts:
      prd:
        - 02-detailed/prd/prd-landing-mono-font.md (v1.0)
  - module: arch-v2-repartition
    title: "领域架构重划 v2.0：三文档（BA/AA/FL）按画布积木时代的现状重划分区"
    stages:
      design:
        status: complete
        note: "2026-11-11 /design 变更管理（入口 BA）。D0 勘察 v1.7 三文档与 14 轮迭代的领域断层；四项拍板（全部推荐）：版面编排=台历配置下 L3 / 网站服务=新 L2 / 运行观测留配置治理 / 派生内容归数据聚合。BA v2.0：5 L2（台历配置/内容供给/信息呈现/网站服务/设备运维）24 L3 76 L4；AA v2.0：C-08 版面编排入核心域、S-05~08 网站服务、D-06 内容源配置、D-05 改名配置治理(+备份/健康)、P-05 脚本自更新，废弃 D-03/D-04/S-04-04~07（编号不复用），用户类型+浏览访客；FL v2.0：三用户类型章 + 附录A 六分区对照 + 附录B 自动化子模块豁免。Step 3/4 机械校验全过（树↔正文、BA→AA→FL 全链路覆盖、105 编码闭合）。"
      code:
        status: complete
        note: "纯文档交付，无代码改动。"
    gates:
      gate1: { status: PASS, report: "00-architecture（本模块产物即三文档；S1 三文档检查/S7 跨阶段一致性/S8 无枚举冲突由脚本校验覆盖）" }
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v2.0)
        - 00-architecture/application-arch.md (v2.0)
        - 00-architecture/function-list.md (v2.0)
  - module: block-options-2
    title: "积木自定义二期：勾选框排版回归修复、全局单位（℃/℉·风速·中国AQI）、页眉日期格式、逐时图表、指数卡自选、数据扩展与生活建议、一周与月历选项"
    stages:
      design:
        status: complete
        note: "2026-11-08 冷启动，会话编排轨。D0 三轮+Gate 1 一轮选择题全部拍板（13 项决策见 PRD §2）；勘察根因：opt-* 样式被 a1937d4 全量重写丢失（回归）、全站 :.0f 致 -0°、hourly/indices 无 options、逐时首标签左裁。Gate 1 PASS：分两轮/未配置保持现状/生活建议按草案。"
      code:
        status: complete
        note: "2026-11-08 轮 1 已实现并验证：units.py/datefmt.py 新模块、全局 units（℃/℉·风速·国标 AQI）、页眉日期预设+模板、今日标记三样式、opt-* 样式恢复+字段分组；顺带修 aqi.py 未定义 log（既有）与指数卡长数值溢出（既有）。169 单测 + 两 E2E + 77 端点 HTTP 全过。Gate 2 PASS；本地提交 4a581ba，2026-11-09 与轮 2 一同推送上线。"
    gates:
      gate1: { status: PASS, report: 05-reports/gate1-block-options-2.md }
      gate2: { status: PASS, report: 05-reports/gate2-block-options-2.md }
    artifacts:
      prd:
        - 02-detailed/prd/prd-block-options-2.md (v1.0)
      api:
        - 02-detailed/api/api-block-options-2.md (v1.0)
      reports:
        - 05-reports/gate1-block-options-2.md
        - 05-reports/gate2-block-options-2.md
  - module: block-options-2-round2
    title: "积木自定义二期·轮 2：天气/空气数据扩展与生活建议、数据积木新字段、指数卡自选、逐时图表、一周积木"
    stages:
      design:
        status: complete
        note: "随 block-options-2 Gate 1 一并拍板（契约 §5–§8）。"
      code:
        status: complete
        note: "2026-11-09 已实现并验证（轮 1 已本地提交 4a581ba 未推送）：天气数据扩展+六项生活建议+数据积木 12 新字段、指数卡 list 选项（勾选+上下移 ≤6）、逐时三图形+四附加+边缘钳制+同小时叠放、一周天数与内容；顺带修一周曲线低温标注压日期（既有）。195 单测 + 两 E2E + 80 端点 HTTP 全过。Gate 2 PASS；2026-11-09 用户确认 commit & push（与轮 1 一同推送上线）。"
    gates:
      gate2: { status: PASS, report: 05-reports/gate2-block-options-2-round2.md }
    artifacts:
      reports:
        - 05-reports/gate2-block-options-2-round2.md
  - module: admin-redesign
    title: "管理端「台历工房」视觉重设计（分区块化+衬线分区头+分区导航，纯 CSS/导航层）"
    stages:
      design:
        status: complete
        note: "2026-10-29 $frontend-design 流程；用户拍板 A/A/A（台历工房/保持顺序/只动 CSS+导航）。计划自审：暖纸+衬线为既有品牌延续（deliberate），差异化锚点取渲染器 hairline 与台历页眉语言。"
      code:
        status: complete
        note: "2026-10-29 已实现并验证：<style> 全量重写（分区块化/发丝线/衬线分区头/胶囊按钮/新 token，DOM id/JS/文案不动）+ 工具条内分区导航（scroll-spy 区间判定兼容双列+showView 重算）+ 空态提示/暗色对比/链接默认蓝修复。134 单测+E2E+几何断言（42px/吸顶/390px）全过。Gate 2 PASS 待用户验收，未提交。报告 05-reports/gate2-admin-redesign.md"
    artifacts:
      reports:
        - 05-reports/gate2-admin-redesign.md
  - module: admin-redesign-iter2
    title: "管理端设计收敛迭代（空态引导/按钮分级/暗色提亮）与可发现性补丁"
    stages:
      design:
        status: complete
        note: "2026-10-29 用户对线上暗色截图反馈'还是太乱'+每日一图/生日版式找不到。诊断：空态裸奔/按钮碎圈/两栏标题竞争/暗色发闷/间距过松；可发现性为设计失误（积木藏在编辑器无提示、自动行为无说明）。"
      code:
        status: complete
        note: "2026-10-29 已实现并验证：空态引导×3、按钮分级（区域淡底/工具条描边）、间距收紧、右栏标题降级、暗色提亮、一言横排、每日一图与生日版式提示、quote_plan 旧文案更正。134 单测+E2E+暗色视觉断言全过（零测试改动）。Gate 2 PASS，随 b8f1df9 提交推送；同日附录修复用户实测四点（工具条贴顶/导航可点击性/纪念日焦点/窄屏换行）+导航点击高亮锁定，待 commit。报告 05-reports/gate2-admin-redesign-iter2.md"
    artifacts:
      reports:
        - 05-reports/gate2-admin-redesign-iter2.md
  - module: admin-tabs
    title: "管理端页签制重构（五功能域页签，单页长滚动→每次一域）"
    stages:
      design:
        status: complete
        note: "2026-10-30 用户第三轮反馈'还是太乱'，诊断前两轮调样式已达上限、该动信息架构；Gate 1 PASS 用户拍板页签制/预览归设备/E2E 自适配。"
      code:
        status: complete
        note: "2026-10-30 已实现并验证：五页签 data-tab 显隐（DOM id/渲染函数不动）、scroll-spy 删除、设备页签独占布局收窄居中、切页签回顶。134 单测+两条 E2E（13+1 处 tab 适配）+五页签视觉探测全过。Gate 2 PASS 待用户验收，未提交。报告 05-reports/gate2-admin-tabs.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-admin-tabs.md
      reports:
        - 05-reports/gate2-admin-tabs.md
  - module: experience-pack-1
    title: "体验包一轮：每日一图积木、生日特别版式、拉取间隔可调、ICS 源启停"
    stages:
      design:
        status: complete
        note: "2026-10-29 增量 Gate 1 PASS，用户按推荐执行（七项打包分两轮：轮 1 内容与设备体验 / 轮 2 数据与治理；wallpaper 双模式；备份不嵌素材）。"
      code:
        status: complete
        note: "2026-10-29 轮 1 已实现并验证：wallpaper 积木（DESIGN 排除泛化分支修复渲染纯白 P0）、anniv_today 装饰框、FETCH_INTERVAL env+dash.sh 消费、ICS 对象数组启停。131 单测+E2E+像素冒烟全过。Gate 2 PASS 待用户验收，未提交。报告 05-reports/gate2-experience-pack-1.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-experience-pack-1.md
      api:
        - 02-detailed/api/api-experience-pack-1.md
      reports:
        - 05-reports/gate1-experience-pack-1.md
        - 05-reports/gate2-experience-pack-1.md
  - module: experience-pack-1-round2
    title: "体验包二轮：一键全量备份/恢复、数据源健康历史点阵、docs 单一来源"
    stages:
      design:
        status: complete
        note: "2026-10-29 轮 2（同 Gate 1 打板）：备份 zip 白名单三成员不嵌素材（OSS key 复用，gc_assets=False 防 GC 误删）；健康历史单 JSON 快照 7 天+SVG 点阵；docs 走 /docs 路由+Dockerfile COPY。"
      code:
        status: complete
        note: "2026-10-29 轮 2 已实现并验证：备份/恢复端点（round-trip+坏 zip 400）+管理端按钮；health_history.py+/admin/api/sources/history+SVG 点阵（绿红灰）；/docs 路由（穿越 404 实测）+删 static/docs 双份。134 单测+E2E+探测全过。Gate 2 PASS 待用户验收，未提交。报告 05-reports/gate2-experience-pack-1-round2.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-experience-pack-1.md
      api:
        - 02-detailed/api/api-experience-pack-1.md
      reports:
        - 05-reports/gate1-experience-pack-1.md
        - 05-reports/gate2-experience-pack-1-round2.md
  - module: credits
    title: "开源组件说明页 /credits（双语+主题，AGPL/GPL 署名，FBInk 许可更正）"
    stages:
      design:
        status: complete
        note: "2026-10-29 增量 Gate 1 PASS，用户按推荐执行（落地页入口+手写字典）。许可证一手核实：FBInk 实为 GPL-3.0+ 非 MIT（bin/README 误标已更正），recurring-ical-events LGPL-3.0+。"
      code:
        status: complete
        note: "2026-10-29 已实现并验证：/credits Jinja 页（双语/主题/品牌头）+ 落地页页脚入口 + 接口目录登记 + bin/README 更正。128 单测+E2E PASS（修复 Jinja group.items 方法陷阱 500）。Gate 2 PASS，随 c0c4995 提交推送。报告 05-reports/gate2-credits.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-credits.md
      api:
        - 02-detailed/api/api-credits.md
      reports:
        - 05-reports/gate1-credits.md
        - 05-reports/gate2-credits.md
  - module: quote-library-refresh
    title: "语料库刷新机制（管理端手动按钮+7 天自动 TTL，data/ 持久化+热替换）"
    stages:
      design:
        status: complete
        note: "2026-10-27 增量 Gate 1 PASS，用户按推荐执行（7 天自动/行内按钮/失败健康行+toast/脚本薄封装）。"
      code:
        status: complete
        note: "2026-10-27 已实现并验证：refresh_library（加固拉取+过滤+原子写 data/+热替换+<100 拒写+内置忙守卫）；加载 data/ 优先内置兜底；自动 7 天 TTL 挂 ICS 线程；手动 POST quotes-refresh 后台线程+数据源卡按钮+toast；徽标 library 有库即正常；脚本薄封装。124 单测+E2E+并发冒烟+真实网络自动刷新跑通全过。验证抓出并修复 P0（Event 当锁致刷新必崩+双重加锁死锁）。Gate 2 PASS，随 2a62f3d 提交推送（与 quote-resilience、quote-library 同批）。报告 05-reports/gate2-quote-library-refresh.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-quote-library-refresh.md
      api:
        - 02-detailed/api/api-quote-library-refresh.md
      interaction:
        - 02-detailed/interaction/interaction-quote-library-refresh.md
      reports:
        - 05-reports/gate1-quote-library-refresh.md
        - 05-reports/gate2-quote-library-refresh.md
  - module: quote-library
    title: "一言语料库本地化（7,684 条内置+12 分类管理端筛选，新默认模式，AGPL 署名）"
    stages:
      design:
        status: complete
        note: "2026-10-27 增量。Gate 1 对比本地化 vs 自部署后端（后者运维成本与产品形态不匹配否决）；用户拍板 A+A2。官方 sentences-bundle 已按分类拆分，jsDelivr fastly 可达；协议 AGPL-3.0。"
      code:
        status: complete
        note: "2026-10-27 已实现并验证：quotes_library.json 内置（7,684 条/756KB）；模式 library(新默认)/online/custom，offline 迁移；library_types a-l 校验；library_quote 确定性选句+兜底；管理端三模式+12 分类复选（中英）；英文 library 不联网；update_quotes.py 加固重建；README 署名。120 单测+E2E PASS（顺带密闭化 test_system_options 真实联网）。Gate 2 PASS，随 2a62f3d 提交推送。报告 05-reports/gate2-quote-library.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-quote-library.md
      api:
        - 02-detailed/api/api-quote-library.md
      interaction:
        - 02-detailed/interaction/interaction-quote-library.md
      reports:
        - 05-reports/gate1-quote-library.md
        - 05-reports/gate2-quote-library.md
  - module: quote-resilience
    title: "一言在线获取韧性（CF 跨洋链路超时：拆分超时+重试+上次成功粘性缓存）"
    stages:
      design:
        status: complete
        note: "2026-10-26 增量。D0 服务器实测定位根因（请求合规官方文档；阿里云北京→Cloudflare 洛杉矶 POP 晚高峰 ~80% 丢包撞穿 8s 读超时，international 同 IP 换域无效）；Gate 1 PASS 用户按推荐执行（韧性包+英文同步）。"
      code:
        status: complete
        note: "2026-10-26 已实现并验证：超时 (5,12)+失败重试一次+粘性缓存 ≤7 天（中英两路）；修复 _days_old 带时区崩溃 bug；117 单测 + E2E PASS。Gate 2 PASS，随 2a62f3d 提交推送（后续 quote-library 上线后在线模式为可选项）。报告 05-reports/gate2-quote-resilience.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-quote-resilience.md
      reports:
        - 05-reports/gate1-quote-resilience.md
        - 05-reports/gate2-quote-resilience.md
  - module: weather-sources-selfupdate
    title: "体感温度、天气突变提醒（页眉）、数据源健康卡与 dash.sh 自更新"
    stages:
      design:
        status: complete
        note: "2026-10-26 增量 Gate 1 PASS，用户按推荐执行（自更新校验+自动重启/提醒走页眉/体感字段+开关/顺序体感→提醒→健康→自更新）。"
      code:
        status: complete
        note: "2026-10-26 四项实现并验证：体感（字段+show_feels）、突变提醒（past_days 昨日切分+页眉 notes）、健康页（quotes/aqi/ics 状态+/admin/api/sources+侧栏卡）、dash.sh 自更新（镜像内置+/api/v1/script+md5 校验原子替换重启，harness 四分支）。112 单测 + 2 E2E PASS。Gate 2 PASS，随 b0ba151 提交推送；设备需最后一次手动 scp 引导自更新。报告 05-reports/gate2-weather-sources-selfupdate.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-weather-sources-selfupdate.md
      api:
        - 02-detailed/api/api-weather-sources-selfupdate.md
      interaction:
        - 02-detailed/interaction/interaction-weather-sources-selfupdate.md
      reports:
        - 05-reports/gate1-weather-sources-selfupdate.md
        - 05-reports/gate2-weather-sources-selfupdate.md
  - module: sysopt-layout-fix
    title: "外观面板系统/文字选项排版修复（时钟 choice 单选钮重叠·点档位文字激活错误项·开关漂移）"
    stages:
      design:
        status: complete
        note: "2026-10-26 增量。D0 实测复现定根因（renderSystemOptions/renderTextOptions 复用样式卡 CSS）；Gate 1 PASS，用户确认方案 A（行式选项布局与样式卡解耦）。无架构/接口/文案变更，不单独出 api/interaction 文档。"
      code:
        status: complete
        note: "2026-10-26 已实现并验证：opt-list/opt-row/opt-pick 行式布局+改选焦点恢复+legend 切换；两条 E2E PASS（含时钟三档钮两两不重叠/点档位文字激活该档/控件 inside 断言）；数据样式卡与服务端零改动。Gate 2 PASS，随 8277d50 提交推送。报告 05-reports/gate2-sysopt-layout-fix.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-sysopt-layout-fix.md
      reports:
        - 05-reports/gate1-sysopt-layout-fix.md
        - 05-reports/gate2-sysopt-layout-fix.md
  - module: schedule-presets-clock12
    title: "个人日程（ICS+纪念日/倒计时+月历标记）、版面快照与时钟 12 小时制（AM/PM 完整版）"
    stages:
      design:
        status: complete
        note: "2026-10-25 增量 Gate 1 PASS，用户拍板 1A/2A/3B/4A；叠加未提交的 editor-manage 一轮开发。"
      code:
        status: complete
        note: "2026-10-26 三阶段实现并验证：时钟 12h 完整版（服务端 schema/metrics/字形/env/预览 + dash.sh 可变 token 循环，旧设备静默兼容）；版面快照 presets（整包快照+管理端应用/覆盖/导出）；个人日程（ics.py SSRF 加固 + icalendar/recurring-ical-events + 纪念日/倒计时/月历事件点/新字段/日程卡）。108 项单测 OK + 两条 E2E PASS + dash.sh harness 时钟三模式；过程中修 settings ics 缺键容错（防旧配置降级）与 12h 后缀冗余局刷，并修复上轮遗留 fetch harness 损坏。Gate 2 PASS，随 8277d50 提交推送；12h 需拷贝新版 dash.sh 到设备。报告 05-reports/gate2-schedule-presets-clock12.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-schedule-presets-clock12.md
      api:
        - 02-detailed/api/api-schedule-presets-clock12.md
      interaction:
        - 02-detailed/interaction/interaction-schedule-presets-clock12.md
      reports:
        - 05-reports/gate1-schedule-presets-clock12.md
        - 05-reports/gate2-schedule-presets-clock12.md
  - module: editor-manage
    title: "编辑器内管理抽屉与系统积木自定义扩展（选项包+周起始日+文字字号+通用边框+z序）"
    stages:
      design:
        status: complete
        note: "2026-10-24 增量 Gate 1 PASS，用户拍板 1A+2B；勘察发现 grid.show_lunar 死选项与月历偏移漏传 options 两个存量 bug 一并修复。"
      code:
        status: complete
        note: "2026-10-24 已实现并通过验证：100 项单测 OK、两条 E2E PASS（含抽屉全流程）。系统选项新增 show_notes/show_range/show_icon/quote size/week_start/border(除clock)/文字 size+align UI/z 序按钮；修复 grid.show_lunar 死选项与月历偏移漏传 options。Gate 2 PASS，随 8277d50 提交推送。报告 05-reports/gate2-editor-manage.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-editor-manage.md
      api:
        - 02-detailed/api/api-editor-manage.md
      interaction:
        - 02-detailed/interaction/interaction-editor-manage.md
      reports:
        - 05-reports/gate1-editor-manage.md
        - 05-reports/gate2-editor-manage.md
  - module: widget-manager
    title: "我的积木管理卡片、图片素材链路六项修复与版面编辑对齐吸附"
    stages:
      design:
        status: complete
        note: "2026-10-23 增量 Gate 1 PASS，用户确认按推荐执行（管理卡片+智能吸附+全量链路修复）。"
      code:
        status: complete
        note: "2026-10-23 已实现并通过验证：90 项单测 OK、两个 Playwright E2E PASS（顺带修复两脚本自 81aab26 起的选择器过期）。过程中修复存量 bug：layout.py STYLES 过期常量拒绝 horizontal/grid 定义；compose 不透传 OSS_*。Gate 2 PASS，用户 commit & push 确认（71337a1），CI/CD 自动部署。报告 05-reports/gate2-widget-manager.md"
    artifacts:
      prd:
        - 02-detailed/prd/prd-widget-manager.md
      api:
        - 02-detailed/api/api-widget-manager.md
      interaction:
        - 02-detailed/interaction/interaction-widget-manager.md
      reports:
        - 05-reports/gate1-widget-manager.md
        - 05-reports/gate2-widget-manager.md
  - module: adaptive-data-styles
    title: "按数据提供适用样式、画布实例外观与schema3兼容"
    stages:
      design:
        status: complete
        note: "2026-10-17 D0–D4与Gate1 PASS，用户已选按页面设置并回复确认四样式设计。"
      code:
        status: complete
        note: "2026-10-17 四样式/字段筛选/实例覆盖/schema3已实现，78项测试与两套浏览器回归通过，Gate2 PASS。用户commit & push确认本地结果并授权与前轮一起提交推送，前轮真机待办保留。"
    artifacts:
      prd:
        - 02-detailed/prd/prd-adaptive-data-styles.md
      api:
        - 02-detailed/api/api-adaptive-data-styles.md
      interaction:
        - 02-detailed/interaction/interaction-adaptive-data-styles.md
      reports:
        - 05-reports/gate1-adaptive-data-styles.md
        - 05-reports/gate2-adaptive-data-styles.md
  - module: admin-refinement
    title: "管理端八项体验反馈、设备确认400兼容与状态持久化"
    stages:
      design:
        status: complete
        note: "2026-10-16 增量D0–D4与Gate1 PASS，用户confirm确认。旧wget请求格式已模拟复现400。"
      code:
        status: complete
        note: "2026-10-16 八项体验与确认格式/持久化已实现；69项单测、编译、shell与浏览器回归通过。2026-10-17用户commit & push接受本地结果并授权提交推送，Gate2 WARN真机验收继续保留。"
    artifacts:
      prd:
        - 02-detailed/prd/prd-admin-refinement.md
      api:
        - 02-detailed/api/api-admin-refinement.md
      interaction:
        - 02-detailed/interaction/interaction-admin-refinement.md
      reports:
        - 05-reports/gate1-admin-refinement.md
        - 05-reports/gate2-admin-refinement.md
  - module: admin-feedback
    title: "管理端五条浏览器反馈：LogoLoom 标志、样式卡、预览语义、设备状态与退出按钮"
    stages:
      design:
        status: complete
        note: "2026-10-16 增量设计完成，Gate 1 PASS，用户 yes 确认。"
      code:
        status: complete
        note: "2026-10-16 五项反馈已实现；58项测试、编译、shell语法与中英/明暗/窄屏浏览器验证通过。Gate 2 WARN 用户已回复确认接受，本地交付确认完成，Kindle真机验收保留待办。未提交部署。"
    artifacts:
      prd:
        - 02-detailed/prd/prd-admin-feedback.md
      api:
        - 02-detailed/api/api-admin-feedback.md
      interaction:
        - 02-detailed/interaction/interaction-admin-feedback.md
      reports:
        - 05-reports/gate1-admin-feedback.md
        - 05-reports/gate2-admin-feedback.md
  - module: v2-pages
    title: "v2.1 页面集与显示治理（启动清屏 + 五页面集 + 双导航 + 三月预裁翻月）"
    stages:
      design:
        status: complete
        note: "D0-D4 + Gate 1 PASS（2026-10-09）；报告见 05-reports/gate1-v2-pages.md"
      code:
        status: complete
        note: "B1-B7 + 真机验收 + Gate 2 PASS（2026-10-10）：五页/env 契约/路由/dash.sh v2.1/tapread freestanding/滑动翻月/轮播圈清/防锁死；实现偏差见 api 文档附录；报告 05-reports/gate2-v2-pages.md"
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v1.0)
        - 00-architecture/application-arch.md (v1.0)
        - 00-architecture/function-list.md (v1.0)
      prd:
        - 02-detailed/prd/prd-v2-pages.md (v1.0)
      api:
        - 02-detailed/api/api-v2-pages.md (v1.0)
      interaction:
        - 02-detailed/interaction/interaction-v2-pages.md (v1.0)
      reports:
        - 05-reports/gate1-v2-pages.md
  - module: web-admin
    title: "Web 管理端（页面集与页序 / 每页轮播停留 / 一言来源 / 城市搜索设定 / 预览 / 设备状态 / 导入导出恢复默认，口令登录，云端优先下发）"
    stages:
      design:
        status: complete
        note: "D0 澄清（8 项决策锁定）→ D1 BA v1.2/AA v1.2/FL v1.1 级联 → D2 PRD → D3 API（单例配置聚合根、A-1~A-10、E-1~E-3）→ D4 PageSpec → Gate 1 PASS（2026-10-10）；报告见 05-reports/gate1-web-admin.md"
      code:
        status: complete
        note: "B1-B7 已实现（2026-10-10）。Gate 2 WARN：服务端单测/HTTP/浏览器已通过；真机页序、停留与下发状态待用户确认。报告 05-reports/gate2-web-admin.md"
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v1.2)
        - 00-architecture/application-arch.md (v1.2)
        - 00-architecture/function-list.md (v1.1)
      prd:
        - 02-detailed/prd/prd-web-admin.md (v1.0)
      api:
        - 02-detailed/api/api-web-admin.md (v1.0)
      interaction:
        - 02-detailed/interaction/interaction-web-admin.md (v1.0)
      conventions:
        - 01-solution/common-spec/enum-pool.md (v1.0, §1 web-admin + §2 v2-pages 回填)
      reports:
        - 05-reports/gate1-web-admin.md
        - 05-reports/gate2-web-admin.md
  - module: en-locale
    title: "双语画面与网页语言（天气台历.sh 中文 / WeatherCalendar.sh 英文；首页与管理端 Cookie 切换）"
    stages:
      design:
        status: complete
        note: "2026-10-11 增量 Gate 1 PASS，用户已确认后进入代码。方案丁 + 语言单按钮 + 系统深色 + 英文农历/干支。英文一言为 ZenQuotes 当日一句，失败或过宽用本地短句（API v1.3）。"
      code:
        status: complete
        note: "2026-10-11 增量已实现。Gate 2 WARN：单测 26 项、浏览器单按钮与系统深色、英文农历/黄历/页脚已通过；Kindle 真机未验证。报告 05-reports/gate2-en-locale.md。"
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v1.4)
        - 00-architecture/application-arch.md (v1.4)
        - 00-architecture/function-list.md (v1.3)
      prd:
        - 02-detailed/prd/prd-en-locale.md (v1.2)
      api:
        - 02-detailed/api/api-en-locale.md (v1.2)
      interaction:
        - 02-detailed/interaction/interaction-en-locale.md (v1.2)
      conventions:
        - 01-solution/common-spec/enum-pool.md (v1.1, §3 ui_lang)
      reports:
        - 05-reports/gate1-en-locale.md
        - 05-reports/gate2-en-locale.md
  - module: api-view
    title: "接口阅读页（首页上的数据接口在浏览器里显示阅读页，设备与脚本仍取原来的 JSON、env 和 PNG）"
    stages:
      design:
        status: complete
        note: "2026-10-11 冷启动。Gate 1 PASS，用户已确认四条范围。BA/AA/FL v1.5/v1.5/v1.4。"
      code:
        status: complete
        note: "2026-10-11 已实现。Gate 2 PASS，报告 05-reports/gate2-api-view.md。须用户确认后才算交付。未提交。"
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v1.5)
        - 00-architecture/application-arch.md (v1.5)
        - 00-architecture/function-list.md (v1.4)
      prd:
        - 02-detailed/prd/prd-api-view.md (v1.0)
      api:
        - 02-detailed/api/api-api-view.md (v1.0)
      interaction:
        - 02-detailed/interaction/interaction-api-view.md (v1.0)
      reports:
        - 05-reports/gate1-api-view.md
        - 05-reports/gate2-api-view.md
  - module: admin-back
    title: "管理端返回首页（页顶链接回网站首页，三种版面都可见）"
    stages:
      design:
        status: complete
        note: "2026-10-11 增量。Gate 1 PASS，用户已确认五条范围。"
      code:
        status: complete
        note: "2026-10-11 已实现。Gate 2 PASS，报告 05-reports/gate2-admin-back.md。须用户确认后才算交付。未提交。"
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v1.6)
        - 00-architecture/application-arch.md (v1.6)
        - 00-architecture/function-list.md (v1.5)
      prd:
        - 02-detailed/prd/prd-admin-back.md (v1.0)
      api:
        - 02-detailed/api/api-admin-back.md (v1.0)
      interaction:
        - 02-detailed/interaction/interaction-admin-back.md (v1.0)
      reports:
        - 05-reports/gate1-admin-back.md
        - 05-reports/gate2-admin-back.md
  - module: web-chrome
    title: "网页外观（登录卡与顶栏按钮、图片承载页、深色控件、深浅色切换）"
    stages:
      design:
        status: complete
        note: "2026-10-15 冷启动。D0–D4 完成。Gate 1 PASS，用户已确认六条。报告 05-reports/gate1-web-chrome.md"
      code:
        status: complete
        note: "2026-10-15 已实现。Gate 2 PASS，报告 05-reports/gate2-web-chrome.md。须用户确认后才算交付。未提交。"
    artifacts:
      architecture:
        - 00-architecture/business-arch.md (v1.7)
        - 00-architecture/application-arch.md (v1.7)
        - 00-architecture/function-list.md (v1.6)
      prd:
        - 02-detailed/prd/prd-web-chrome.md (v1.0)
      api:
        - 02-detailed/api/api-web-chrome.md (v1.0)
      interaction:
        - 02-detailed/interaction/interaction-web-chrome.md (v1.0)
      conventions:
        - 01-solution/common-spec/enum-pool.md (v1.2, §4 ui_theme)
      reports:
        - 05-reports/gate1-web-chrome.md
        - 05-reports/gate2-web-chrome.md
reference: []
modules:
  - name: onboarding
    title: "接入与知识库冷启动"
    stages:
      requirement: { status: complete, note: "profile 骨架 + README 溯源知识库（2026-09-27）" }
      design: { status: complete, note: "架构三文档已由 v2-pages 模块一并建立（2026-10-09）" }
---
