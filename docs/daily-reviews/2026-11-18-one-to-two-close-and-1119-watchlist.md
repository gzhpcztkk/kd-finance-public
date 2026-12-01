# 2026-11-18收盘一进二研究｜11/19观察名单v1

公开节选，保留原报告中的市场与数据章节。报告内容与判断对应原记录日期。

## 数据覆盖与限制

成功：Tushare指定日期日线5573/限价5940/名录5580/日历；东财U/D/Z三池；腾讯指数、截至11/17前复权历史；5只snapshot各组件状态检查；3重点+沪电+长虹美菱各48根当天rt_min，3上轮重点各48根历史stk_mins；工作区prefer_dated行业资金128行；3股公告索引、季报/业务公告及重点风险正文。

降级/修正：11/18 limit_list_d、moneyflow_ind_ths、moneyflow_ind_dc返回空；当天stk_mins五股空，改当日rt_min取得完整48根并校验日期/日量/末价。工作区初始同花顺90行业返回表但无市场日期，未用于当日排名；归档时DataFrame误转字符串的文件保留为过程记录，另以正式dated industry records JSON取代分析用途。rt_k quote虽ok却as_of空、volume_unit与日线相差100倍，未作实时/量比依据。东财池与机械触价差异已经具名保留。

未覆盖：交易所统一官方情绪池、L2逐笔与真实排队成交、明日竞价/结构、完整缠论笔中枢、所有27股深度公告；不保证盘后新公告已穷尽。没有交易、没有补记模拟成交、没有修改自动化。

证据目录：data/research/one-to-two/2026-11-18-{market,snapshots,details,minutes,announcements,announcement-text,industry,plan-v1}.json。冻结三计划保存在plan-v1；完整原始首板及降级对照均保留。
