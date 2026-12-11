<!-- ryantey2003 · project rules for Claude Code -->
# Ryanzzy 光储·硅/锂研究 · 加密网站（项目规则）

本仓库是**公开**的 GitHub Pages 网站：https://ryanzy21.github.io/ryanzzy-research/ 。页面是单文件 `index.html`，打开时要输入密码，资料在浏览器里解密。网站主人 Ryan 不熟悉终端和 git，**跟他说话用中文，一次只给一个命令，说明做什么、看到什么算成功**。

完整架构、同步流程和交接说明在私有仓库 `RyanZY21/smm-library_ryantey2003` 的 `CLAUDE.md`，本机上手步骤在那边的 `docs/本机上手_ryantey2003.md`。

## 文件

| 路径 | 内容 |
|---|---|
| `index.html` | 整个网站：样式、解密、左侧目录、首页面板（地图、数字卡、产业链流程）、搜索、阅读页都在这一个文件里 |
| `assets/world_ryantey2003.json` | 首页地图的国家轮廓（Natural Earth 1:110m，公共领域，已投影好），由 `tools/build_world_map_ryantey2003.mjs` 生成 |
| `tools/build_world_map_ryantey2003.mjs` | 重新生成地图文件的脚本（用法写在文件开头） |
| `data/key_ryantey2003.json` | 用密码包好的数据钥匙（PBKDF2-SHA256 600,000 次 → AES-GCM），没有原始钥匙 |
| `data/library_ryantey2003.enc` | 全部条目：JSON → gzip → AES-GCM |
| `data/page_<名字>_ryantey2003.enc` | 用同一把钥匙加密的独立页面和数据：`storage-teardown`（储能拆解平台，整页 HTML）、`trade-flow`（光伏贸易流向，整页 HTML）、`pv-projects`（光伏终端项目库，整页 HTML）、`ess-atlas`（储能研究图谱，整页 HTML）、`chain-knowledge`（产业链核心数据，JSON）、`chain-data`（各环节 SMM 价格、指标、工艺与材料，JSON）、`fin-pv`（A 股光伏上市公司财报，JSON）。明文原稿在私有仓库 `site-pages/` |
| `tests/test_site_ryantey2003.py` | 浏览器测试，自带测试密码和测试数据，不碰 `data/` |
| `.github/workflows/site-test_ryantey2003.yml` | 每次推送自动跑测试 |

`data/` 由云端定时任务（工作日每小时）写入，**不要手改**。所以每次开工前先 `git pull`，推送被拒时也先 `git pull`。

## 必须遵守

1. **这个仓库是公开的。** 只能放网页代码和加密后的数据。原始钥匙 `k`、`site_key_ryantey2003.json`、明文条目、任何 mirror.json 都不能提交到这里。提交前用 `git diff --cached` 看一眼。
2. **水印**：文件名和代码里带 `ryantey2003`（注释、`data-ryantey2003` 属性、常量、元数据等多处），页面上看得见的文字里不出现。
3. **Ryan 让改的，直接上线。** 推送到 `main` 就等于改线上网站。Ryan 2026-12-10 定的规矩：他交代的改动直接改到线上，不用先做预览再等他批准；改完测试全部 ok、`git diff --cached` 确认没有钥匙和明文，就推送 `main`，然后告诉他改了什么。他没要求的改动不要自己上线；需要他登录、授权的事仍由他自己点。
4. **改完先跑测试**：`python3 -m unittest discover -s tests -v`，全部 ok 再推送。云端环境「Ryan Work」的启动脚本会装好和自带浏览器同版本的 Playwright。

## 页面结构（2026-12-10 改版）

