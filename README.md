# 渡问 · 轮渡出行口语解析

南湾岛运的 8 人客服班组可以把乘客描述转换为出发码头、到达码头、班次时间和车位要求。码头俗称由运营提交、管理员复核。词义仍有歧义时，客服可按旅客确认的码头补全，并得到实际可载班次。

这是一套 Python 3.11.2 / FastAPI 后端，带演示时刻表和合成业务数据。客服电话席原先对着 `南湾晨班.csv` 反复筛表。乘客普遍用小地名，同一简称可能指海湾东岸或岛区，班次取消和自行车位归零也需要分别核对。本服务把词表发布、口语理解、船期筛选和澄清留痕交给同一流程，输出供客服席或消息接口消费。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://localhost:18390/health
```

网关为 `http://localhost:18390`，后端直连地址为 `http://localhost:19390`，数据库端口为 `17890`。OpenAPI 描述位于 `/openapi.json`。用 `POST /auth/login` 提交 `{"username":"operator","password":"operator-wangxu-demo"}` 得到 JWT，此后使用 `Authorization: Bearer <token>`。

| 账号 | 本地演示密码 | 权限 |
| --- | --- | --- |
| viewer | viewer-wangxu-demo | 读已发布词表、码头目录、船期、问句及结果 |
| operator | operator-wangxu-demo | 提交候选别名、发起查询、补充码头、查看候选词条 |
| admin | admin-wangxu-demo | 运营权限、批准和驳回词条、检查审计记录 |

## 客服晨班示例

1. 08:00 查看 `GET /docks` 与 `GET /sailings?day=2026-12-04`，对照南湾渡口和当日 8 条班次。
2. 08:05 运营从乘客用语记录补提“南渡”，给 `POST /aliases` 发送 `{"surface":"南渡","dock_code":"SOUTH","scope":"shared"}`。
3. 08:08 管理员通过 `POST /aliases/{id}/review` 以 `decision=approved` 发布新词，填写复核原因。`GET /aliases` 随后可读到此词。
4. 08:10 运营向 `POST /inquiries` 提交 `{"utterance":"明天早上从南渡去石港，带自行车","service_day":"2026-12-03"}`；用 `GET /jobs/{job_id}` 跟踪 worker。
5. `GET /inquiries/{id}` 返回 `clarify` 和石港东、石港岛两个候选，运营向乘客确认“石港东”。
6. 用 `POST /inquiries/{id}/resolve` 提交 `{"arrival":"STONE_E"}`，查询新任务和新问句。合法班次为 08:10 的 `SW-E-081`，仍有 5 个自行车位。
7. 09:00 运营尝试把共享词“南渡”绑定到白汐客运码头，复核时收到同范围冲突，管理员以 `decision=rejected` 留存理由。
8. `GET /inquiries?state=clarify` 检查原始旅客描述和待澄清记录。对排队中的查询可先读任务状态；没有符合条件的班次会标为 `no_sailing`。

## 待审俗称的试读推荐与整组发布

每批复核最多同时让两个待审俗称生效。`GET /alias-recommendations`（运营、管理员）把待审词条按一到两个组合成候选批次，并在海湾（`bay`）与岛区（`island`）两个上下文里，用已经通过澄清链确认过码头的乘客原话逐句整组试读：

- 某句已确认的码头若不在该槽位识别候选中，即视为指错码头，整组直接淘汰并在 `rejected_batches` 留痕；槽位无任何可识别词只算一次追问，不淘汰。
- 通过试读的批次按两地仍需电话追问的槽位数 `bay_calls`、`island_calls` 比较：若另一组能让一地少问、另一地也不多问，则该组被 Pareto 支配并舍弃。剩余非支配批次列入 `pareto_frontier`，并按（海湾追问数、岛区追问数）字典序选出 `recommended`，`rationale` 给出理由和相对无新词基线 `baseline_calls` 的追问变化。
- 响应带 `fingerprint`。推荐结果缓存于 `ferry_alias_recommendation_snapshots`；别名表或澄清问句在发布前晚到变化（含纠错记录）都会改变指纹，缓存随即失效并重算。

管理员确认后用 `POST /alias-recommendations/publish` 提交 `{"alias_ids":[...],"reason":"...","fingerprint":"..."}`。服务端先核对指纹，过期则返回 409 要求重新获取；通过后在单事务内整组批准，任一词条发生同范围冲突或已被复核，整组回滚、旧版已发布词表保持不变。发布成功会删除推荐快照，下一次请求基于新词表重算。

## 匹配口径

输入为口语问句、查询基准日和可选线路范围。应用做 NFKC 归一、去空白与词典最长匹配，按“从、由”和“到、去”等方向词填槽。正式码头名称总是可识别，候选词经审批后才进入词典。省略线路范围时，跨范围同名词保留全部候选。`bay` 或 `island` 同时加载本范围与共享词。

“今、明、后天”相对于请求给出的基准日计算。时间槽采用当地时刻表的半开区间，明确钟点匹配一分钟，确认“8点前”时不含 8:00。车辆、时段或日期冲突将要求重新表达。班次结果按发船时间和编号升序，最多 12 项。无论出行方式，班次须有可用乘客位；带自行车或汽车还需对应车位。查询结果仅供咨询，车位数字来自静态演示时刻表。

同一数据可用幂等 seed 重现。澄清沿用原问句的槽位快照，以子问句记录补充选择。用于演示的班次只发布在 2026-12-04。

## 结构与部署

| 部分 | 实现 |
| --- | --- |
| 请求、认证、审计 | `backend/main.py`、`backend/core/`、FastAPI 与 JWT |
| 口语、别名、船期 | `backend/domain/`，入口为 `routes.py`，词表归一与时段解释使用 Python 标准库 |
| 持久化、异步任务 | `backend/migrations/`、PostgreSQL 16、Redis 7、Python worker |
| 网关 | Nginx，转发 API 与健康检查 |

`docker compose ps` 应显示 gateway、backend、worker、db、redis 健康。调试时可用 `docker compose logs backend worker`。本机开发所需依赖见 `backend/requirements.txt`。Python 3.11.2 环境下，从 `backend/` 运行 `uvicorn main:app --reload`，另行设置可达的 `DATABASE_URL`、`REDIS_URL` 与 `JWT_SECRET`。在 Compose 中，通过 `GATEWAY_PORT`、`BACKEND_PORT`、`DB_PORT` 调整宿主端口，`SEED_DEMO` 控制演示数据自动导入。面向共享环境部署时先修改演示口令、数据库口令和 JWT 密钥。Docker 清理命令为 `docker compose down -v`。

状态约束在 `010_ferry_network.sql`（班次）、`011_dock_alias_review.sql`（别名）、`012_travel_inquiries.sql`（问句）、`013_alias_trial_recommendation.sql`（别名版本与推荐快照）。请求类型见 `domain/alias_routes.py`、`domain/recommendation_routes.py` 与 `domain/travel_contracts.py`，试读推荐的批次组合、Pareto 取舍与指纹在 `domain/recommendations.py`，整组发布在 `domain/alias_review.py`，解释出的 `Vehicle` 由 `domain/understanding.py` 传给 `domain/schedule.py`。离线单测（无需 Postgres/Redis）位于 `tests/test_recommendation.py`。

MIT 许可。详见 [LICENSE](LICENSE)。
