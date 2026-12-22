# 城里见的内容来源

活动资料按北京时间记录。访客浏览静态页面时不会触发采集。资料由维护者运行同步命令或通过 Codex 核实后写入仓库，再由静态构建发布。

## 程序可以检查哪些列表

| 入口 | 模块 | 每轮检查范围与限制 |
|---|---|---|
| [武汉本地宝活动汇总](https://wh.bendibao.com/xiuxian/)、[市集](https://wh.bendibao.com/xiuxian/shiji/)、[展览](https://wh.bendibao.com/xiuxian/zhanlan/)、[音乐演出](https://wh.bendibao.com/xiuxian/yinyueyanchu/) | `city.py` | 综合页及 11 个分类列表。读取活动卡片，保留攻略链接。仅凭「免费礼品」不能认定免票。没有结束日期的长期展览会跳过。 |
| [东湖高新区](https://www.wehdz.gov.cn/2022/ggxw_68627/tz_68628/)、[硚口区](https://www.qiaokou.gov.cn/qkxw/tzgg/) | `gov.py` | 每区最多 4 篇相关公示。用许可编号关联场次和明确的撤销信息。审批通过只说明获批，无法证明已开售、仍有票或一定如期演出。 |
| [湖北省图书馆影视预告](https://www.library.hb.cn/hd/hdyg/ysyg/) | `library_feed.py` | 检查前 20 段预告。按放映厅和时刻识别换片。同一时刻的片名冲突时跳过。新场次不沿用其他场次的免费标记。 |
| 华科 [软件](https://sse.hust.edu.cn/index/xshd.htm)、[管理](https://cm.hust.edu.cn/index/xshd.htm)、[数学](https://maths.hust.edu.cn/kxyj/xsbg.htm)、[土木](https://civil.hust.edu.cn/index/xsdt.htm)、[能源](https://energy.hust.edu.cn/xsfc/cxcy.htm)、[经济](https://eco.hust.edu.cn/rcpy/xsgz/xstz.htm) | `sources.py` | 每院列表最多读取 5 篇详情。前四个来源关注讲座，后两个关注比赛。时间模糊、只有海报或地点冲突时跳过。院系提交期限只适用于相应通知。 |
| [华科就业信息网](https://job.hust.edu.cn/searchJob.do?fbsj=0&type=0) | `jobs.py` | 检查列表和最多 6 篇详情。保留场次时间和场地。楼层矛盾时提示核实。 |

## 武汉初始目录

`content/wuhan/city.json` 初版含 24 项城市活动或路线和 11 条校园资讯。每项有 `source`、`url` 和核实日 `checked`。部分条目用 `extra` 提供交叉核对链接。

| 内容 | 初始资料中的查证入口 |
|---|---|
| 文娱、演出、市集 | [武汉市商务局](https://sw.wuhan.gov.cn/xwdt/gzdt/202612/t20261203_2888435.shtml)、[演出票务页](https://www.showstart.com/event/315433)、[新天地活动攻略](https://wh.bendibao.com/xiuxian/20261221/202351.shtm) |
| 展览、电影 | [武汉双年展](https://wlj.wuhan.gov.cn/zwgk_27/zwdt/jdxw/202610/t20261029_2870406.shtml)、[省图放映预告](https://www.library.hb.cn/hd/hdyg/ysyg/) |
| 城市散步 | [东湖绿道](https://3g.wuhan.gov.cn/sy/whyw/202408/t20240807_2438898.shtml)等自选路线。免费通行不含租车、餐饮等费用。 |
| 华科校园 | [软件学院论坛](https://sse.hust.edu.cn/info/1077/4818.htm)、[经济学院实践赛](https://eco.hust.edu.cn/info/1004/13573.htm)等学院通知。 |

维护者可补充公开网页。部分来源没有自动采集器，需人工或 Codex 定期复核。滚动网页可能替换旧片单或旧通知。费用、余票、入场资格和临时开放时间以主办方最新公告为准。

## 更新范围

- 各城市用独立目录。新增城市时，先核对主办方名称与域名，把批准的主机名加入该城市的 `hosts`。它控制内容中能出现的 HTTPS 链接，不会触发程序访问这些域名。
- 目前只有武汉内置了自动采集器。代码只访问预先指定的公开 HTTPS 入口，读取站点的 robots.txt，限制频率、超时和响应大小，拒绝重定向。采集过程中不会调用模型，也不读取用户偏好。
- 网站结构调整、站点限制、登录要求或网络故障会影响结果。检查命令输出中的各来源状态。查不到新活动时保留旧资料，不推断活动取消。开发环境已用模拟页面验证解析行为。每个实际来源的联网采集仍需在运行环境中核对。
- 活动同一 ID 表示同一场次。标题、地点和开始时间相同的重复记录会被拦截。明确撤销的 ID 进入该城市的 `withdrawn` 列表，已撤销公示号下的各场次同步下架。省图使用 `cancelled_films` 按场次和片名保留撤销记录，同一时刻的改片可另外收录。
- `checked` 是对应条目的资料核实日期。`updated` 是该城市内容最近变化的日期。其他来源成功同步不会改写未能复核条目的日期。程序不会因为旧条目过期而自动删除它。
- 使用 `python update.py --check` 离线校验全目录。编辑、导入、发布和回退方法见 [编辑手册](EDITOR.md)。

## 福州与两城附加资料

福州由维护者 Agent 核验 [福建省文旅厅演出信息](https://wlt.fujian.gov.cn/zwgk/sjfb/ychdcx/)、[福州市文旅局](https://wlj.fuzhou.gov.cn/)、[东南网专题](https://www.fjsen.com/zhuanti/node_320202.htm)、秀动等公开来源。武汉的五类列表采集器仍可单独运行。福州不调用武汉适配器。

- 地图用 WGS84。场馆与近似区域分开标注。每个点保留定位依据。示意图坐标参考 [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) 和 [Mapcarta](https://mapcarta.com/)，地图衍生数据适用 ODbL。[武汉](../web/atlas-wuhan.json)与[福州](../web/atlas-fuzhou.json)分别保存按公开锚点手绘的概略水系、街道、绿地和地名。武汉参考[城市地物](https://mapcarta.com/15963448)，福州参考[城市地物](https://mapcarta.com/W481562223)及维基百科的桥梁、车站坐标。内置矢量示意图仅供查看相对位置，未绘制行政边界，无导航功能。活动更新后自动重新计算点位。
- 配图按主办方海报、活动资料图、场地配图、内置插画的顺序选用。只使用公开宣传资料，并保留图源和署名。原图版权归原作者所有。需要纠错或移除可通过项目 issue 联系维护者。图源覆盖不等于缓存下载成功率。下载统计见每次构建日志。
- 体验来自公开游记、点评、访谈、观众留言等。以简短转述呈现，保留出处、时间和原链接。往届、其他场次或场馆反馈不代表本期实况。平台要求登录、原文无法打开、日期不确定时不采纳。
