# zhilinainovel · 智林书坊

[![GitHub stars](https://img.shields.io/github/stars/dingzhilin1990/zhilinainovel?style=social)](https://github.com/dingzhilin1990/zhilinainovel)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-3.11+-blue?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com/)

> AI 小说创作工作台 —— 项目化管理 · 长篇记忆 · 流式写作 · 素材与基因 · 榜单洞察 · 烂尾续写 · 定时巡检 · 一键成书

**当前版本：v0.11.0** —— **故事资产接入核心写作链路**：导入的资产不再只是陈列，而是按字符预算注入每章上下文（故事记忆 / 人物关系 / 分级大纲 / 情节分析 / 文风预设），并新增「故事资产」页与 13 个只读资产接口

## 它解决什么问题

大部分 AI 写作工具的本质是"把 prompt 丢给模型，把结果贴回来"。写短篇够用，写长篇必崩：
第 20 章主角忘了第 3 章把玉佩交给了谁，反派提前知道了不该知道的事，埋的伏笔再也没回收。

这个项目把写作当成**状态管理问题**来做：

```
章节正文（事实源）
   ├─ 章节摘要        ← 定稿时由 AI 提取
   ├─ 角色当前状态    ← 定稿时回写角色卡
   ├─ 伏笔台账        ← 埋设 / 到期 / 回收 / 逾期预警
   ├─ 滚动前情摘要    ← 累积 + 超长自动压缩
   └─ 版本快照        ← 每次覆盖前留档，可回滚
```

每次写新章节，按字符预算重新装配一份上下文注入模型：
**小说档案 → 本章该收的伏笔 → 角色卡 → 未回收伏笔 → 滚动前情 → 最近两章原文 → 本章细纲**。
不指望模型记住几十万字，只保证它这一刻知道该知道的事。

## 写作质量层（v0.6 新增）

写到几十章之后，真正拖垮稿子的不是"AI 不会写"，而是三件事：

**① AI 腔。** 于是有了 `src/core/deslop.py` —— 12 类中文网文套话规则（预告式结尾、
"不是…而是…"、否定排比、身体反应套话、直接宣布情绪、抽象大词、破折号与口癖密度），
纯本地正则扫描，**不花 token、可解释**：告诉你第几行第几个字像 AI 写的，为什么。
干净度按每千字密度折算，长章节不会因为篇幅大被无端扣分。

**② 角色未卜先知。** 参考 oh-story 的「作者真相 / 读者已知」双时间线：角色卡多了
`secrets` 与 `reveal_chapter` —— 真相照给模型（不给它反而会自己编），但把边界说死：
"第 N 章才揭示，本章一个字都不能写出，其他角色也不得表现得早已知情"。
写后体检会拿真相片段反查正文，提前泄露直接报错。

**③ 该拦的没拦。** `src/core/guard.py` 分两道：写前守卫（缺细纲、上一章没定稿、
伏笔到期、真相揭示日）与写后体检（字数、半截断章、大纲词漏进正文、AI 味、真相泄露）。
都是本地判断，不调模型。

**剧情多线推演**（参考 InkOS）：写下一章前让模型给 2–4 条**互斥**走向 —— 差别必须在
"主角做了什么选择"上，每条带节拍、关键选择、局面变化、风险与匹配度。推演只写候选计划，
不碰正文；挑中哪条由作者点「采用」，才落成细纲。

## 界面

十三个页面，各管一件事，不再是"一排按钮"：

| 页面 | 作用 |
|---|---|
| **工作台** | 打开就知道这本书现在什么状态：进度环、每章字数曲线、待办（到期伏笔 / 待定稿 / 缺细纲）、最近编辑、全书检索 |
| **写作台** | 三栏工作区：左目录（可翻页、带状态点与字数）/ 中正文（衬线字体、流式生成、自动保存）/ 右资料（本章细纲、应回收伏笔、上下文预算、历史版本） |
| **大纲** | 章节细纲表 + 单章编辑 + "AI 到底看到了什么"的提示词透视 + **剧情多线推演**（几条互斥走向，挑一条落成细纲） |
| **设定** | 基本信息、角色卡（卡片式，含**作者真相 / 计划揭示章**）、伏笔台账（逾期标红）、前情提要 |
| **审校** | **AI 味体检**（本地规则扫描，逐处标出套话，零 token）+ 一致性评分与问题清单 |
| **基因库** | 拆书拆出来的题材/爽点/人设/文风基因，可搜索、编辑、一键套用到当前书；**素材**分段回看每章生成过的料；**风格提取**分段投喂某作家原文，蒸馏成可执行的文风基因（鲁迅、朱自清……谁都能拆） |
| **金句库** | 拆书产出的金句，支持检索、标记「用在哪一章」、导出 Markdown |
| **工具箱** | 对话 / 场景 / 润色 / 起名 / **灵感**（一句话卖点 → 可下笔的开篇切入点）/ **文言**（文言↔白话逐句对译、白话改写文言、句法赏析与化用），结果可直接插入指定章末尾 |
| **榜单** | 粘贴榜单文本 → 题材分布、热词、与上一份快照的名次对比（新上榜 / 掉榜 / 升降）。不抓站，纯本地解析 |
| **烂尾续写** | 上传没写完的书 → 读出主线、断点、角色现状、未回收线索 → 立成项目（原作标已定稿）→ 按报告规划后续细纲 |
| **定时任务** | 到点自动跑：数据库热备与轮转、项目体检（逾期伏笔 / 断更 / 缺细纲）、全书 AI 味巡检、榜单采集提醒。五段式 cron（每天 / 每 N 小时 / 每周 / 自定义），改完最多 30 秒生效，跑完留运行日志 |
| **故事资产**（v0.11） | 检索故事记忆、按人物/类型筛关系、查看组织与职业、分级大纲、情绪曲线、文风预设，以及「本章模型到底看到了什么」的写作上下文透视 |
| **拆书 · 导入导出** | 拆结构（反推设定）、拆基因（分析并入库 + 情绪曲线）、TXT 切章导入、TXT / Markdown / EPUB 导出 |

视觉上是一套「深空蓝 · 玻璃冷光」的主题：深海蓝渐变底、半透明玻璃面板、亮蓝只用在
「当前选中」和「主要动作」上，正文区用低饱和冷白宋体，夜里读写不刺眼。
主题变量集中在 `src/ui/theme.py`，页面里的颜色一律引用 `var(--*)`，换皮只改那一处。

## 功能

| 模块 | 能力 |
|---|---|
| 项目管理 | 多本书并行，各自独立的世界观/角色/伏笔/章节；按最近活动排序 |
| 设定工坊 | 一次生成简介、世界观、文风、3-5 个角色、2-4 条核心伏笔、首批章节细纲 |
| 章节规划 | 按批续规划细纲（每次最多 20 章），**已有正文的章节不会被覆盖** |
| 正文写作 | 流式输出边写边看；支持按意见重写、续写；手改也算，保存即落库 |
| 定稿归档 | 提取摘要、角色状态变化、新埋伏笔、已回收伏笔，写回记忆，并推荐下一章 |
| **版本历史** | 每次覆盖前自动快照；可在写作台右栏预览并一键回滚（回滚本身也会再留一份） |
| **到期伏笔** | 计划回收章已到/已逾期的伏笔，会在工作台待办、写作台右栏、写作提示词里三处提醒 |
| **全书检索** | 正文关键词检索，命中片段带上下文，一键跳章 |
| 一致性审校 | 检查设定冲突、角色走形、物品错乱、伏笔遗漏，给出评分与修改建议 |
| 拆书 | 粘贴正文，反推世界观/角色/章节结构，可直接建成新项目仿写 |
| **素材推荐** | 按本章细纲 + 爽点基因出 12 条桥段/反转/对话梗/细节，点「用这条」直接进本章额外要求 |
| **风格基因** | 投喂某作家原文（2-5 段、2000 字以上）→ 蒸馏句法/用词/意象/叙述距离/节奏/开头收尾/仿写雷区，每条带原文证据；可存为文风基因、套用到本书（每章写作强制执行）、照指纹试笔一段看像不像 |
| **文言工具** | 文言→白话逐句对译（通假、活用、省略、典故都标）、白话→文言（先秦/汉魏/唐宋/明清四种文体）、赏析与化用 |
| **题材基因** | 内置 10 种：虐文带「糖→虐→痛→释」节拍与四条雷区，古文带「短句、实词、留白」约束；写正文时按题材替换通用要求 |
| **榜单洞察** | 快照式记录榜单，题材占比、书名热词、两次采集的名次变化 |
| **定时任务** | cron 到点触发：备份 / 体检 / AI 味巡检 / 榜单提醒；单实例调度 + 心跳可视，不会两个容器跑重 |
| **故事资产**（v0.11） | 9 张扩展资产表（大纲 / 关系 / 组织 / 成员 / 记忆 / 职业 / 文风 / 情节分析）；按 `CTX_ASSET_*` 预算注入写作上下文，附只读检索 API 与可交互的资产页 |
| **导入数据归一化**（v0.11） | 外部资产导入后自动对齐伏笔状态/章号、角色类型与能力、章节摘要与细纲，避免「数据在库里但产品认不出来」 |
| **烂尾续写** | 读全文（开头 + 结尾）→ 主线/断点/角色/线索报告 → 原作入库 → 续写细纲 |
| TXT 导入 | 按 `第X章` 自动切章，支持 UTF-8 / GBK |
| 导出 | TXT / Markdown / EPUB（可直接进微信读书、Apple Books） |

## 快速开始

### Docker（推荐）

```bash
cp .env.example .env      # 填入 OPENAI_API_KEY
docker compose up -d --build
```

- Web 工作台：<http://localhost:8501>
- API 文档：<http://localhost:8080/docs>

仓库自带的 `docker-compose.yml` 还包含一个 nginx 网关（Basic Auth，唯一对外入口），
生产环境请务必保留，并把 `nginx/.htpasswd` 换成自己的密码。

### 本地

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -U "streamlit>=1.49"       # 界面用到 width / container(key) 参数
cp .env.example .env
streamlit run web_app.py               # 界面（会自动读取 .streamlit/config.toml 主题）
uvicorn src.api.main:app --port 8080   # 接口
```

### 命令行

```bash
python -m src.main new "旧代码" --genre 都市 --theme "被裁员的程序员靠十年前的代码翻身"
python -m src.main write 1 1
python -m src.main finalize 1 1
python -m src.main export 1 --fmt epub
```

## 使用流程

1. **建项目** — 选题材、篇幅，填一句话卖点，勾选"立即生成设定"。
2. **看设定** — 世界观、文风、角色卡、伏笔台账都能直接改。AI 生成的东西不必照单全收，改准了后面才不跑偏。
3. **规划细纲** — 首批 12 章自动生成。写到后面点"生成细纲"续规划，每次 8–10 章比较稳。
4. **写正文** — 在工作台点"开始写第 N 章"进写作台，加点额外要求（比如"这场戏要有雨"），流式生成。
5. **定稿归档** — 这一步别跳过。它把本章摘要、角色变化、伏笔状态写回记忆，下一章才接得上。
6. **审校** — 每写完 3-5 章跑一次，早发现早改。
7. **导出** — EPUB 直接扔进阅读器试读。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/genres` | 题材列表与要素 |
| POST | `/api/novels` | 新建项目 |
| GET | `/api/novels` | 项目列表 |
| GET/PATCH/DELETE | `/api/novels/{id}` | 项目详情 / 修改 / 删除 |
| GET | `/api/novels/{id}/overview` | 工作台聚合数据（进度/待办/到期伏笔/近七日产出） |
| GET | `/api/novels/{id}/search?q=` | 正文全文检索 |
| POST | `/api/novels/{id}/bootstrap` | 生成设定与首批细纲 |
| GET | `/api/novels/{id}/context/{n}` | 预览第 n 章的注入上下文（含到期伏笔与故事资产块） |
| GET | `/api/novels/{id}/assets/*?q=&limit=` | 故事资产只读检索（10 个端点）：summary / memories / relationships / organizations / outlines / careers / plot-analyses / emotion-curve / writing-styles / context/{n} |
| POST | `/api/novels/{id}/chapters/plan` | 续规划细纲 |
| POST | `/api/novels/{id}/chapters/{n}/write` | 写正文（`stream=true` 走 SSE） |
| PUT | `/api/novels/{id}/chapters/{n}` | 手动保存正文 / 细纲（覆盖前自动快照） |
| GET | `/api/novels/{id}/chapters/{n}/versions` | 历史版本列表 |
| POST | `/api/novels/{id}/versions/{vid}/restore` | 回滚到某个版本 |
| GET | `/api/genes/library?kind=&genre=&q=` | 基因库列表（kind=genre/hook/persona/style） |
| POST | `/api/genes` · PATCH/DELETE `/api/genes/{id}` | 基因增改删 |
| POST | `/api/genes/{id}/apply?novel_id=` | 把基因套用进某本书的设定 |
| GET | `/api/sentences?genre=&q=&unused=` | 金句库列表 + 统计 |
| POST | `/api/sentences` · `/api/sentences/{id}/use?chapter=` | 新增金句 / 标记已用章节 |
| POST | `/api/analyze?save=true` | 拆基因分析，`save=true` 时自动入库 |
| POST | `/api/novels/{id}/fork?num=&count=` | 推演该章几条互斥走向（不改正文） |
| GET | `/api/novels/{id}/branches?num=` | 已推演走向列表 |
| POST | `/api/novels/{id}/branches/{bid}/adopt?num=` | 采用某条走向，写入本章细纲 |
| GET | `/api/guard/{id}/{n}` · `/post` | 写前检查清单 / 写后体检（AI 味、断章、大纲词、真相泄露） |
| POST | `/api/deslop/scan` · GET `/api/deslop/book/{id}` | 单段 / 整本的 AI 味扫描 |
| POST | `/api/ideas` | 一句话卖点 → 开篇切入点 |
| POST | `/api/novels/{id}/chapters/{n}/finalize` | 定稿归档 |
| POST | `/api/novels/{id}/review` | 一致性审校 |
| POST | `/api/decompose` | 拆书 |
| POST | `/api/novels/{id}/import` | TXT 切章导入 |
| GET | `/api/novels/{id}/export?fmt=txt\|md\|epub` | 导出 |

旧版 `/api/generate/story` 与 `/api/generate/chapter` 仍然可用（不落库），建议迁移到项目化接口。

## 目录结构

```
zhilinainovel/
├── src/
│   ├── config.py            全局配置（环境变量）
│   ├── core/                业务内核，与界面无关
│   │   ├── llm.py           统一模型调用：重试、流式 think 过滤、JSON 容错
│   │   ├── context.py       上下文编排与预算裁剪（长篇记忆的核心）
│   │   └── assets.py        故事资产读取与预算化注入（v0.11）
│   │   ├── prompts.py       全部 prompt 模板与输出契约
│   │   ├── pipeline.py      设定→细纲→正文→定稿→审校 流水线
│   │   ├── export.py        TXT / Markdown / EPUB
│   │   └── genres.py        题材基因库
│   ├── database/
│   │   ├── models.py        Novel / Chapter / ChapterVersion / Character / Foreshadow / StoryState
│   │   ├── models_ext.py     9 张故事资产扩展表 ORM（v0.11）
│   │   └── extend_schema.py 自动补表/补列迁移（v0.11）
│   │   ├── repo.py          数据访问层（版本快照、检索、看板聚合）
│   │   └── session.py       引擎与会话
│   ├── ui/                  界面层
│   │   ├── theme.py         主题变量与全局 CSS
│   │   ├── components.py    页头 / 指标卡 / 空状态 / 待办条 / 字数柱状图
│   │   └── pages/           十三个页面，各自暴露 render(novel)
│   ├── api/
│   │   ├── main.py          应用入口、统一错误处理
│   │   ├── schemas.py       请求响应模型
│   │   └── routes/          novels / chapters / tools / tasks / assets
│   ├── normalize_imported.py 导入资产归一化（幂等，v0.11）
│   ├── mumu_import.py      外部资产 JSON 导入工具
│   ├── crawler/importer.py  TXT 切章导入
│   └── analyzer/gene.py     基因分析
├── web_app.py               应用外壳：侧边导航 + 项目切换 + 页面分发
├── ruff.toml                CI lint 规则（只拦致命错误）
├── .streamlit/config.toml   Streamlit 主题（与 theme.py 配套）
├── tests/selftest.py        离线自检（不需要 API Key）
└── docker/  nginx/          Docker 与认证网关
```

## 配置

全部通过环境变量，见 `.env.example`。几个关键项：

| 变量 | 默认 | 说明 |
|---|---|---|
| `MODEL` | `MiniMax-M2.7` | M 系列为推理模型，需靠 `REASONING_HEADROOM` 给思考过程留额度 |
| `REASONING_HEADROOM` | `14000` | 思考 token 预留；调小会导致正文被截断为空 |
| `MAX_OUTPUT_TOKENS` | `16000` | 单次输出上限 |
| `CTX_*` | 见示例 | 各上下文区块的字符预算，长篇写歪了先调这里 |
| `DATABASE_URL` | `sqlite:///./data/...` | 容器内用 `sqlite:////app/data/zhilinainovel.db` |

> 换模型前先跑 `python tests/selftest.py`（离线），再实测一章，确认新模型能稳定返回合法 JSON。

## 自检

```bash
python tests/selftest.py
```

覆盖 148 项：think 流式过滤（含标签跨块切分）、TXT 切章、数据库 CRUD、完整创作流水线（假模型驱动）、
上下文装配与预算、到期伏笔注入、版本快照与回滚、全文检索、看板聚合、三种导出格式、
基因库/金句库的增删改查与套用、风格指纹清洗、情绪采样点清洗、全部 HTTP 接口与错误码，cron 解析与任务执行链路、备份轮转与完整性校验，以及**十三个页面的无头渲染**（共 318 项）。
**不联网、不需要 API Key。**

## 设计与复盘文档

除本 README 与 [CHANGELOG](CHANGELOG.md) 外，`docs/` 收录了完整的决策过程：

| 文档 | 内容 |
|---|---|
| [模块设计 · 对照原构想](docs/模块设计-对照原构想.md) | 从 v0.2 构想到 v0.10 的 4 层架构差距对照、12 模块目标结构、缺失模块设计 |
| [v0.11 故事资产融合复盘](docs/v0.11-故事资产融合复盘.md) | 数据体检查出的 6 个根因、归一化与上下文融合方案、CI 修复、验证结果 |
| [资产迁移与字段映射](docs/资产迁移与字段映射.md) | 外部资产 → 本项目 26 张表的映射、状态枚举与章号归一化、已知边界 |

## 与同类项目的取舍

参考了 [AI_NovelGenerator](https://github.com/YILING0013/AI_NovelGenerator)（设定→目录→草稿→定稿四步）、
[InkOS](https://github.com/Narcooo/inkos)（多 Agent + 规范状态 + 可重建索引）、
[Novel Writer](https://github.com/Pauldest/novel-writer)（Director / Writer / Reviewer / Archivist）的设计。

差异在于本项目的运行目标是**低配 NAS（ARM + 4G 内存）**，所以：

- 不引入 ChromaDB / ONNX 向量检索，用 SQLite + 结构化记忆 + 预算裁剪，零额外服务；
- 不拆多 Agent，用一个模型分阶段调用（规划 / 写作 / 提取 / 审校各一套 prompt），token 成本可控；
- 事实源是章节正文，摘要与状态都是可重算的投影，删了能重建；
- 前端不引入 React 前端工程，用 Streamlit + 一套 CSS 主题，改一行样式不用重新打包。

**不做什么**：不抓取起点 / 番茄等站点。排行榜爬虫需要长期对抗反爬且合规风险高，
本项目的替代方案是"TXT 导入 + 拆书"——只处理你拥有或已获授权的文本。

## Roadmap

- [ ] 卷 / 部结构（长篇超过 100 章时的分组管理）
- [ ] 剧情线视图（多条支线的时间轴对照）
- [ ] 全书导出为 Word / PDF
- [ ] 多模型路由（快速模型写对话，强模型写高潮）
- [ ] 写作统计（连续写作天数、日更字数目标）

## License

MIT