- 登录页：左边深色介绍栏（标题、三项功能、淡色世界地图，只用公开的地图文件，不显示任何资料内容），右边「欢迎回来」密码框（显示/隐藏、大写锁定提示、在这台设备记住、解密中转圈）。
- 访问密码一人一个：Ryan 用自己的主密码；别人要看，Ryan 在资料库页面「访问密码」里填名字生成一个（形如 `abcd-efgh-jkmn-pqrs`，默认 30 天），发给对方。访客登录后左下角显示「访客 名字 · 密码有效至 日期」。到期或被停用的密码登不进，记住过的设备也会被锁回登录页。没有登录记录和在线名单（要另接实时数据库，暂不做）。
- 左侧目录（编号 01、02…）：首页、最近更新、问资料库（打开 claude.ai 上的资料库页面）；产业链（光伏、财报分析、储能、未归入环节；每条链右边有小箭头，点开列出它的全部环节，正在看的那条链自动展开、当前环节高亮，手动展开的记在本设备 localStorage `rz2003-nav-open`；整页工具如储能拆解平台不单列，放在所属环节页里）；国家与地区；资料类型。窄屏收成左上角菜单。
- 顶栏：当前位置、搜索框（首页隐藏，用大搜索框）、「资料库主页 ↗」。右下角浮动按钮「问资料库」同样打开 claude.ai 资料库页面（`LIBRARY_URL`，只有 Ryan 的账号打得开）。
- 首页：标题与大搜索框、常查词（`OFTEN` 里有结果的前 5 个）、世界地图、5 个数字（资料数、光伏相关、储能相关、国家与地区、近 7 天资料）、「光储从原料到终端」流程、最近更新。
- 地图按条目的 `region`（地区）字段着色：深浅 = 直接写了这个国家的资料数（1 / 2–4 / 5–9 / 10–29 / 30+）；斜线 = 只在所在大区（东南亚、欧洲等）里提到。全球、出口不上地图。
- 侧栏在大屏上封顶：默认宽 `clamp(240px, 17rem, 300px)`，目录文字 `clamp(13px, .92rem, 15px)`、小标题最大 12px、子项最大 14px，所以 1920 / 2560 的屏幕上目录不会跟着正文一起放大（2026-12-11，Ryan 说别的设备上目录字太大）。
- 左侧目录不显示条数。左栏宽度可以拖右边缘调整（键盘左右键也行），存在本设备 localStorage `rz2003-side-w`，双击恢复默认；宽度 860px 以下收成菜单时不显示拖动条。
- 鼠标指在任何图表上（条目价格图、SMM 指标小图、财报图、放大图）显示那一期的竖线、圆点和「日期：数值 单位」：每期一个透明的 `rect.hit`（`hitRect()`，带 `data-cx/cy/t`），悬停脚本在文件末尾；手机上点一下也显示。
- 图表都能点开放大（`data-zoom`，注册在 `ZOOM`，每次切页清空）：大图 + 数据表（期间、数值、较上期，最新在上）+「复制数据」（制表符分隔，可直接贴进 Excel）；Esc 或点空白处关闭。SMM 指标小图：柱子浅色、最新一根实色，折线下方淡色填充。
- **问资料库（网站内嵌 Claude）**：右下角「问资料库」和目录「问资料库（AI）」在网站里打开右侧面板，不再跳 claude.ai。第一次要贴一把 Anthropic API 钥匙，只存在这台电脑浏览器的 localStorage `rz2003-ai-key`（模型选择 `rz2003-ai-model`，默认 claude-opus-5-5，可换 claude-sonnet-5-5），从不写进网站文件；访客用自己的钥匙。调用用官方 SDK（`assets/anthropic-sdk_ryantey2003.mjs`，@anthropic-ai/sdk 1.19.0 用 esbuild 打成一个浏览器 ESM 文件，`dangerouslyAllowBrowser`，面板第一次发问时才加载；许可证在 `assets/anthropic-sdk_LICENSE_ryantey2003.txt`）。工具在浏览器里跑：search_library、read_entry（解密后的条目）、chain_node（环节价格、指标、核心数据）、fin_companies（财报）。流式输出、手动工具循环（最多 10 轮）、effort medium、服务端 refusal fallback（`fallbacks: "default"`）。要 SMM 实时价格仍到 claude.ai 资料库页面的问资料库（那里接 SMM-MCP）。测试里用 `window.RZ2003_AI_SDK` 换成假客户端。
- 侧栏底部「刷新」：用内存里的钥匙重新取最新加密数据、重画目录和当前页，不用重新输密码（钥匙换过则重新解锁）。
- 整条链的独立页面：`PAGES` 里 `node: ""` 的页面（现在是光伏的「光伏2027环节×区域全景」`pv2027`，20261209 CPIA 总结）排在该链目录折叠的第一行（`a.kid.pg`），也出现在产业链页的页面卡片里，不出现在环节页；打开时目录高亮这一行并展开所在的链（`test_whole_chain_page`）。
- 目录三层：产业链（光伏、储能）→ 环节 → 细分产业（链接 `#/n/<环节>/<序号>`，跳到环节页对应的细分产业段）；财报分析在两条链后面，展开是 11 个环节；未归入环节放在资料类型最后。
- 标志（2026-12-10 改，仿维基百科那种感觉，不照搬）：衬线小型大写字标 RYANZZY，结尾肩上挂 Si（红 = 光伏）/ Li（蓝 = 储能）两格实心元素徽章，下面一行衬线副标题「光储 · 硅/锂研究」。尺寸全用 em，`.rz2003-logo` 一个字号控制整组；侧栏是尺寸容器（`container-type:inline-size`），字号 `clamp(.8rem, calc((100cqi - 3rem) / 6.1), 1.95rem)`，拖到最窄 180px 也不截字（`test_sidebar_width_and_no_counts` 检查）。登录页、侧栏、顶栏三处用同一套标记。
- 收起目录：侧栏标志左边的 ≡（`#sideFold`）在宽屏（961px 以上）把侧栏整个收起，正文占满宽度；顶栏出现 ≡（`#menuBtn`）和小标志，点 ≡ 再展开。状态存在本设备 localStorage `rz2003-side-hidden`。手机上 ≡ 仍是打开 / 关闭抽屉（`test_fold_sidebar`）。
- 尺寸随屏幕走：根字号 `clamp(13px, min(0.5vw + 8.6px, 1.65vh + 1.5px), 24px)`（小屏、矮屏更小，少滚动），内容最宽 `140rem`（跟字号一起放大），大屏不留空白；宽度 960px 以上首页地图都在标题右边。改布局时用 `tests/` 里的 `test_fits_the_screen` 检查 1280 和 2560 两种宽度。
- 光伏产业链 10 个环节：工业硅、多晶硅、硅片、电池片、组件、辅材、逆变器与系统、设备、装机与项目、贸易与政策。储能 9 个：锂资源与锂盐、电池材料、电芯、系统集成、AIDC、电力、招标与项目、装机与需求、政策与市场。
- 产业链页（`#/c/…`）先是「环节与细分产业」卡片：每个环节的细分产业、领头价格和近 1 月涨跌、价格 / 数据 / 资料数量。
- 环节页（`#/n/…`）从上到下：细分产业按钮（点了跳到该段）→ 价格速览（每个细分产业一个最新价）→ 独立页面卡片（系统集成里是储能拆解平台）→ 核心数据 → 每个细分产业一段（SMM 价格表：最新、单位、近 1 月 / 近 3 月涨跌、近 3 个月小走势；SMM 指标小图：产量、进出口、装机、招标、出货画柱，库存、开工率、产能、成本画线，鼠标停在柱或点上看数值）→ 工艺与材料（原料 → 产品、工序、关键材料、部件、每 GWh 材料用量、关键设备）→ 上市公司财报卡片 → 相关资料 → 会议小结。涨跌用 ▲ 红 / ▼ 绿加数字，不只靠颜色。价格、指标和工艺来自 `chain-data`。
- 工艺流程（环节页「工艺与材料」最上面，`flowHtml` / `fxLane`）：数据是 chain-data 的 `nodes[环节].flow.routes[]`（私有仓库 `chain-data-src/flow_ryantey2003.json`）。每条路线一条带底色的横道：SVG 里每步一个设备图标（`FX_ICONS`，150×128 一格，地面 y=112，管道 y=82），图标之间的管道里有 5 个颗粒在流（CSS 动画，颜色按流出物料状态 `.o-ore/.o-melt/...`），从上方加入的原料（`f`）画成滴落的小管；图标下面是 HTML 文字（名称、条件、说明、链接）。链接 `环节|细分产业` 按细分产业名字找位置，变成 `#/n/<环节>/<序号>`。多条路线有切换按钮；暂停（`.paused`）、速度（Web Animations 的 `playbackRate`，存在 `FX.rate`）、全屏（`requestFullscreen`）。系统设了「减少动态效果」就默认暂停。路线比框宽时右边渐隐，并显示「左右滑动看全部工序 →」（ResizeObserver 检查）。有流程图时不再列旧的「原料 → 产品」和工序列表。测试 `test_process_flow`；`window.RZ2003_FX_ICONS` 给测试核对图标齐全（测试里的 `FLOW_ICONS` 要和私有仓库构建脚本的一致）。
- 核心数据：技术路线占比（分段条）、产量产能、价格、企业动向和判断，每条下面写来源条目和时间，鼠标停在句子上看原文摘录。数据来自 `chain-knowledge`；没有核心数据的环节只列资料。首页流程图每个环节显示一句要点（`head`）。会议小结不混在「相关资料」里，单独列在页面最下面「会议小结」。
- 财报分析（`#/f`，目录里在「光伏产业链」下面）：A 股光伏 150 家公司按 11 个环节汇总（营收、归母净利、毛利率、亏损家数、最新季度）；`#/f/<环节>` 列该环节公司；`#/f/c/<六位代码>` 是单家公司历年利润表、现金流量表、资产负债表和营收、净利柱图。负数标红。数据来自 `fin-pv`。产业链环节页有「上市公司财报 →」卡片。
- 独立页面（`PAGES`，每个挂在一条链的一个环节下）：`#/p/trade-flow` 光伏贸易流向（光伏 · 贸易与政策；2026 年 1—7 月电池片、组件海关数据，MapLibre 流向图 + 桑基图 + 双边明细）、`#/p/pv-projects` 光伏终端项目库（光伏 · 装机与项目；约 9.6 万个项目单元、NZIA 政策场景、382 条政策）、`#/p/ess-atlas` 储能研究图谱（储能 · 电芯；SMM 储能研究图谱 11 个专题，含客户量和分客户价格）、`#/p/storage-teardown` 储能拆解平台（储能 · 系统集成）。这几个页面原本内嵌了 MiSans 字体（每个 4–10 MB），放上网站的版本删掉了字体，其余一字不改；贸易流向页给父窗口发消息的目标改成 `'*'`，否则在沙盒里会报错。网站解锁后再取 `data/page_storage-teardown_ryantey2003.enc`，解密后放进沙盒 iframe（`allow-scripts`，不给 `allow-same-origin`，页面读不到网站的钥匙）；「新窗口打开 ↗」用同一份内容开新标签页。入口：首页流程框右上角、储能产业链页、系统集成环节页的卡片和细分产业按钮；打开后路径是「储能产业链 / 系统集成 / 储能拆解平台」，目录高亮储能产业链。页面里的 3D 要从 cdn.jsdelivr.net 加载 three.js r128。
- 网址：`#/g` 国家与地区总表，`#/g/IND` 某国（本国 + 所在大区），`#/g/东南亚` 某个标注，`#/g/@overseas` 海外，`#/g/@none` 未标地区，`#/w` 近 7 天资料（按资料自己的日期），`#/s/pv`、`#/s/ess` 光伏 / 储能相关，`#/a` 全部。

