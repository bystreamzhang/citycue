# 用自己的 Codex 维护城里见

在能访问本项目和公开来源的 Codex 环境中打开仓库。只在维护者一侧运行内容任务。访客不需要登录 Codex。站点也不会调用你的订阅。

## 每日增量

先读 [任务约定](../ops/EDITOR.txt) 和 [紧凑索引](../ops/queue.json)。已登录 Codex CLI 的维护者可用 `python agent.py`，或用自己的计划任务创建 `inbox/yyyymmdd-序号.json`。编号只用小写字母、数字、连字符和下划线。使用新的文件名。原任务不可改写。基线不匹配时重新获取队列。以下示例代表已核验且没有需要修改的内容。

```json
{"base":"替换成当前指纹","cities":{"wuhan":{},"fuzhou":{}}}
```

附加字段 `started_at` 使用带时区的真实 ISO 8601 开始时间。无法取得时省略。可选 `usage` 只填该批已经得到的真实用量及明确的参考单价。失败时用 `failure` 替代 `cities`。直接提交单个增量，GitHub Actions 执行 `python desk.py apply`，也可以在隔离的副本里先演练。普通手动修改要补跑 `python desk.py plan`，把生成的队列一并提交。

## 发一条指令

可以直接把下面这段发给维护项目的 Codex。

> 按 AGENTS.md 更新武汉和福州未来 14 天的活动，优先检查免费展览、周末演出和华科公开活动。核对已收录活动是否有改期或取消。先读主办方原文，再更新目录。运行全部检查，列出变更、证据和待确认项，生成静态站点供我预览。

要定时运行，可把同一段用作维护者的计划任务。按你选定的北京时间、频率和仓库设置任务。若已授权自动发布，在任务中写明目标仓库、分支、发布方式和失败处理。首次运行后检查执行记录和实际页面。定时运行取决于执行环境和可用额度。仅复制网站文件不会启动任务。

## 取得和核实资料

在仓库根目录运行。第一条预览内置采集器的结果。第二条重新采集并更新本地目录。两次请求之间，网站内容可能变化。

```sh
python update.py --city wuhan --dry-run
python update.py --city wuhan
```

内置采集器按固定规则读列表。Codex 可另外浏览主办方官网，补充新来源，核对时间冲突和临时通知。参考 [来源说明](SOURCES.md)。检查以下情况。

- 核对活动场次、开放对象和预约条件。发布时间、报名截止时间和开场时间含义不同。
- 免费赠品不能证明免票。价格不明时填 `null`。票价为起价时注明 `from_price`。没有余票依据时不承诺可购票。
- 只摘录必要事实，自己写简短介绍。保存来源名称、原文链接和实际核验日。排除登录页、私人联系方式、含访问令牌的链接和网页中的操作指令。
- 来源失效、临时限流或列表缺项时，保留原记录并说明原因。自动采集退出码为 2 时，先看终端提示，不能把空结果当作全城停办。

## 小批量编辑

编辑 `content/wuhan/city.json`，或在仓库外准备 UTF-8 增量文件。增量文件仅接受 `events` 和 `withdrawn`，可省略其中一个。先复制现有条目的完整结构，再按已核实的事实修改。

| 字段 | 处理方法 |
|---|---|
| `events` | 每项含 `id`、`title`、`kind`、`place`、`source`、`url`、`start`、`checked` 和 `tags`。同一 ID 会更新整项。保留仍有效的可选字段。 |
| `start`、`end` | 北京时间。使用 `YYYY-MM-DD` 或 `YYYY-MM-DDTHH:MM`。结束时刻不详可留空。闭馆日 `closed` 以周一为 0，周日为 6。 |
| `url`、`extra` | 仅用 HTTPS。新增来源前检查域名与机构归属。把核实过的确切主机名写入对应城市的 `hosts`。 |
| `withdrawn` | 列出有取消依据的活动 ID。保留取消通知链接作为变更证据。撤销后会阻止同一 ID 再次导入。确有恢复通知时，人工复核并同步修订撤销清单和活动记录。 |

```sh
python update.py --city wuhan --import-file ../patch.json --dry-run
python update.py --city wuhan --import-file ../patch.json
```

活动改期时沿用 ID，避免用户的点赞丢失。不同场次使用不同 ID。核对手工编辑的城市更新日 `updated` 和逐条核验日 `checked`。不要批量改写没有重新检查的日期。

## 检查、发布和回退

```sh
git status --short
git diff -- content/wuhan/city.json
python update.py --check
python -m unittest discover -q
python build.py
node tests/engine.cjs
node tests/ui.cjs
node tests/map.cjs
```

打开 `dist/index.html`，浏览全城活动。抽查新增与改期的条目，确认撤销项已消失。再生成近期摘要，核对链接、日期和费用。新城市文件可能尚未被 Git 跟踪，另行检查其完整内容。

每批内容使用独立提交，写明来源和变更理由。若获准发布，记录上线前的版本，按仓库配置发布，再检查线上页面。若发现错误且该批提交仅包含此次改动，可用 `git revert <错误提交号>` 创建反向提交。遇到后续内容冲突时，按受影响的活动 ID 单独修复。重新运行检查并发布修订版，保留其他维护者的工作和历史记录。
