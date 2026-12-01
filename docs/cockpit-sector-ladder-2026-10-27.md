# 板块资金排序与连板梯队交付记录

时间：2026-10-27 16:12 Asia/Shanghai。所有市场数字仅为验收时历史快照，不作为当前市场判断。

## 已实施

- 行业资金支持净流入、净流出、涨幅、跌幅排序，缺失值始终放末尾；支持名称/代码搜索、选择、同代码成分名单和个股只读研究跳转。
- 当天行业日频未发布时，仅回退至连续交易日历证实的前一完成日。两次查询共用 8 秒预算，日期保留为历史，禁止按名称跨分类拼接。
- 连板梯队：首板、2 板、3 板、4 板以上、高度待核；最高板、空层、行业样本数、搜索和个股研究。
- 当日观察名单与完整收盘非 ST 梯队分开；历史缺名称/行业不以当前分类回填。
- 封板事件排除同日未来时间、首末倒序；事件时间不冒充整池更新时间。
- 晋级率/断板率继续不可用：缺少次日 ST、退市、交易资格证据，缺席不等于断板。
- 仍只读、手动刷新、原私有受众；没有交易、账户操作、消息发送或新增计划任务。

## 测试证据

- Python：174 项，通过（market、intraday、emotion、emotion_cache、research、server、industry_members）。
- V2：219 项 Vitest +166 项 Node，通过；TypeScript、正确 `/v2` 构建通过。
- Cloud/桥/Site：48 项，通过。合计 607 项，不重复计审查者定向测试。
- 独立规格、Python、UI、安全审查通过。前端最后修复再次复核通过。
- 实际浏览器：4 种排序、银行搜索/选中、42 成分名单、浦发银行详情及返回保留筛选；首板展开、搜索曙光自动展开、股票入口、当日/收盘切换及日期选择均通过。
- 1280、360、390、430 像素浏览器尺寸下页面 scrollWidth 等于 viewport 宽度。手机截图来自尺寸模拟，不是真机。
- 实际生产外网桥链路：新版 HTML 200、JS 200、成分 GET 200/readOnly=true/42 行；非法 code 404、POST 405。
- 原私有 Site 浏览器自动读屏持续超时；没有绕过登录或凭证隔离。因此真机线上视觉验收仍待用户刷新确认。

## 部署

- 原入口：https://example.invalid
- Site 原项目私有发布 succeeded；源提交 `40e8f9c04c5758c5c74e56da1f3be48669e1e7fa`。
- deployment `appgdep_6ae05c873e188191b2bfe6608f154b23`。
- version `local-site-placeholder~appgver_04d433fb29e481919fe0b2b9daf1579d`。
- 测试产物复制到原 dist；正式资产 `index-ChwVZqU9.js` / `index-DyQmkmxV.css`。
- 精确重启 v1、v2、bridge 三个原有服务；未更换隧道/受众/凭证。
- 旧前端完整副本 `/tmp/kd-sector-release.27eLb3/dist-before`：需要时复制此目录内容回 V2 dist，保留兼容后端。它仅支持前端回退，不是完整后端旧版备份。后端 worker 的 post-edit 归档也不能冒充修改前备份。
- 保留已有脏分支 `codex/a-share-cockpit-v2`；未批量提交或回滚用户已有修改。

## 未解决的数据限制

验收时当日资金日报未发布，显示 2026-10-26 已核验历史日频，共 90 行；不称今日实时资金。当前观察池有 41 个样本，仅描述名单结构。收盘窗口 23/26/27 日仍有上游名单冲突或前日篮子缺失，完整收盘梯队未授权，页面明确不可用，不用盘中样本补全。

## 本轮优化

已实施：浏览器端发现 native 成分响应没有旧接口的 `ok` 字段，HTTP 200 被旧读取模式误拒绝。补充 `industry-read.test.tsx`，先红后绿；读取切换 native 模式，但 HTTP 错误和名单身份/完整性校验不放宽。未来此类新增原生接口必须同时验证传输契约和真实点击链路。

截图：`apps/a-share-cockpit-cloud/acceptance-sector-mobile-20261027.png`、`acceptance-sector-desktop-20261027.png`、`acceptance-industry-mobile-20261027.png`。
