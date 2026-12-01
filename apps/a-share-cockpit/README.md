# A股研究驾驶舱 V1.2

本地只读驾驶舱将市场、情绪、板块与单股证据展示在同一界面。

## 架构与文件

- `src/data.json`：唯一历史构建数据源；历史query保留reportingPeriod/source/files/caveats，live_*只包含接口说明及空静态行。初始导入稿`docs/research/cockpit-v1-reviewed.json`不用于后续构建。
- `src/content/dashboard/DashboardContent.jsx`：四个页签与单股证据弹层；`LiveMarket.jsx`独立动态视图。
- `a_share_cockpit/market*.py`、`breadth.py`、`dated_sources.py`：固定源适配、全A名单与逐股校验、日级/秒级证据、交易日历分类、独立进程硬超时、内存single-flight缓存；不调用写磁盘缓存的行业包装器。
- `src/content/dashboard/cockpit.mjs`及测试：筛选、空值、比例与毛R。
- `src/content/dashboard/cockpit.css`：局部响应式布局；A股红涨绿跌。
- 工作区`a_share_cockpit/server.py`：只读服务，验证构建清单和哈希，不引用旧扫描/模拟程序。
- `dist/`：已编译前端与内容寻址数据，不包含账户数据。

上游面板思路使用共享React/JSX运行时实现，复用来源检查、图表与呈现编辑基础设施；不是完整fork或生产级实时终端。

## API与边界

- `GET/HEAD /api/cockpit/snapshot`：精确返回清单绑定的编译快照。
- `GET/HEAD /api/cockpit/health`：仅表示编译文件有效，**不是市场数据健康或实时性认证**。
- `GET /api/cockpit/market`：只读市场批次与逐源健康；`HEAD`仅看内存，绝不启动抓取。参数拒绝、跨站浏览器请求拒绝；不提供强制绕过TTL。响应仅安全错误码。
- 其他API路径404，非GET/HEAD方法405；损坏/缺失快照503；越界路径和符号链接被拒绝。
- 仅本机试用，无账户认证、多用户部署、真实仓位、下单、订单流接入或调度。
- 原有stock_selector、观察池、候选台账、模拟账户均未接入写链路。

本阶段未接入L2/逐笔、公告事实认证、执行资格或订单。交易时段实时链路需实际开市再验收；周末只能证明休市/最新收盘分类和只读真实连通，不能冒称盘中实测。后续事件/产业链证据、可审计计划写入和前向验证均需KD确认。软件测试不认证策略收益。
