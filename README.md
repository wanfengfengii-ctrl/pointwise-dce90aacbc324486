# 社区摄影讲评室

社区文化中心用编排台和讲评台举行周末双片比较课。学员提交固定版次的样片，编排员选片并签发，讲评员按匿名代号评阅，带课人逐卡揭晓并在散场前封存讲评册。照片补交、消息迟到和服务重开后，原卡、正式讲评和原册仍使用当时固定的出处。

## 运行

需要 Python 3.11 标准库。在项目根目录运行完整回归及当天演示。

```sh
python3 -B check_project.py
python3 -B -m tests.test_day
```

标准回归入口由控制台物化。演示在测试临时目录启动两个真实 HTTP 服务，用独立库复演当天日程，结束后退出。可以分别启动两个服务并在第三个终端装载样例。

```sh
python3 -B -m curation.workbench --db workbench.sqlite --port 8041
python3 -B -m disclosure.classroom --db classroom.sqlite --port 8042 --workbench http://127.0.0.1:8041
python3 -B -m day_sample --workbench http://127.0.0.1:8041
```

两个服务仅监听 IPv4 环回，面向同一可信本地工作组。发送签发包的交接入口和带课人揭晓入口由工作组操作。签发包包含封存来源，印样摘要校验结构及一致性。匿名领取只提供白名单图样。每端使用自己的库文件，重开时保留该文件。样例初始化只插入缺少的修订键。

## 一天的讲评

1. 登记 A、B、C 首份图样。图样是宽高各 1–256 的按行灰度像素格，像素值是 0–255 整数。提交时署名和扩展元数据随修订保存。
2. 开立「光与构图」场，依次预检 A–B 和 B–C。编排端按左甲右乙分配卡内代号，预检返回用于检查的展示投影。
3. 签发两张卡，随后登记 B/2。两份正式签发包仍引用 B/1。
4. 将 `/cards/envelope` 取出的整包交给讲评台 `/cards/receive`，用匿名入口领取固定图样。
5. 按卡内代号给构图和用光评分。A–B 样例左侧 4、0，右侧 2、2，结果 4 比 4、分差 0、同分。草稿可空，定稿需要四项合法整数。
6. 先揭 B–C，再揭 A–B。带课人用正式讲评与实收槽位对应回签发时的修订和署名。
7. 停止编排，取得权威清单。讲评台核齐全部正式卡，在册中按 B–C、A–B 的实际首次揭晓顺序固定原件引用。
8. 用同库重开两端，按原号读册、读逐卡原件，并复领一次提交后失答的正式讲评。

## HTTP API

POST 发送 `Content-Type: application/json` 和 JSON 对象。GET 将参数放在查询串。正常返回 HTTP 200 和实际业务对象。错误返回含 `error` 的 JSON 对象，缺项等附带具体卡号或分项。各写入类型的 `request_id` 在该类型内绑定首次成功输入。重复同业务输入返回原件，成功号改参返回 `request_conflict`。未成功的请求可以在补齐前置条件后重投。

### 编排台

| 方法及路径 | 输入与结果 |
| --- | --- |
| `POST /photos/register` | `photo_id`, `revision_id`, `credit`, `artwork`, `available`，返回冻结修订。`artwork` 为对象，可附扩展元数据。`available` 为布尔。缺字段拒绝，旧键异件为 `revision_conflict`。 |
| `POST /photos/sample` | `photos` 为登记对象数组，返回 `inserted` 和 `retained` 的修订键。 |
| `GET /photos/revision` | `photo_id`, `revision_id`，读取精确修订。 |
| `POST /sessions/open` | `session_id`, `topic`，返回场次状态。 |
| `GET /sessions` | `session_id`，读取场次状态。 |
| `POST /cards/preview` | `session_id`, `topic`, `left`, `right`。左右均为 `{photo_id, revision_id}`，结果含匿名槽与展示图样。 |
| `POST /cards/issue` | 同预检输入加 `request_id`，返回正式签发包。 |
| `GET /cards/envelope` | `card_id`，取冻结签发包。 |
| `GET /sessions/cards` | `session_id`，取当前已签卡号序列。 |
| `POST /sessions/stop` | `session_id`，停止本场新签发并固定最终 `session_id` 和 `card_ids`。再次停止返回原清单。 |
| `GET /sessions/manifest` | `session_id`，读取权威最终清单。场开放时报 `session_open`。 |

缺未知键返回 404。预检和签发拒绝 `same_photo`、`revision_unavailable`、`revision_not_displayable`、`topic_mismatch` 和 `session_stopped` 所对应的业务条件。签发包的 `proof_hash` 是印样规范 JSON 的 SHA-256 小写十六进制值。规范 JSON 按键排序、ASCII 转义，并以紧凑分隔符编码。槽位数组次序参与比较。

### 讲评台

| 方法及路径 | 输入与结果 |
| --- | --- |
| `POST /cards/receive` | 发送完整签发包，返回实收后匿名卡。错配包拒绝，结构有效的同号异件返回 `receipt_conflict`。 |
| `GET /cards/anonymous` | `card_id`，返回印样。每个槽含 `slot`, `label`, `display`。 |
| `POST /critiques/draft` | `card_id`, `scores`, `opinion`。按代号填写整个当前草稿，缺项和 `null` 表示待填。意见省略时为空。返回按实际左右槽归一化的数据。 |
| `GET /critiques/draft` | `card_id`，取当前保存的草稿。 |
| `POST /critiques/finish` | 同草稿字段加 `request_id`，提交完整四项。返回 `critique_id`、按槽分项及总分、`difference`、`direction` 和意见。 |
| `GET /critiques/formal` | `card_id`，按卡查正式讲评。 |
| `POST /reveal` | `card_id`, `request_id`，返回逐卡揭晓件和首揭次序。欠正式讲评时报 `missing_critique` 并列卡。已揭晓卡复领原件。 |
| `POST /close` | `session_id`, `card_ids`, `request_id`。讲评端联系编排台核对权威清单。列表须无重复且成员一致，输入顺序可不同。册内保留权威签发序清单，原件引用按首揭顺序排列。 |
| `GET /items` | `item_id` 为 `reveal_id` 或 `folio_id`，返回冻结原件。未知号为 `unknown_item`。 |

`scores` 样例如下。

```json
{"甲":{"composition":4,"light":0},"乙":{"composition":2,"light":2}}
```

定稿拒绝缺项、布尔、非整数和越界值。`difference` 是左总分减右总分。`direction` 为 `left`、`right` 或 `tie`。讲评册首次封存时，开放场报 `session_open`，清单不符报 `manifest_mismatch`，尚欠揭晓报 `missing_reveals` 并列卡，编排台无法联系报 `curation_unavailable`。封册后同号同参可从本库复领。按册中 `reveal_id` 继续查逐卡署名、图样和正式讲评。
