// Run against an isolated Flask test server with mocked weather/storage.
// Set PLAYWRIGHT_MODULE and UI_TEST_BROWSER if Playwright is outside node_modules.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const base = process.env.UI_TEST_BASE || 'http://127.0.0.1:8766';
const output = process.env.UI_TEST_OUTPUT || path.join(__dirname, '../data/ui-refinement');
fs.mkdirSync(output, {recursive:true});

(async () => {
  const browser = await chromium.launch({headless:true, ...(process.env.UI_TEST_BROWSER ? {executablePath:process.env.UI_TEST_BROWSER} : {})});
  const page = await browser.newPage({viewport:{width:1059,height:964}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('dialog', dialog => dialog.accept());
  let savedPayload;
  await page.route('**/admin/api/settings/save', async route => {
    savedPayload = route.request().postDataJSON();
    await route.fulfill({json:{ok:true,data:{settings:savedPayload,settings_version:'ui-test',location_changed:false}}});
  });
  async function save() {
    const response = page.waitForResponse(r => r.url().endsWith('/settings/save'));
    await page.locator('#save-btn').click();
    await response;
    await page.locator('#save-btn:enabled').waitFor();
    return structuredClone(savedPayload);
  }
  async function edit(index = 0) {
    await page.locator('#page-list button').filter({hasText:/编辑版面|Edit layout/}).nth(index).click();
    await page.locator('#canvas-modal').waitFor({state:'visible'});
    await page.locator('#stage').waitFor({state:'visible'});
  }
  // 数据积木在主视图「我的积木」卡片新建/编辑，弹窗内只负责放置。
  async function create(name) {
    await page.locator('#widget-add').click();
    await page.locator('#widget-name').fill(name);
    await page.locator('#widget-fields input').first().check();
    await page.locator('#widget-save').click();
    await page.locator('#widget-form').waitFor({state:'hidden'});
    await page.locator('#widget-list .widget-row .w-name').filter({hasText:name}).first().waitFor();
  }
  async function placeFirst() {
    await page.locator('#palette-mine .widget-row .w-add').first().click();
  }
  async function tab(name) {
    await page.locator(`#side-nav .side-item[data-section=${name}]`).click();
  }
  await page.goto(base + '/admin?lang=zh');
  await page.locator('#password').fill(process.env.UI_TEST_PASSWORD || 'local-ui-verification');
  await page.locator('#login-btn').click();
  await page.locator('#view-settings').waitFor({state:'visible'});
  const pageCount = await page.locator('#page-list .page-row').count();
  assert.equal(await page.locator('#card-pages .section-head #add-page').count(), 1);
  assert.equal(await page.locator('.main-bar #save-btn').count(), 1);
  // 侧栏制：分区总览常驻 + 分区级脏点 + hash 路由 + 城市/一言拆平
  assert.equal(await page.locator('#side-nav .side-item[data-section]').count(), 6);
  assert.equal(await page.locator('[data-dirty-dot="pages"]').isVisible(), false);
  const dwellProbe = page.locator('#page-list .page-row input[type=number]').first();
  const dwellBase = await dwellProbe.inputValue();
  await dwellProbe.fill(String(Number(dwellBase) + 1));
  assert.equal(await page.locator('[data-dirty-dot="pages"]').isVisible(), true);
  assert.match(await page.locator('#toolbar-status').innerText(), /1\s*处未保存|1\s*sections unsaved/);
  await dwellProbe.fill(dwellBase);
  assert.equal(await page.locator('[data-dirty-dot="pages"]').isVisible(), false);
  await tab('schedule');
  assert.equal(page.url().includes('#section=schedule'), true);
  assert.match(await page.locator('#main-title').innerText(), /日程与倒计时|Schedule/);
  await tab('quote');
  assert.equal(await page.locator('#card-quote').isVisible(), true);
  assert.equal(await page.locator('#card-location').isVisible(), false);
  // admin-content-pack：来源四态 radio（语料库/在线/自定义/个人库）+ 个人库面板条件显隐
  assert.equal(await page.locator('#quote-modes input[name="quote-mode"]').count(), 4);
  assert.match(await page.locator('#quote-modes label').last().innerText(), /个人库|Personal/);
  assert.equal(await page.locator('#personal-box').isVisible(), false);
  await page.locator('#quote-modes input[value="personal"]').check();
  assert.equal(await page.locator('#personal-box').isVisible(), true);
  assert.equal(await page.locator('#quote-types').isVisible(), false);
  assert.equal(await page.locator('#custom-box').isVisible(), false);
  assert.match(await page.locator('#personal-info').innerText(), /尚未上传|No personal quote library/);
  assert.equal(await page.locator('#personal-upload').isDisabled(), true);
  await page.locator('#quote-modes input[value="library"]').check();
  assert.equal(await page.locator('#personal-box').isVisible(), false);
  // 数据积木字段按类分组展示（组名 + 组内多列）
  await tab('blocks');
  await page.locator('#widget-add').click();
  assert.ok(await page.locator('#widget-fields .field-group').count() >= 7, 'fields should be grouped');
  assert.match(await page.locator('#widget-fields .field-group-name').first().innerText(), /天气|Weather/);
  assert.equal(await page.locator('#widget-fields input').first().getAttribute('value'), 'weather.temperature');
  await page.locator('#widget-cancel').click();
  await tab('pages');
  assert.equal(await page.locator('#geo-btn').count(), 0);
  await page.locator('#add-page').click();
  await page.locator('#editor-page-name').fill('Discarded page');
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#page-list .page-row').count(), pageCount);
  assert.equal(await page.locator('#dirty-flag').isVisible(), false);
  assert.equal(await page.locator('#add-page').evaluate(el => el === document.activeElement), true);

  const dwell = page.locator('#page-list .page-row input[type=number]').first();
  await dwell.fill('65');
  await edit();
  const blockCount = await page.locator('#stage .block').count();
  assert.equal(await page.locator('#snap-toggle').isChecked(), true);
  await page.locator('#stage .block-remove').last().click();
  await page.locator('#cancel-editor').click();
  assert.equal(await dwell.inputValue(), '65');
  assert.equal(await page.locator('#page-list .page-row button').first().evaluate(el => el === document.activeElement), true);
  assert.equal(await page.locator('#dirty-flag').isVisible(), true);
  await edit();
  assert.equal(await page.locator('#stage .block').count(), blockCount);
  assert.equal(await page.locator('#palette-mine .widget-row').count(), 0);
  assert.equal(await page.locator('#def-editor').count(), 0);
  await page.locator('#close-editor').click();
  await tab('blocks');
  await create('Shared test');
  await tab('pages');
  await edit();
  await placeFirst();
  await page.locator('#close-editor').click();
  await edit(1);
  await placeFirst();
  await page.locator('#close-editor').click();
  let payload = await save();
  const defId = payload.widget_defs[0].id;
  assert.equal(payload.pages.filter(p => p.layout.some(b => b.def === defId)).length, 2);

  // 方向键微调：选中已放置积木后 ArrowRight 移动 1px。
  await edit();
  await page.locator('#stage .block').filter({hasText:'Shared test'}).last().click();
  await page.keyboard.press('ArrowRight');
  await page.locator('#close-editor').click();
  payload = await save();
  const moved = payload.pages.flatMap(p => p.layout).find(b => b.def === defId);
  assert.equal(moved.x, 57);

  // 卡片删除数据积木（确认框由 dialog 处理器接受），保存后从所有页面移除。
  await tab('blocks');
  await page.locator('#widget-list .widget-row .w-act.danger').first().click();
  payload = await save();
  assert.equal(payload.widget_defs.length, 0);
  assert.equal(payload.pages.some(p => p.layout.some(b => b.def === defId)), false);

  // 编辑器内抽屉：不关闭弹窗完成新建、放置与层级调整。
  await tab('pages');
  await edit();
  await page.locator('#palette-mine button.btn', {hasText:/管理我的积木|Manage my blocks/}).click();
  await page.locator('#widget-drawer:not([hidden])').waitFor();
  await page.locator('#wm-add').click();
  await page.locator('#wm-name').fill('Drawer block');
  await page.locator('#wm-fields input').first().check();
  await page.locator('#wm-save').click();
  await page.locator('#wm-list .widget-row .w-name').filter({hasText:'Drawer block'}).waitFor();
  await page.locator('#palette-mine .widget-row .w-name').filter({hasText:'Drawer block'}).waitFor();
  await page.locator('#wm-list .widget-row .w-place').first().click();
  await page.locator('#stage .block').filter({hasText:'Drawer block'}).waitFor();
  await page.locator('#stage .block').filter({hasText:'Drawer block'}).click();
  await page.locator('#layer-down:enabled').click();
  await page.locator('#layer-up:enabled').click();
  await page.locator('#wm-back').click();
  await page.locator('#close-editor').click();
  payload = await save();
  assert.equal(payload.widget_defs.some(d => d.name === 'Drawer block'), true);
  assert.equal(payload.pages.some(p => p.layout.some(b => b.def === payload.widget_defs[0].id)), true);

  // 未配置 OSS：上传按钮禁用，选文件后不应发出上传请求。
  let uploadHit = false;
  let finishUpload;
  const uploadGate = new Promise(resolve => { finishUpload = resolve; });
  await tab('pages');
  await page.route('**/admin/api/assets', async route => {
    uploadHit = true;
    await uploadGate;
    await route.fulfill({json:{ok:true,data:{asset:{id:'a12345678',key:'test.png'}}}});
  });
  await edit();
  assert.equal(await page.locator('#palette-mine button.btn', {hasText:/上传图片|Upload image/}).first().isDisabled(), true);
  await page.locator('#image-file').setInputFiles({name:'test.png',mimeType:'image/png',buffer:Buffer.from('mock image')});
  await page.waitForTimeout(300);
  assert.equal(uploadHit, false);
  await page.locator('#cancel-editor').click();

  // 配置 OSS 后：迟到的上传响应不得进入已取消的编辑草稿。
  await page.route('**/admin/api/widget-catalog', async route => {
    const response = await route.fetch();
    const body = await response.json();
    body.data.storage = {type:'oss', configured:true};
    await route.fulfill({json:body});
  });
  await page.reload();
  await page.locator('#view-settings').waitFor({state:'visible'});
  await edit();
  const uploadRequest = page.waitForRequest('**/admin/api/assets');
  await page.locator('#image-file').setInputFiles({name:'test.png',mimeType:'image/png',buffer:Buffer.from('mock image')});
  await uploadRequest;
  await page.locator('#cancel-editor').click();
  const uploadResponse = page.waitForResponse('**/admin/api/assets');
  finishUpload();
  await uploadResponse;
  payload = await save();
  assert.equal(payload.assets.some(a => a.id === 'a12345678'), false);

  // Simulate a slower old query, then choose the new query with the keyboard.
  const geoQueries = [];
  await page.route('**/admin/api/geocode?*', async route => {
    const q = new URL(route.request().url()).searchParams.get('q');
    geoQueries.push(q);
    if (q === 'old') await new Promise(resolve => setTimeout(resolve, 700));
    await route.fulfill({json:{ok:true,data:{candidates:[{name:q,admin1:'Test',country:'CN',latitude:30,longitude:120,timezone:'Asia/Shanghai'}]}}}).catch(() => {});
  });
  await tab('env');
  const geo = page.locator('#geo-q');
  await geo.fill('old');
  await page.waitForRequest('**/admin/api/geocode?q=old');
  await geo.fill('杭州');
  await page.locator('#geo-list button').filter({hasText:'杭州'}).waitFor();
  await page.waitForTimeout(750);
  assert.match(await page.locator('#geo-list').innerText(), /杭州/);
  assert.doesNotMatch(await page.locator('#geo-list').innerText(), /old/);
  await geo.press('ArrowDown');
  await geo.press('Enter');
  assert.equal(await page.locator('#loc-name').inputValue(), '杭州');
  assert.equal(await geo.getAttribute('aria-expanded'), 'false');
  const beforeComposition = geoQueries.length;
  await geo.dispatchEvent('compositionstart');
  await geo.fill('北京');
  await page.waitForTimeout(500);
  assert.equal(geoQueries.length, beforeComposition);
  await geo.dispatchEvent('compositionend');
  await page.locator('#geo-list button').filter({hasText:'北京'}).waitFor();
  await geo.press('Escape');
  assert.equal(await geo.getAttribute('aria-expanded'), 'false');
  assert.equal((await geo.boundingBox()).height, 42);

  // 显示单位：城市分区内切 ℉ / 风力等级 / 国标，保存载荷带 units
  await page.locator('#units-box input[data-unit=temp][value=f]').check();
  await page.locator('#units-box input[data-unit=wind][value=bft]').check();
  await page.locator('#units-box input[data-unit=aqi][value=cn]').check();
  assert.equal(await page.locator('[data-dirty-dot="env"]').isVisible(), true);
  payload = await save();
  assert.deepEqual(payload.units, {temp:'f', wind:'bft', aqi:'cn'});

  // admin-content-pack：个人库上传（路由 mock，不写服务端）——成功 toast/库信息刷新/不自动保存；失败 inline 逐条 details
  await tab('quote');
  await page.locator('#quote-modes input[value="personal"]').check();
  await page.route('**/admin/api/quotes-personal', route => route.fulfill({json:{ok:true,data:{count:3,uploaded_at:'2026-11-24T04:00:00+00:00'}}}));
  await page.route('**/admin/api/sources', async route => {
    const response = await route.fetch();
    const body = await response.json();
    const quote = (body.data.sources || []).find(s => s.id === 'quote');
    if (quote) { quote.personal_count = 3; quote.personal_updated = '2026-11-24T04:00:00+00:00'; }
    await route.fulfill({json:body});
  });
  const statusBeforeUpload = await page.locator('#toolbar-status').innerText();
  await page.locator('#personal-file').setInputFiles({name:'personal.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({schema_version:1,quotes:[{text:'此心安处是吾乡。',from:'苏轼《定风波》'}]}))});
  assert.equal(await page.locator('#personal-upload').isEnabled(), true);
  const uploadOk = page.waitForResponse(r => r.url().endsWith('/admin/api/quotes-personal') && r.status() === 200);
  await page.locator('#personal-upload').click();
  await uploadOk;
  await page.locator('#personal-info').filter({hasText:/3\s*条|3 entries/}).waitFor();
  assert.match(await page.locator('#toast').innerText(), /已上传 3 条|3 entries uploaded/);
  assert.equal(await page.locator('#toolbar-status').innerText(), statusBeforeUpload); // 上传不标脏、不自动保存
  await page.unroute('**/admin/api/quotes-personal');
  await page.route('**/admin/api/quotes-personal', route => route.fulfill({status:400,json:{ok:false,error:{code:'QUOTES_PERSONAL_INVALID',message:'个人语录库校验失败',details:[
    {index:1,field:'text',code:'QUOTES_PERSONAL_INVALID',message:'文案须为 1–32 字且不含换行'},
    {index:2,field:'from',code:'QUOTES_PERSONAL_INVALID',message:'出处最多 16 字且不含换行'},
    {index:null,field:'quotes',code:'QUOTES_PERSONAL_INVALID',message:'语录须为 1–100 条的数组'}]}}}));
  await page.locator('#personal-file').setInputFiles({name:'bad.json',mimeType:'application/json',buffer:Buffer.from('{"schema_version":1,"quotes":[]}')});
  const uploadBad = page.waitForResponse(r => r.url().endsWith('/admin/api/quotes-personal') && r.status() === 400);
  await page.locator('#personal-upload').click();
  await uploadBad;
  assert.equal(await page.locator('#personal-error').isVisible(), true);
  assert.match(await page.locator('#personal-error').innerText(), /共 3 处问题|3 problems in total/);
  assert.equal(await page.locator('#personal-error details li').count(), 3);
  assert.match(await page.locator('#personal-error details li').first().textContent(), /#1/); // details 折叠态 innerText 为空，用 textContent
  assert.match(await page.locator('#personal-info').innerText(), /3\s*条|3 entries/); // 失败原库信息不变
  await page.locator('#quote-modes input[value="library"]').check();
  await page.unroute('**/admin/api/quotes-personal');
  await page.unroute('**/admin/api/sources');

  // admin-content-pack：健康数值折线——注入固定快照（含无值拍），断言 path 段数=有值连续段数 + units 标签 + 空态
  const at = (h) => new Date(Date.now() - h * 3600 * 1000).toISOString();
  const historyPayload = {ok:true,data:{sources:{
    aqi:[{at:at(6),ok:true,error:'',value:40},{at:at(5),ok:true,error:'',value:50},{at:at(4),ok:false,error:'x'},{at:at(3),ok:true,error:'',value:60},{at:at(2),ok:true,error:'',value:70}],
    weather:[{at:at(6),ok:true,error:'',value:20},{at:at(5),ok:false,error:'x'},{at:at(4),ok:true,error:'',value:24}],
    quote:[{at:at(6),ok:true,error:''}],ics:[],
    warning:[{at:at(3),ok:false,error:'',enabled:false},{at:at(2),ok:true,error:''},{at:at(1),ok:false,error:'和风预警接口连接失败'}]},units:{temp:'c',aqi:'us'}}};
  await page.route('**/admin/api/sources/history', route => route.fulfill({json:historyPayload}));
  await page.reload();
  await page.locator('#view-settings').waitFor({state:'visible'});
  await tab('device');
  await page.locator('.sources-lines .sl-row').first().waitFor();
  assert.equal(await page.locator('.sources-lines .sl-row').count(), 2);
  const segments = await page.evaluate(() => [...document.querySelectorAll('.sources-lines path')].map(p => (p.getAttribute('d').match(/M/g) || []).length));
  assert.deepEqual(segments, [2, 2]); // 无值拍断线：aqi [40,50]|[60,70]，weather [20]|[24]
  assert.match(await page.locator('.sources-lines .sl-row').first().innerText(), /美标|US/);
  assert.match(await page.locator('.sources-lines .sl-row').nth(1).innerText(), /℃/);
  assert.equal(await page.locator('.sources-history .sh-row').count(), 5); // weather-alert：新增天气预警行
  // weather-alert：点阵第五行三拍颜色（未配置灰 / 成功绿 / 失败红）与 tooltip
  const warnDots = await page.evaluate(() => {
    const row = [...document.querySelectorAll('.sources-history .sh-row')].find((r) => /天气预警|Weather alerts/.test(r.textContent));
    if (!row) return null;
    const tail = [...row.querySelectorAll('rect')].slice(-3);
    return {
      fills: tail.map((r) => r.getAttribute('fill')),
      titles: tail.map((r) => (r.querySelector('title') || {}).textContent || ''),
    };
  });
  assert.ok(warnDots, 'warning row missing in history grid');
  assert.deepEqual(warnDots.fills, ['var(--line)', '#2e9e5b', '#d64541']);
  assert.match(warnDots.titles[0], /未配置|Not configured/);
  assert.match(warnDots.titles[2], /和风预警接口连接失败/);
  assert.equal(await page.locator('.sources-lines svg').first().getAttribute('role'), 'img');
  historyPayload.data.units = {temp:'f',aqi:'cn'};
  historyPayload.data.sources.aqi = [{at:at(6),ok:true,error:''}];
  historyPayload.data.sources.weather = [];
  await page.reload();
  await page.locator('#view-settings').waitFor({state:'visible'});
  await tab('device');
  await page.locator('.sources-lines .sl-row').first().waitFor();
  assert.match(await page.locator('.sources-lines .sl-row').first().innerText(), /国标|CN/);
  assert.match(await page.locator('.sources-lines .sl-row').nth(1).innerText(), /℉/);
  assert.match(await page.locator('.sources-lines').innerText(), /近七日无数值记录|No values in the last 7 days/);
  assert.equal(await page.locator('.sources-lines path').count(), 0);
  await page.unroute('**/admin/api/sources/history');

  // weather-alert：数据源健康卡第五源 + 和风凭据表单（未配置/saved/env/保存/400/500/中英）
  let credGet = {ok:true,data:{credential_source:'none',has_key:false,api_host:''}};
  let warningSourceState = {id:'warning', ok:false, at:null, error:'', enabled:false};
  let postHandler = async route => route.fulfill({json:{ok:true,data:{credential_source:'saved',has_key:true,api_host:'abcxyz.qweatherapi.com'}}});
  let lastPost = null;
  let sourcesHits = 0;
  let keypairPosts = 0;
  const NEW_PUB = '-----BEGIN PUBLIC KEY-----\nNEWPUB\n-----END PUBLIC KEY-----';
  await page.route('**/admin/api/qweather-credentials/keypair', async route => {
    keypairPosts += 1;
    return route.fulfill({json:{ok:true,data:{public_key:NEW_PUB}}});
  });
  await page.route('**/admin/api/qweather-credentials', async route => {
    const req = route.request();
    if (req.method() === 'GET') return route.fulfill({json:credGet});
    lastPost = {method:req.method(), url:req.url(), headers:req.headers(), body:req.postDataJSON()};
    return postHandler(route);
  });
  await page.route('**/admin/api/sources', async route => {
    if (route.request().method() !== 'GET') return route.continue();
    sourcesHits += 1;
    await route.fulfill({json:{ok:true,data:{sources:[
      {id:'weather',ok:true,at:at(0),error:''},
      {id:'aqi',ok:true,at:at(0),error:''},
      {id:'quote',ok:true,at:at(0),error:'',library_count:7684},
      {id:'ics',ok:true,at:at(0),error:'',enabled:false},
      {id:'warning',...warningSourceState},
    ]}}});
  });
  async function loadDeviceTab() {
    await page.locator('#view-settings').waitFor({state:'visible'});
    await tab('device');
    await page.locator('#sources-body .source-row').nth(4).waitFor();
  }
  // 1) 未配置态：第五行「未配置」无时间无错误；引导可见；表单展开；KEY password 不回填
  await page.reload();
  await loadDeviceTab();
  assert.equal(await page.locator('#sources-body .source-row').count(), 5);
  const warnRow = page.locator('#sources-body .source-row').nth(4);
  assert.match(await warnRow.innerText(), /天气预警/);
  assert.match(await warnRow.locator('.badge').innerText(), /未配置/);
  assert.doesNotMatch(await warnRow.innerText(), /从未刷新|Never refreshed/);
  assert.equal(await warnRow.locator('.source-error').count(), 0);
  assert.equal(await page.locator('#qweather-guide').isVisible(), true);
  assert.equal(await page.locator('#qweather-env-hint').isVisible(), false);
  assert.equal(await page.locator('#qweather-form').isVisible(), true);
  assert.equal(await page.locator('#qweather-key').getAttribute('type'), 'password');
  assert.equal(await page.locator('#qweather-key').getAttribute('autocomplete'), 'off');
  assert.equal(await page.locator('#qweather-key').inputValue(), '');
  assert.match(await page.locator('#qweather-key').getAttribute('placeholder'), /填写和风 KEY|QWeather API KEY/);
  assert.equal(await page.locator('#qweather-host').inputValue(), '');
  assert.match(await page.locator('#qweather-host').getAttribute('placeholder'), /abcxyz\.qweatherapi\.com/);
  assert.equal(await page.locator('#qweather-edit').isVisible(), false);
  assert.match(await page.locator('#qweather-source').innerText(), /未配置|Not configured/);
  // 2) saved 态：来源已保存 · host；表单默认收起；点「修改凭据」展开；KEY 空 + 已保存 placeholder；host 回填
  credGet = {ok:true,data:{credential_source:'saved',has_key:true,api_host:'abcxyz.qweatherapi.com'}};
  warningSourceState = {id:'warning', ok:true, at:at(1), error:'', enabled:true};
  await page.reload();
  await loadDeviceTab();
  assert.match(await page.locator('#qweather-source').innerText(), /已保存|Saved/);
  assert.match(await page.locator('#qweather-source').innerText(), /abcxyz\.qweatherapi\.com/);
  assert.equal(await page.locator('#qweather-guide').isVisible(), false);
  assert.equal(await page.locator('#qweather-form').isVisible(), false);
  assert.equal(await page.locator('#qweather-edit').isVisible(), true);
  assert.match(await page.locator('#qweather-edit').innerText(), /修改凭据|Change credentials/);
  await page.locator('#qweather-edit').click();
  assert.equal(await page.locator('#qweather-form').isVisible(), true);
  assert.match(await page.locator('#qweather-edit').innerText(), /收起|Close/);
  assert.equal(await page.locator('#qweather-key').inputValue(), '');
  assert.match(await page.locator('#qweather-key').getAttribute('placeholder'), /已保存，留空不修改|Saved — leave blank to keep/);
  assert.equal(await page.locator('#qweather-host').inputValue(), 'abcxyz.qweatherapi.com');
  assert.match(await warnRow.locator('.badge').innerText(), /正常|OK/);
  // 3) env 态：来源「来自环境变量」；env 提示可见；表单默认收起
  credGet = {ok:true,data:{credential_source:'env',has_key:true,api_host:'abcxyz.qweatherapi.com'}};
  await page.reload();
  await loadDeviceTab();
  assert.match(await page.locator('#qweather-source').innerText(), /来自环境变量|From environment variables/);
  assert.equal(await page.locator('#qweather-env-hint').isVisible(), true);
  assert.equal(await page.locator('#qweather-guide').isVisible(), false);
  assert.equal(await page.locator('#qweather-form').isVisible(), false);
  assert.match(await page.locator('#qweather-key').getAttribute('placeholder'), /填写和风 KEY|QWeather API KEY/);
  // 4) 保存成功（refreshed=true）：保存中态、请求契约、toast、KEY 清空、表单收起、sources 刷新
  credGet = {ok:true,data:{credential_source:'none',has_key:false,api_host:''}};
  warningSourceState = {id:'warning', ok:false, at:null, error:'', enabled:false};
  await page.reload();
  await loadDeviceTab();
  await page.locator('#qweather-form').waitFor({state:'visible'});
  let releasePost; let postGate = new Promise(resolve => { releasePost = resolve; });
  postHandler = async route => {
    await postGate;
    return route.fulfill({json:{ok:true,data:{credential_source:'saved',has_key:true,api_host:'abcxyz.qweatherapi.com',refreshed:true,warning:{ok:true,at:at(0),error:'',enabled:true}}}});
  };
  credGet = {ok:true,data:{credential_source:'saved',has_key:true,api_host:'abcxyz.qweatherapi.com'}};
  warningSourceState = {id:'warning', ok:true, at:at(0), error:'', enabled:true};
  await page.locator('#qweather-key').fill('typed-key-xyz');
  await page.locator('#qweather-host').fill('abcxyz.qweatherapi.com');
  const hitsBefore = sourcesHits;
  const postDone = page.waitForResponse(r => r.url().endsWith('/admin/api/qweather-credentials') && r.request().method() === 'POST');
  await page.locator('#qweather-save').click();
  assert.equal(await page.locator('#qweather-save').isDisabled(), true);
  assert.match(await page.locator('#qweather-save').innerText(), /保存中|Saving/);
  releasePost(); postGate = null;
  await postDone;
  await page.locator('#toast').filter({hasText:/凭据已保存，天气预警已更新|Credentials saved\. Weather alerts updated\./}).waitFor();
  assert.equal(lastPost.method, 'POST');
  assert.match(lastPost.url, /\/admin\/api\/qweather-credentials$/);
  assert.deepEqual(lastPost.body, {auth_type:'apikey', key:'typed-key-xyz', api_host:'abcxyz.qweatherapi.com'});
  assert.equal(lastPost.headers['x-requested-with'], 'kindle-admin');
  await page.locator('#qweather-source').filter({hasText:/已保存|Saved/}).waitFor();
  assert.equal(await page.locator('#qweather-key').inputValue(), '');
  assert.equal(await page.locator('#qweather-form').isVisible(), false);
  assert.ok(sourcesHits > hitsBefore, 'sources must be refreshed after credential save');
  // 5) 保存成功但拉取失败（refreshed=false）：toast 二态 + 预警行失败与错误摘要
  await page.locator('#qweather-edit').click();
  await page.locator('#qweather-host').fill('abcxyz.qweatherapi.com');
  warningSourceState = {id:'warning', ok:false, at:at(0), error:'和风预警接口连接失败', enabled:true};
  postHandler = async route => route.fulfill({json:{ok:true,data:{credential_source:'saved',has_key:true,api_host:'abcxyz.qweatherapi.com',refreshed:false,warning:{ok:false,at:at(0),error:'和风预警接口连接失败',enabled:true}}}});
  await page.locator('#qweather-save').click();
  await page.locator('#toast').filter({hasText:/凭据已保存，天气预警暂未拉到|Credentials saved, but weather alerts could not be fetched yet\./}).waitFor();
  await page.locator('#sources-body .source-row').nth(4).locator('.source-error').waitFor();
  assert.match(await page.locator('#sources-body .source-row').nth(4).locator('.badge').innerText(), /失败|Failed/);
  assert.match(await page.locator('#sources-body .source-row').nth(4).locator('.source-error').innerText(), /和风预警接口连接失败/);
  assert.equal(await page.locator('#sources-body .source-row').nth(4).locator('.source-error').getAttribute('title'), '和风预警接口连接失败');
  // 6) 400 字段错误：输入保留、.bad + 紧邻 .field-error、错误框可见、来源不变
  credGet = {ok:true,data:{credential_source:'saved',has_key:true,api_host:'abcxyz.qweatherapi.com'}};
  warningSourceState = {id:'warning', ok:true, at:at(1), error:'', enabled:true};
  await page.reload();
  await loadDeviceTab();
  await page.locator('#qweather-edit').click();
  await page.locator('#qweather-key').fill('kept-key');
  await page.locator('#qweather-host').fill('bad-host');
  postHandler = async route => route.fulfill({status:400,json:{ok:false,error:{code:'QWEATHER_CREDENTIAL_INVALID',message:'凭据校验失败',details:[{field:'api_host',code:'QWEATHER_CREDENTIAL_INVALID',message:'API Host 须为和风专属域名（*.qweatherapi.com）'}]}}});
  await page.locator('#qweather-save').click();
  await page.locator('#qweather-cred-error').waitFor({state:'visible'});
  assert.equal(await page.locator('#qweather-host').evaluate(el => el.classList.contains('bad')), true);
  assert.equal(await page.locator('#qweather-key').evaluate(el => el.classList.contains('bad')), false);
  const hostFieldError = page.locator('#qweather-host + .field-error');
  assert.equal(await hostFieldError.count(), 1);
  assert.match(await hostFieldError.innerText(), /API Host 须为和风专属域名/);
  assert.match(await page.locator('#qweather-cred-error').innerText(), /API Host 须为和风专属域名/);
  assert.equal(await page.locator('#qweather-key').inputValue(), 'kept-key');
  assert.equal(await page.locator('#qweather-host').inputValue(), 'bad-host');
  assert.match(await page.locator('#qweather-source').innerText(), /已保存|Saved/);
  assert.equal(await page.locator('#qweather-save').isEnabled(), true);
  // 7) 500：错误框显示后端 message；按钮恢复
  postHandler = async route => route.fulfill({status:500,json:{ok:false,error:{code:'QWEATHER_CREDENTIAL_IO_FAILED',message:'凭据写入失败，未改动'}}});
  await page.locator('#qweather-key').fill('kept-key');
  await page.locator('#qweather-host').fill('abcxyz.qweatherapi.com');
  await page.locator('#qweather-save').click();
  await page.locator('#qweather-cred-error').filter({hasText:/凭据写入失败，未改动/}).waitFor();
  assert.equal(await page.locator('#qweather-save').isEnabled(), true);
  assert.match(await page.locator('#qweather-save').innerText(), /保存凭据|Save credentials/);
  // 8) JWT 认证方式：认证方式 radio 切换 + JWT 字段回填/不回显私钥 + 提交契约
  credGet = {ok:true,data:{credential_source:'saved',auth_type:'jwt',api_host:'abcxyz.qweatherapi.com',has_key:false,has_private_key:true,kid:'cred-kid-01',iss:'Q123456789',sub:'proj-001'}};
  warningSourceState = {id:'warning', ok:true, at:at(1), error:'', enabled:true};
  await page.reload();
  await loadDeviceTab();
  assert.match(await page.locator('#qweather-source').innerText(), /已保存|Saved/);
  assert.match(await page.locator('#qweather-source').innerText(), /JWT/);
  await page.locator('#qweather-edit').click();
  assert.equal(await page.locator('#qweather-jwt-fields').isVisible(), true);
  assert.equal(await page.locator('#qweather-apikey-fields').isVisible(), false);
  assert.equal(await page.locator('input[name="qweather-auth"][value="jwt"]').isChecked(), true);
  // 认证方式标签不换行（radio 曾因 width:100% 撑开导致「API KEY」折行）
  const authLabelBox = await page.locator('#qweather-auth-types label').first().boundingBox();
  assert.ok(authLabelBox && authLabelBox.height < 40, 'auth type label wrapped: ' + JSON.stringify(authLabelBox));
  assert.equal(await page.locator('#qweather-pubkey-empty').isVisible(), true);
  assert.equal(await page.locator('#qweather-pubkey-copy').isVisible(), false);
  assert.equal(await page.locator('#qweather-kid').inputValue(), 'cred-kid-01');
  assert.equal(await page.locator('#qweather-iss').inputValue(), 'Q123456789');
  assert.equal(await page.locator('#qweather-sub').inputValue(), 'proj-001');
  assert.equal(await page.locator('#qweather-private-key').inputValue(), '');
  assert.match(await page.locator('#qweather-private-key').getAttribute('placeholder'), /已保存，留空不修改|Saved — leave blank to keep/);
  assert.equal(await page.locator('#qweather-host').inputValue(), 'abcxyz.qweatherapi.com');
  // 切到 API KEY：KEY 字段出现、JWT 字段隐藏；切回 JWT
  await page.locator('input[name="qweather-auth"][value="apikey"]').check();
  assert.equal(await page.locator('#qweather-apikey-fields').isVisible(), true);
  assert.equal(await page.locator('#qweather-jwt-fields').isVisible(), false);
  await page.locator('input[name="qweather-auth"][value="jwt"]').check();
  assert.equal(await page.locator('#qweather-jwt-fields').isVisible(), true);
  // 填写并保存 JWT → 提交契约含 auth_type=jwt 与 kid/iss/sub/private_key
  await page.locator('#qweather-kid').fill('cred-kid-02');
  await page.locator('#qweather-private-key').fill('-----BEGIN PRIVATE KEY-----\nTESTKEY\n-----END PRIVATE KEY-----');
  postHandler = async route => route.fulfill({json:{ok:true,data:{credential_source:'saved',auth_type:'jwt',api_host:'abcxyz.qweatherapi.com',has_key:false,has_private_key:true,kid:'cred-kid-02',iss:'Q123456789',sub:'proj-001',refreshed:true,warning:{ok:true,at:at(0),error:'',enabled:true}}}});
  credGet = {ok:true,data:{credential_source:'saved',auth_type:'jwt',api_host:'abcxyz.qweatherapi.com',has_key:false,has_private_key:true,kid:'cred-kid-02',iss:'Q123456789',sub:'proj-001'}};
  await page.locator('#qweather-save').click();
  await page.locator('#toast').filter({hasText:/凭据已保存，天气预警已更新|Credentials saved\. Weather alerts updated\./}).waitFor();
  assert.deepEqual(lastPost.body, {auth_type:'jwt', api_host:'abcxyz.qweatherapi.com', kid:'cred-kid-02', iss:'Q123456789', sub:'proj-001', private_key:'-----BEGIN PRIVATE KEY-----\nTESTKEY\n-----END PRIVATE KEY-----'});
  assert.equal(await page.locator('#qweather-private-key').inputValue(), '');
  // 8b) JWT 公钥：展示当前公钥 / 生成新密钥对 / 无公钥空态
  const OLD_PUB = '-----BEGIN PUBLIC KEY-----\nOLDPUB\n-----END PUBLIC KEY-----';
  credGet = {ok:true,data:{credential_source:'none',auth_type:'',api_host:'',has_key:false,has_private_key:false,kid:'',iss:'',sub:'',public_key:OLD_PUB}};
  warningSourceState = {id:'warning', ok:false, at:null, error:'', enabled:false};
  await page.reload();
  await loadDeviceTab();
  await page.locator('input[name="qweather-auth"][value="jwt"]').check();
  assert.equal(await page.locator('#qweather-pubkey').isVisible(), true);
  assert.match(await page.locator('#qweather-pubkey').innerText(), /OLDPUB/);
  assert.equal(await page.locator('#qweather-pubkey-copy').isVisible(), true);
  assert.equal(await page.locator('#qweather-pubkey-empty').isVisible(), false);
  await page.locator('#qweather-keypair-gen').click();
  await page.locator('#toast').filter({hasText:/已生成新密钥对|New key pair generated/}).waitFor();
  assert.equal(keypairPosts, 1);
  assert.match(await page.locator('#qweather-pubkey').innerText(), /NEWPUB/);
  credGet = {ok:true,data:{credential_source:'none',auth_type:'',api_host:'',has_key:false,has_private_key:false,kid:'',iss:'',sub:'',public_key:''}};
  await page.reload();
  await loadDeviceTab();
  await page.locator('input[name="qweather-auth"][value="jwt"]').check();
  assert.equal(await page.locator('#qweather-pubkey-empty').isVisible(), true);
  assert.equal(await page.locator('#qweather-pubkey-copy').isVisible(), false);
  // 9) 中英切换：英文词条 + 错误映射
  credGet = {ok:true,data:{credential_source:'none',has_key:false,api_host:''}};
  warningSourceState = {id:'warning', ok:false, at:at(0), error:'和风预警接口连接失败', enabled:true};
  await page.goto(base + '/admin?lang=en');
  await page.locator('#view-settings').waitFor({state:'visible'});
  await page.locator('#side-nav .side-item[data-section=device]').click();
  await page.locator('#sources-body .source-row').nth(4).waitFor();
  assert.match(await page.locator('#sources-body .source-row').nth(4).innerText(), /Weather alerts/);
  assert.match(await page.locator('#sources-body .source-row').nth(4).locator('.source-error').innerText(), /Could not reach the QWeather alert API/);
  assert.match(await page.locator('#qweather-save').innerText(), /Save credentials/);
  assert.match(await page.locator('#qweather-guide').innerText(), /QWeather is not configured/);
  assert.match(await page.locator('#qweather-host').getAttribute('placeholder'), /e\.g\. abcxyz\.qweatherapi\.com/);
  assert.match(await page.locator('#qweather-source').innerText(), /Not configured/);
  // 后续断言按中文界面继续
  await page.goto(base + '/admin?lang=zh');
  await page.locator('#view-settings').waitFor({state:'visible'});

  // sysopt-layout-fix：系统/文字选项行式布局——单选钮不重叠、点档位文字激活该档、控件在标签盒内
  await tab('pages');
  await edit();
  await page.locator('#stage .block').filter({hasText: /时钟|Clock/}).first().click();
  await page.locator('#appearance-controls:not([hidden])').waitFor();
  assert.match(await page.locator('#block-styles-legend').innerText(), /外观选项|Appearance options/);
  const clockRows = await page.evaluate(() => [...document.querySelectorAll('#block-styles .opt-row')].map((row) => {
    const rowR = row.getBoundingClientRect();
    const inputs = [...row.querySelectorAll('input')].map((input) => {
      const r = input.getBoundingClientRect();
      return {id: input.id, type: input.type, cx: r.x + r.width / 2, cy: r.y + r.height / 2,
        inside: r.x >= rowR.x - 0.5 && r.y >= rowR.y - 0.5 && r.x + r.width <= rowR.x + rowR.width + 0.5 && r.y + r.height <= rowR.y + rowR.height + 0.5};
    });
    return {text: row.textContent.replace(/\s+/g, ''), inputs};
  }));
  const sizeRow = clockRows.find((row) => row.inputs[0] && row.inputs[0].type === 'radio' && row.inputs.length >= 3);
  assert.ok(sizeRow, 'clock size choice row missing');
  assert.equal(sizeRow.inputs.length, 3, 'clock size should have 3 tiers');
  assert.equal(new Set(sizeRow.inputs.map((i) => i.cx + ',' + i.cy)).size, sizeRow.inputs.length, 'clock size radios overlap');
  assert.ok(clockRows.length >= 2, 'clock should also expose toggles (hour12)');
  assert.ok(clockRows.every((row) => row.inputs.every((i) => i.inside)), 'clock input outside its row');
  await page.locator('#block-styles .opt-pick').filter({hasText: '小'}).first().click();
  assert.equal(await page.locator('#sys-opt-size-sm').isChecked(), true, 'clicking 小 label must pick sm');
  assert.equal(await page.evaluate(() => document.activeElement && document.activeElement.id), 'sys-opt-size-sm');
  await page.screenshot({path: path.join(output, 'sysopt-clock.png')});

  await page.locator('#stage .block').filter({hasText: /天气|Weather/}).first().click();
  await page.locator('#block-styles .opt-row input[type="checkbox"]').first().waitFor();
  const boolInputs = await page.evaluate(() => [...document.querySelectorAll('#block-styles .opt-row')].map((row) => {
    const rowR = row.getBoundingClientRect();
    const input = row.querySelector('input');
    const r = input.getBoundingClientRect();
    return {id: input.id, inside: r.x >= rowR.x && r.y >= rowR.y && r.x + r.width <= rowR.x + rowR.width && r.y + r.height <= rowR.y + rowR.height};
  }));
  assert.ok(boolInputs.length >= 5, 'weather should expose several toggles');
  assert.ok(boolInputs.every((i) => i.inside), 'weather checkbox outside its row');
  await page.screenshot({path: path.join(output, 'sysopt-weather.png')});

  // block-options-2：外观开关必须逐行排列（a1937d4 丢失 opt-* 样式后挤成一段，旧断言没拦住）
  await page.locator('#stage .block').filter({hasText: /页眉|Header/}).first().click();
  await page.locator('#sys-opt-show_tabs').waitFor();
  const toggleTops = await page.evaluate(() => [...document.querySelectorAll('#block-styles label.opt-row')].map((row) => row.getBoundingClientRect().top));
  assert.ok(toggleTops.length >= 4, 'header should expose at least 4 toggles');
  assert.ok(toggleTops.every((top, i) => i === 0 || top > toggleTops[i - 1] + 8), 'each toggle must sit on its own line');
  // 日期格式：选「自定义」才出现模板框；非法占位符就地报错，合法后提交
  assert.equal(await page.locator('#sys-opt-date_template').count(), 0, 'template input hidden until custom');
  await page.locator('#sys-opt-date_format-custom').check();
  const template = page.locator('#sys-opt-date_template');
  await template.waitFor();
  await template.fill('{M}月{X}');
  assert.equal(await page.locator('#block-styles .opt-error').isVisible(), true, 'bad placeholder must be flagged');
  await template.fill('{M}月{D}日 周{W}');
  assert.equal(await page.locator('#block-styles .opt-error').isVisible(), false);
  await template.press('Enter');
  await page.locator('#sys-opt-date_template').waitFor();
  assert.equal(await page.locator('#sys-opt-date_template').inputValue(), '{M}月{D}日 周{W}');
  await page.screenshot({path: path.join(output, 'sysopt-header.png')});

  await page.locator('#palette-mine .btn').filter({hasText: /文字|Text/}).click();
  const textBlock = page.locator('#stage .block').filter({hasText: /这一页上的文字|Text on this page/}).last();
  await textBlock.click();
  await page.locator('#block-styles fieldset .opt-pick input').first().waitFor();
  const textInputs = await page.evaluate(() => [...document.querySelectorAll('#block-styles .opt-pick')].map((pick) => {
    const pickR = pick.getBoundingClientRect();
    const input = pick.querySelector('input');
    const r = input.getBoundingClientRect();
    return {id: input.id, inside: r.x >= pickR.x && r.y >= pickR.y && r.x + r.width <= pickR.x + pickR.width && r.y + r.height <= pickR.y + pickR.height};
  }));
  assert.equal(textInputs.length, 6);
  assert.ok(textInputs.every((i) => i.inside), 'text option radio outside its label');
  await page.locator('#block-styles .opt-pick').filter({hasText: '右'}).first().click();
  assert.equal(await page.locator('#block-align-right').isChecked(), true);
  await page.screenshot({path: path.join(output, 'sysopt-text.png')});
  await page.locator('#cancel-editor').click();

  // block-options-2 轮 2：指数卡有序多选（勾选 + ↑↓）与逐时图形
  await edit(3);
  await page.locator('#stage .block').filter({hasText: /指数|Indices/}).first().click();
  await page.locator('#sys-opt-items-humidity').waitFor();
  assert.equal(await page.locator('#block-styles .opt-chosen li').count(), 6);
  assert.equal(await page.locator('#sys-opt-items-uv').isDisabled(), true, 'candidates locked while 6 cards are chosen');
  await page.locator('#sys-opt-items-humidity').uncheck();
  await page.locator('#sys-opt-items-uv').check();
  await page.locator('#sys-opt-items-uv-up').click();
  const chosenOrder = await page.locator('#block-styles .opt-chosen li span').allInnerTexts();
  assert.deepEqual(chosenOrder.slice(-2), ['紫外线', 'AQI']);
  assert.equal(await page.locator('#sys-opt-items-uv-up').evaluate((el) => el === document.activeElement), true, 'focus follows the moved card');
  await page.screenshot({path: path.join(output, 'sysopt-indices.png')});
  await page.locator('#stage .block').filter({hasText: /逐时|Hourly/}).first().click();
  await page.locator('#block-styles .opt-pick').filter({hasText: '折线'}).click();
  assert.equal(await page.locator('#sys-opt-chart-line').isChecked(), true);
  await page.locator('#close-editor').click();
  payload = await save();
  const detailLayout = payload.pages.find((p) => p.page_id === 'detail').layout;
  assert.deepEqual(detailLayout.find((b) => b.widget === 'indices').options.items, ['wind', 'precip', 'sunrise', 'sunset', 'uv', 'aqi']);
  assert.equal(detailLayout.find((b) => b.widget === 'hourly').options.chart, 'line');

  // weather-alert 10：画布编辑器调色板自动出现「天气预警」；外观仅显示边框；保存载荷含 widget=weather_warning
  await tab('pages');
  await edit(0);
  const paletteAlert = page.locator('#palette-system button').filter({hasText:/天气预警|Weather alerts/});
  assert.equal(await paletteAlert.count(), 1);
  await paletteAlert.click();
  const alertBlock = page.locator('#stage .block[data-block-id="weather_warning"]');
  await alertBlock.waitFor();
  await page.locator('#appearance-controls:not([hidden])').waitFor();
  assert.equal(await page.locator('#block-styles input').count(), 1);
  assert.equal(await page.locator('#sys-opt-border').count(), 1);
  await page.locator('#close-editor').click();
  payload = await save();
  const alertLayoutBlock = payload.pages.find((p) => p.page_id === 'today').layout.find((b) => b.widget === 'weather_warning');
  assert.ok(alertLayoutBlock, 'weather_warning block must be saved');
  assert.equal(alertLayoutBlock.id, 'weather_warning');
  assert.equal(alertLayoutBlock.w, 646);
  assert.equal(alertLayoutBlock.h, 132);

  for (const lang of ['zh','en']) {
    await page.goto(base + '/admin?lang=' + lang);
    await page.locator('#view-settings').waitFor({state:'visible'});
    for (const colorScheme of ['light','dark']) {
      await page.emulateMedia({colorScheme});
      await page.screenshot({path:path.join(output,`settings-${lang}-${colorScheme}.png`)});
      await edit();
      await page.locator('#draft-img:not([hidden])').waitFor();
      await page.locator('#close-editor').click();
      await tab('blocks');
      await create('Style preview');
      await tab('pages');
      await edit();
      await placeFirst();
      await page.locator('#block-style-hero').focus();
      await page.keyboard.press('ArrowRight');
      assert.equal(await page.locator('#block-style-rows').isChecked(), true);
      await page.screenshot({path:path.join(output,`editor-${lang}-${colorScheme}.png`)});
      await page.locator('#cancel-editor').click();
    }
  }
  await page.setViewportSize({width:390,height:568});
  // 侧栏折叠为横滑条：吸顶 + 主区标题栏叠在其下；数据操作收进「更多」。
  await tab('pages');
  assert.equal(await page.evaluate(() => document.documentElement.scrollHeight > innerHeight), true, 'pages section should overflow on small screens');
  await page.locator('#side-more summary').click();
  assert.equal(await page.locator('.side-ops #export-link').isVisible(), true, 'data ops open behind More on mobile');
  await page.locator('#side-more summary').click();
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  const strip = await page.locator('#side-nav').boundingBox();
  assert.ok(strip.y >= 0 && strip.y < 16, 'side strip must stick to top');
  const mainBar = await page.locator('.main-bar').boundingBox();
  assert.ok(mainBar.y >= 40 && mainBar.y < 90, 'main bar must stack under the strip');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.setViewportSize({width:390,height:844});
  await tab('pages');
  await edit();
  await page.locator('#close-editor').click();
  await tab('blocks');
  await create('Mobile preview');
  await tab('pages');
  await edit();
  await placeFirst();
  await page.locator('#block-appearance').scrollIntoViewIfNeeded();
  const styleBox = await page.locator('#block-styles').boundingBox();
  assert.ok(styleBox.x >= 0 && styleBox.x + styleBox.width <= 390);
  await page.screenshot({path:path.join(output,'editor-mobile.png')});
  await page.locator('#cancel-editor').click();
  // admin-content-pack：移动端个人库面板不溢出（file input + 按钮竖排）
  await tab('quote');
  await page.locator('#quote-modes input[value="personal"]').check();
  const personalBox = await page.locator('#personal-box').boundingBox();
  assert.ok(personalBox.x >= 0 && personalBox.x + personalBox.width <= 390, 'personal panel must fit 390px');
  await page.screenshot({path:path.join(output,'personal-mobile.png')});
  await page.locator('#quote-modes input[value="library"]').check();
  // weather-alert 11：移动端凭据表单不溢出 390px
  credGet = {ok:true,data:{credential_source:'none',has_key:false,api_host:''}};
  warningSourceState = {id:'warning', ok:false, at:null, error:'', enabled:false};
  await page.reload();
  await page.locator('#view-settings').waitFor({state:'visible'});
  await page.locator('#side-nav .side-item[data-section=device]').click();
  await page.locator('#qweather-form').waitFor({state:'visible'});
  const credBox = await page.locator('#qweather-cred').boundingBox();
  assert.ok(credBox.x >= 0 && credBox.x + credBox.width <= 390, 'qweather form must fit 390px');
  const hostBox = await page.locator('#qweather-host').boundingBox();
  assert.ok(hostBox.x >= 0 && hostBox.x + hostBox.width <= 390, 'host input must fit 390px');
  const credSaveBox = await page.locator('#qweather-save').boundingBox();
  assert.ok(credSaveBox.x >= 0 && credSaveBox.x + credSaveBox.width <= 390, 'save button must fit 390px');
  await page.screenshot({path:path.join(output,'qweather-mobile.png')});
  await page.unroute('**/admin/api/qweather-credentials');
  await page.unroute('**/admin/api/sources');
  assert.deepEqual(errors, []);
  console.log('PASS: cancel/new page/prior draft/card create+place/arrow nudge/card deletion/oss gating/late upload/search race/IME/keyboard/zh-en/themes/mobile/sticky actions + weather-alert credentials/sources/widget');
  await browser.close();
})().catch(error => { console.error(error); process.exit(1); });