## 常见改动

- **产业链环节**：在 `index.html` 里找 `const CHAINS`。每个环节是 `{k, n, up, down, re}`：`k` 是英文短名（出现在网址 `#/n/ess:aidc` 里），`n` 是显示名，`up` / `down` 是首页流程图里左边的来源和右边的去向（保持一行，6 个字左右），`re` 是匹配标题、英文名、主题、标签和摘要的正则。条目先按 `sectors` 判断属于哪条链，同一条可以同时落在几个环节里。储能链现在的顺序：锂资源与锂盐 → 电池材料 → 电芯 → 系统集成 → AIDC → 电力 → 招标与项目 → 装机与需求 → 政策与市场。
- **资料类型**：找 `const TYPES`；左侧目录里的顺序看 `TYPE_ORDER`。
- **地区**：国家按中文名自动认（地图文件里有）；简称写进 `ALIAS`（如 印尼、澳洲）；大区写进 `REGIONS`（ISO 三位代码列表）。地图配色在 CSS 的 `--m1` 到 `--m5`，改之前先确认从浅到深、单一色相。
- **常查词**：找 `const OFTEN`。
- **更新产业链核心数据**：改私有仓库 `site-pages/chain-knowledge_ryantey2003.json`。结构 `{updated, nodes: {"ess:cell": {head, mix: [{title, unit, parts: [{n, v}], q, src, asof}], facts: [{k, t, q, src, asof}]}}}`；`k` 是 占比/产量/产能/出货/价格/装机/需求/订单/企业/政策/判断；每条必须有原文摘录 `q`（来源条目里逐字存在）和来源条目 `src`。`mix` 最多 6 段，`unit` 为 `%` 且合计不足 100 时自动补「其他 / 未列出」。
- **更新产业链价格与指标**：在 Claude 会话里用 SMM MCP 重新取数，覆盖私有仓库 `chain-data-src/` 里的 `prices_*`、`series_*` 文件（格式见 `tools/build_chain_data_ryantey2003.py` 开头），再运行 `python3 tools/build_chain_data_ryantey2003.py`，下次同步加密上线。环节下的细分产业名和顺序在该脚本的 `SUBS`。
- **更新财报数据**：在私有仓库运行 `python3 tools/build_fin_ryantey2003.py <A股光伏财务情报平台 platform.html>`，会重写 `site-pages/fin-pv_ryantey2003.json`，下次同步加密上线。
- **加一个独立页面**：在私有仓库 `site-pages/` 放 `<名字>_ryantey2003.html`，下次同步会加密成 `data/page_<名字>_ryantey2003.enc`；再在本仓库 `index.html` 的 `const PAGES` 加一项 `{n 显示名, chain 属于哪条链, node 属于哪个环节, lead 一句说明}`。删掉 `site-pages/` 里的文件，下次同步会删掉对应的 `.enc`。
- **本机预览**：`python3 -m http.server 8000`，然后打开 http://localhost:8000 ；用 Ryan 的网站密码登录，看到的是最近一次推上来的真实数据。

## 数据格式（与私有仓库 `tools/build_site_ryantey2003.py` 一致）

- 钥匙文件：`{generator, v, kid, kdf: "PBKDF2-SHA256", iter, salt, wrapIv, wrapped, slots?}`，base64。`salt/wrapIv/wrapped` 是 Ryan 主密码包的原始钥匙。`slots` 是访客密码：`[{id, salt, iv, w}]`，`id` 是密码第一段（4 个字符，公开），`w` 用该访客密码（同样 PBKDF2 600,000 次）包着 `{k, n 名字, x 最后有效日 YYYY-MM-DD 或空}`。同步时已过期的不发布；停用一个访客会换新钥匙（`kid` 变），其余访客的密码不变。
- 数据文件：`{generator, v, kid, iv, ct}`；解密后 gunzip，得到 `{generator, exported_at, count, items}`。
- 「在这台设备记住」把 `{kid, k, s 槽位 id 或 owner, n, x}` 存在浏览器 localStorage 的 `rz2003-research-key`；`kid` 变了、访客槽位不在了或过了 `x`，自动作废。
