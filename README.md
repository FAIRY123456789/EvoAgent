# EvoAgent

羽球宝（EvoSmash）个性化羽毛球训练与约练助手。网页使用八维模拟画像、训练知识检索和规则排序，支持单练、找球馆、找教练、匹配搭子与复测。可选 DeepSeek Flash 解释。早期 Java 排课实验与新版网页独立。

## 快速运行

使用 Python 3.11，在项目目录执行以下命令。离线网页使用合成数据，无需模型密钥。

```bash
python -m pip install -r requirements.txt
python lab.py studio --port 18185
```

打开 http://127.0.0.1:18185/ ，试试“今天临时有事，改到明晚七点练步伐”。使用 python evaluation/check_profiles.py 复现 48 个模拟角色、111 种时长和两种模式的组合检查。Java 实验需要 JDK 21。服务端配置见[部署说明](docs/company.md)。

## 网页使用

- 打开后已有一份推荐计划。点击头像或“八维画像”可查看模拟测评，切换 48 个角色，修改自评、模拟视频分数或目标。选择“定制一周计划”查看每天的训练、时长、方法和复测要求。
- 试着说“今天有事，改到明晚七点练步伐”，然后追问“那天附近有谁能一起练？人均不超过 40 元。”查看距离、开放时间、场费和推荐原因。选入计划后再次确认，仅保存在该页面会话。右上角计划支持模拟打卡和复制约练邀请，不会对外发送。
- 片区默认随角色，左上角可换模拟位置或主动使用浏览器定位。周计划以北京时间当天为起点，默认一周三次，时段和费用均为模拟。新对话保留画像和计划，刷新后需用体验链接重新进入。详见[个性化推荐说明](docs/personal-agent.md)。
- 不联网演示新版网页时，安装 requirements.txt 依赖后，运行 `python -X utf8 lab.py studio --port 18185`，打开[本机页面](http://127.0.0.1:18185/)。该模式使用相同训练库、模拟球友及附近检索，关闭 DeepSeek。
- 全团队每个自然周共用 10 元 DeepSeek 预算。每次模型请求先预留 0.125 元，按高峰价格作保守估算，忽略缓存与谷时优惠。结果不明时保留全额预留。剩余额度不足预留值时暂停外部调用，北京时间下周一零点恢复。不会限制其他应用直接使用相同 API 密钥。
- 提交内容与模拟计划会发给 DeepSeek，请勿输入真实个人资料。体验码持有者均可使用。更多信息见[部署记录](docs/company.md)。

## 三条独立任务与离线回放

双击 [agent-demo.html](agent-demo.html) 回放先前三次结果，切换任务不联网。已迁移的 Windows 菜单选 1 回放，选 5 启动规则版微信项目，选 7 打开团队网页。下表的收费命令仅供单独配置密钥的开发环境复现。当前电脑已关闭本机付费调用。

|模拟任务|独立运行命令（会计费）|本次结果|
|---|---|---|
|需要搭档的练习优先|`python -X utf8 lab.py tasks --built --deepseek --task balance`|选中高远球，周一补 2 组|
|周六仅剩 17 分钟|`python -X utf8 lab.py tasks --built --deepseek --task backup`|差 1 分钟，使用允许的周一|
|只问周六是否放得下|`python -X utf8 lab.py tasks --built --deepseek --task preview`|刚好 18 分钟，只读|

每条任务独立从合成计划 v3 开始。直接运行 `python -X utf8 lab.py tasks --built` 使用离线替身。另加 --deepseek 才向官方接口发起收费调用，结果保存在 .local/agent-live.json。没有 JAR 时去掉 --built。单个任务最多 4 个模型请求。三题均未提交确认。查看[本次接入说明](docs/agent-demo.md)。

## 一条命令回放

在本目录执行。当前机器已准备依赖，脚本会查找 Java 21。默认 Maven 离线构建并运行 Java 测试，随后使用内存 SQLite、FastAPI 测试客户端及本地 Java HTTP 服务完成试算和确认。

**Windows PowerShell**

```powershell
python -X utf8 lab.py demo
```

**macOS / Linux**

```sh
python3 -X utf8 lab.py demo
```

也可用 `./demo.ps1 demo` 或 `sh demo.sh demo`。已打包时可加 `--built` 跳过构建。程序会打印已完成、今天、以后、保持不变，断言确认前 v3、确认后 v4、重复确认仍为 v4。命令行回放包含模拟确认，微信页需本人点击。

首次在新机器运行需 JDK 21、Python 3.11、Node 20、Git。设置 JAVA_HOME 指向 JDK 21。先在可访问依赖仓库的环境运行以下命令一次，再切换离线。类 Unix 系统将 python 换成 python3。

```powershell
python -m pip install -r requirements.txt
python -X utf8 lab.py prepare
```

## 微信开发态

1. 运行 `python -X utf8 lab.py serve` 启动规则版。实时 DeepSeek 请使用上方团队网页。小程序维持本地规则模式。点击“切换到已练示例”，输入一句话，再点“查看调整建议”。保留 v3 可取消后换题。确认后要重新进入初始示例，可重启内存服务。外部适配器只监听 127.0.0.1 的 18170 端口，Java 只监听回环的随机端口。启动器生成一次性服务凭据，微信端无法获得该凭据。
2. 在微信开发者工具导入 [miniprogram](miniprogram) 目录。项目使用游客 AppID 和本地地址，选择本地测试模式。若工具版本要求 AppID，使用有权访问的测试号。开发态关闭域名校验仅用于模拟器。真机需另行配置已授权 HTTPS 合法域名及真实鉴权，手机不能直接访问电脑的回环地址。
3. **从零开始**。训练页点“从训练库选练习”，保留综合目标、三项练习和默认时段，点“生成草案”“确认创建”。点高远球右侧“练一组”，保持 20 次，点“确认已练，记录这一组”，返回训练。此时版本 v1，打卡只改变训练事实版本。
4. **快速回放**。也可在训练页顶端点“切换到已练示例”，直接打开 v3。点“填入示例”“查看调整建议”。预期保留已练高远球 1 组，今天练后退步法 3 组，周六补高远球 2 组并保留锁定练习 3 组。周五空出。点击“确认调整”才会升级一个版本。取消不写入。
5. **其他路径**。在原始 v3 输入“如果剩下的高远球放周六，时间够吗？”查看只读结果。点“手动改”可选每项的目标日期、前几组、时长、场地和搭档，锁定项不可改。测评页点“进入训练”验证一次性引用，不产生弱项推荐。半组只登记实际量，需核实，演示未提供补齐半组或绑定旧记录的工作台。
6. Ctrl+C 停止服务。默认重启重置为两个独立演示账号。可用 `python -X utf8 lab.py serve --persist-demo` 将状态保留在忽略的 `.local/demo.sqlite`。重启后中断草案标为可重试。恢复内存模式只需去掉该开关。

固定上海业务时钟为 2026-12-17 19 时，覆盖当日起 14 个自然日，仅开放给定的四个时段。当天秒数是剩余预算。草案过期和请求超时按实际经过时间计算。无正式内容审核，建单仅提供三个预设练习、原始训练日和可修改的资源窗口。无需打开真实模型。

## 复验

|执行命令|验证范围|
|---|---|
|`python -X utf8 tools/audit.py`|五仓元数据、临时库兼容读取|
|`python -X utf8 lab.py verify`|离线 Maven 打包及 Java 测试、pytest、三组回归、Node 页面到本机服务的联调。会刷新 docs/results 下回归与摘要。|
|`python -X utf8 lab.py blind --built --cases evaluation/blank.json`|空白独立评测入口，不填充自编盲测数据|
|`python -X utf8 tools/deliver.py`|临时 Git 检查、敏感信息与交付清单检查、生成不含构建缓存的本地压缩包|
|`python -m pytest -q tests`|已有最新 JAR 时单跑 Python 测试|
|`node --test tests/wechat.test.js`|独立跑 wx 适配器测试，需真实本地服务的最后一项由 verify 启动|

如需单独运行 Maven，请先确保当前终端 JAVA_HOME 指向 21，再运行 `.\mvnw.cmd -o test` 或 `sh mvnw -o test`。

## 接口和数据界限

[Java 领域层](src/main/java/lab/domain) 只读。快照包含 planId、version、factVersion、clock、zone、catalogVersion、windows、tasks、completed 和通过来源过滤的 evidence。Task.day 保留原日期，dates 按 blockId 覆盖当前日期。14 天范围从上海业务日推导。每组的单位、数量、耗时、资源和技能等级与白名单精确匹配。Volume 保留原文。ChangeRequest 由原话或字段解析，授权日期按偏好顺序，firstGroups 为零表示完整余量。独立校验器从头重算每一组和每日预算。业务网关复核持久化草案后才条件更新。未接入模型的自由输出文本。

[本地网关](gateway/app.py) 的路径均以 `/api/training/v2` 开头。演示专用 POST /demo/session 只在回环签发两个固定模拟身份的临时 Bearer。不能当作生产登录。写请求需要 Idempotency-Key，按账号、操作、键与请求摘要校验。

|接口|行为|
|---|---|
|POST /demo/live|实时模式下为浏览器创建独立的模拟计划和临时身份，需要 X-EvoSmash 请求头。|
|POST /demo/stop|实时页面发起的同源、已鉴权停机请求。|
|GET /plans/current|本人计划或空，引用只核验，不接收分数|
|POST /adjustments|planId、baseVersion、text 或 fields，可加 parentDraftId。初次建单用 null、0。立即 202。|
|GET /adjustments/{id}|轮询 PENDING、DONE、FAILED。过期或取消时 HTTP 410。一次澄清后仍不明确转手动。|
|DELETE /adjustments/{id}|取消本人的未提交草案|
|POST /adjustments/{id}/confirm|只交 baseVersion。重放返回同一版本。只读、非 READY、版本或事实冲突 409。|
|GET /plans/{planId}/blocks/{blockId}|本人精确任务和组记录|
|POST /plans/{planId}/blocks/{blockId}/complete|baseVersion、actualCount、unit，事务内写一次 reps_per_set。无另一次 /record。|

未登录 401、无演示权益 403、跨账号 404、队列满 503。草案有效 600 秒。有界队列最多 8 个在途请求、2 个工作线程。推理时释放事务。唯一约束、摘要、条件更新及迟到结果检查见 [建表脚本](gateway/001_up.sql)。[回滚脚本](gateway/001_down.sql) 仅用于放弃全部隔离演示数据，已在临时库验证，不要对业务库执行。没有改动主仓迁移。

## 开关与交付记录

- 默认 serve、demo 只运行 R。verify 的 S/A 使用离线替身。停止服务即可完全关闭实验，页面开关为 [utils/config.js](miniprogram/utils/config.js) 的 enabled。原项目未被修改。
- [配置示例](.env.example) 不含密钥。DeepSeek 仅在 tasks 或 serve 显式指定 --deepseek 时读取本机密钥文件。独立的 blind --local-model 路径仍只允许预先批准的零成本 127.0.0.1 兼容端点。
- [仓库与依赖审计](docs/repo-audit.md) · [评测方法与结果](docs/evaluation.md) · [逐例记录](docs/results/regression.jsonl) · [五人访谈表](docs/interviews.md)
