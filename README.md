# chroma-archive · 公有领域视觉档案库

在线浏览：[https://ayaoayaoayao.github.io/chroma-archive/](https://ayaoayaoayao.github.io/chroma-archive/)

灵感源自 [pdimagearchive.org](https://pdimagearchive.org/) 与博物馆开放获取馆藏。收录 **200 件 CC0 公有领域艺术作品**（来自克利夫兰艺术博物馆与大都会艺术博物馆），本地仅保存轻量预览缩略图（约 6 MB）与 7 张策展色墙海报（约 3 MB），每件作品均保留在线高清原图直链，方便搭建个人灵感看板。

> 这是一个独立的个人开源项目，与 `pdimagearchive.org` 或 *The Public Domain Review* 无官方隶属关系。

## 亮点功能
- **四种浏览节奏**：
  - **目录**：正方形浅灰卡纸衬底，完整保留原作比例不裁切
  - **无界**：隐藏所有界面干扰的纯图沉浸墙
  - **漫游**：三联画随机偶遇（点「换一组」刷新）
  - **展板**：7 张 1920×1140 全出血色墙海报，点击可放大下载或进入对应色墙画廊
- **多维筛选与自定义下拉菜单**：支持按色系、冷暖调、主题母题、年代分期、博物馆、构图、关键字与 HEX 色值筛选
- **五色提取与相似配色**：自动提取每幅作品的 5 个代表 HEX 色值，点击色块即可复制；详情页提供 6 张「相似配色参考」并支持「画廊找相似色」
- **本地灵感看板**：收藏作品、记录灵感笔记（自动保存在浏览器本地存储）并一键导出 CSV
- **深浅双模式**：支持「暗室」深色查看模式，方便判断色彩明度

## 快速开始
- **直接离线打开**：双击项目根目录的 `index.html` 即可浏览（无需安装依赖或启动服务）。
- **部署到 GitHub Pages**：开启仓库的 Pages 服务（选择根目录）即可生成在线版。
- **可选：关联自己的 Google 表格**：复制 `config.example.js` 为 `config.local.js`，填入你的表格链接即可在右上角显示「在线表格 ↗」入口。

## 数据与生成脚本
- `thumbs/`：200 张轻量预览 JPEG 缩略图（最长边 480px）
- `boards/`：7 张策展色墙海报
- `data/`：`artworks.json` / `artworks.js` / `artworks.csv`（中英对照数据与五色 HEX）
- `scripts/collect_artworks.py`：从 CMA / Met 开放获取 API 采集 CC0 作品、压缩缩略图并提取主色
- `scripts/topup_colors.py`：定向补充红、黄、绿、蓝等稀缺色系
- `scripts/enrich_and_boards.py`：补充冷暖调、细色名、主题母题、年代分期、视觉指纹去重并渲染色墙海报
- `scripts/build_studio_zh_sheet.py`：将档案写入 Google 表格（需通过环境变量 `ART_ARCHIVE_SHEET_ID` 或命令行参数传入表格 ID，并配置 `gsheets` CLI）

## 版权与鸣谢
- **项目代码**：采用 [MIT License](LICENSE) 开源。
- **作品图像与馆藏信息**：全部来自 [Cleveland Museum of Art Open Access](https://www.clevelandart.org/open-access) 与 [The Metropolitan Museum of Art Open Access](https://www.metmuseum.org/about-the-met/collection-areas/open-access) 的 **CC0 公有领域** 资源。
- **译名说明**：全部 200 件作品提供中文译名并附英文原名对照，确保不曲解馆藏本意；中文译名尚未经过逐条艺术史专家终校，欢迎通过 PR 或 Issue 一起纠错完善。
