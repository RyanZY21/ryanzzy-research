<!-- ryantey2003 · project rules for Claude Code -->
# Ryanzzy 光储·硅/锂研究 · 加密网站（项目规则）

本仓库是**公开**的 GitHub Pages 网站：https://ryanzy21.github.io/ryanzzy-research/ 。页面是单文件 `index.html`，打开时要输入密码，资料在浏览器里解密。网站主人 Ryan 不熟悉终端和 git，**跟他说话用中文，一次只给一个命令，说明做什么、看到什么算成功**。

完整架构、同步流程和交接说明在私有仓库 `RyanZY21/smm-library_ryantey2003` 的 `CLAUDE.md`，本机上手步骤在那边的 `docs/本机上手_ryantey2003.md`。

## 文件

| 路径 | 内容 |
|---|---|
| `index.html` | 整个网站：样式、解密、产业链分类、搜索、阅读页都在这一个文件里 |
| `data/key_ryantey2003.json` | 用密码包好的数据钥匙（PBKDF2-SHA256 600,000 次 → AES-GCM），没有原始钥匙 |
| `data/library_ryantey2003.enc` | 全部条目：JSON → gzip → AES-GCM |
| `tests/test_site_ryantey2003.py` | 浏览器测试，自带测试密码和测试数据，不碰 `data/` |
| `.github/workflows/site-test_ryantey2003.yml` | 每次推送自动跑测试 |

`data/` 由云端定时任务（工作日每小时）写入，**不要手改**。所以每次开工前先 `git pull`，推送被拒时也先 `git pull`。

## 必须遵守

1. **这个仓库是公开的。** 只能放网页代码和加密后的数据。原始钥匙 `k`、`site_key_ryantey2003.json`、明文条目、任何 mirror.json 都不能提交到这里。提交前用 `git diff --cached` 看一眼。
2. **水印**：文件名和代码里带 `ryantey2003`（注释、`data-ryantey2003` 属性、常量、元数据等多处），页面上看得见的文字里不出现。
3. **对外发布要先问 Ryan。** 推送到这个仓库就等于改线上网站。
4. **改完先跑测试**：`python3 -m unittest discover -s tests -v`，全部 ok 再推送。

## 常见改动

- **产业链环节**：在 `index.html` 里找 `const CHAINS`。每个环节是 `{k, n, re}`：`k` 是英文短名（出现在网址 `#/n/ess:aidc` 里），`n` 是显示名，`re` 是匹配标题、英文名、主题、标签和摘要的正则。条目先按 `sectors` 判断属于哪条链，同一条可以同时落在几个环节里。储能链现在的顺序：锂资源与锂盐 → 电池材料 → 电芯 → 系统集成 → AIDC → 电力 → 招标与项目 → 装机与需求 → 政策与市场。
- **资料类型**：找 `const TYPES`。
- **本机预览**：`python3 -m http.server 8000`，然后打开 http://localhost:8000 ；用 Ryan 的网站密码登录，看到的是最近一次推上来的真实数据。

## 数据格式（与私有仓库 `tools/build_site_ryantey2003.py` 一致）

- 钥匙文件：`{generator, v, kid, kdf: "PBKDF2-SHA256", iter, salt, wrapIv, wrapped}`，base64。
- 数据文件：`{generator, v, kid, iv, ct}`；解密后 gunzip，得到 `{generator, exported_at, count, items}`。
- 「在这台设备记住」把原始钥匙存在浏览器 localStorage 的 `rz2003-research-key`，`kid` 变了自动作废。
