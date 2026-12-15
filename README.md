<p align="center">
  <img src="./docs/images/logo.png" alt="NovelStudio Logo" width="240" />
</p>

<h1 align="center">AI Novel Studio</h1>

<p align="center">
  多 Agent 协作的长篇小说创作系统与可视化工作台
</p>

它并非「一句话生成一篇小说」，而是围绕 **结构化时态设定记忆（Temporal Canon）** 与 **确定性状态机 + 上下文隔离的多 Agent 协作** 构建的完整长篇生产流水线：支持从零策划、残稿/提纲续写接管、逐章「规划 → 写稿 → 审校 → 回灌」、改设定跨章连锁修复（Impact Sweep），以及多部连载（续作 / 前传 / 单元剧）的跨部视角隔离。

- **3 分钟 1080p 实机教程视频**：[docs/demo/AI_Novel_Studio_Tutorial.mp4](./docs/demo/AI_Novel_Studio_Tutorial.mp4)（外挂字幕：[AI_Novel_Studio_Tutorial.srt](./docs/demo/AI_Novel_Studio_Tutorial.srt)）
- **开箱即用**：前端默认运行在「离线演示模式」，内置完整示范书（《逐霜》30 章数据与《夜雨悬灯录》残稿续写），无需后端与 API Key 即可体验完整工作流；配置大模型后可一键切换至 **Live 模式** 读写本地 SQLite 书库。

![AI Novel Studio 审校与行内 Diff 工作台](./docs/images/01-overview-review-diff.png)

---

## 核心特性

### 1. 结构化时态记忆（Temporal Canon）
- **增量驱动的时态事实表**：只有定稿章节进入 Canon；每章抽取的结构化增量（`deltas`）强制校验原文引句，再按故事时间序号 `seq` 重放生成时态事实（`facts`），可回溯任意章节节点的状态快照。
- **封闭槽位 + 实体注册表**：追踪人物的 8 类核心槽位（境界、位置、伤势、持有物、已知信息、目标、关系、生死）及别名归一化，同时管理伏笔的埋设 / 推进 / 回收与超期催办。
- **按章时间轴回放**：在 `Knowledge 设定库` 中拖动故事时间轴滑块，直观查看任意章节末的世界状态与跨章演化证据链。

### 2. 确定性状态机 + 隔离式多 Agent 协作
- **可恢复状态机**：主流程由落盘到 SQLite（WAL 模式）的状态机驱动，每步幂等、断点可续：
  ```text
  IDEA → AWAIT_BIBLE → OUTLINE → AWAIT_OUTLINE
    → [ CH_PLAN → AWAIT_PLAN → DRAFT → CHECK ⇄ REVISE → FINALIZE → EXTRACT → AWAIT_CANON → NEXT ]
    → BOOK_DONE ──(新开续作/前传/单元剧)──▶ OUTLINE

  残稿 / 提纲导入 → AWAIT_ONBOARD ──▶ 直接接续第 K+1 章写作
  ```
- **Worker 上下文隔离**：Architect（策划/细纲）、Writer（写稿/段落 Patch）、四路检测器、Editor（分诊/修改方案）、Router（自然语言副驾）各自分离执行，依赖代码按 token 预算拼装的 `Context Pack` 和只读工具（`lookup_entity`、`search_canon` 等）获取前文事实。

### 3. 四步单章工作台与人机协作 / 自动值守热切换
- **单章闭环**：主画布与顶栏胶囊条联动，依次推进 **第 1 步 规划（BeatSheet 细纲可视化编辑 & 批注重拟） → 第 2 步 写稿（AI 执笔 / 原地精修 / `@` 设定引用） → 第 3 步 审校（分句级行内 Diff + 冲突证据双向定位） → 第 4 步 回灌（CanonDiff 勾选入库 + 误报反馈）**。
- **审批策略热切换**：支持在顶栏随时切换 **人机协作（把控）** 与 **自动值守（自动）**，并在后台推进时随时 **暂停 / 继续**；所有人工与自动放行均记录 **审批留痕**，自动定稿章节支持 **事后补审**。

### 4. 三合一立项与残稿续写接管
- 支持 **导入未完残稿续写**（上传 `.txt`/`.md`、粘贴正文或指定本地目录，自动识别分章、反推设定集、蒸馏文风并进入 `AWAIT_ONBOARD` 审阅台）、**导入提纲重构思开书**、**一句话灵感开新书**。
- 超过 30 章的长篇残稿采用冷热分层抽取并支持断点续跑；导入的前 K 章自动锁定为只读定稿。

### 5. 一致性检测、自然语言副驾与改设定连锁修复
- **四路检测流水线**：代码规则校验 + LLM 约束扫描 + 动机/知情越界检查 + 细纲覆盖度检查，外加文风硬指标 Lint；Editor 分诊去重后执行段落级 Patch，收敛后交人拍板或定稿。
- **Router 副驾 & Impact Sweep**：通过自然语言查设定、改设定、重写段落或调大纲；改动类指令先预览确认，修改设定后自动重放并扫描后续已定稿章节，生成跨章影响报告并支持单向连锁修复。

### 6. 多部连载（Series / Book / Volume）与防剧透隔离
- 统一层级抽象支持单本、多卷、多部连载、前传与单元剧（`sequential` / `episodic`）。
- 可见性规则统一收敛在 `novelstudio/scope.py`：前传写作对时间线更晚的部不可见，但检测器会自动施加后作开头的单调终点约束（如生死、境界）；未显式引入（`cast_import`）的别部配角不会进入上下文，并在跨部文本进入模型前经 `Canon.scrub` 脱敏。
- 上下文采用 **章摘要 → 卷摘要 → 部摘要** 分层压缩，防止长篇多部连载上下文膨胀。

### 7. 文风工坊与动态风格 RAG
- 跨书共享的全局文风资产库（`_style_library/styles.db`），支持三条蒸馏通道：知名作家预设/动态蒸馏、本地 `.txt`/`.md`/`.epub` 语料脱敏与 Embedding 向量动态召回、公开网页试读参考。

---

## 界面一览

| 三合一立项与残稿/提纲导入 | 续写接管审阅台（`AWAIT_ONBOARD`） |
| :---: | :---: |
| ![立项与导入向导](./docs/images/07-project-launcher-modal.png) | ![续写接管总审阅台](./docs/images/08-onboard-takeover-hub.png) |

| 第 1 步：可视化细纲规划台 | 时态 `Knowledge 设定库` 与时间轴滑块 |
| :---: | :---: |
| ![细纲规划工作台](./docs/images/09-stage1-plan-workbench.png) | ![时态设定库](./docs/images/05-knowledge-temporal-slider.png) |

| 副驾对话与改设定跨章影响报告 | 多部连载管理（前传 / 续作 / 单元剧） |
| :---: | :---: |
| ![改设定影响报告与副驾](./docs/images/06-director-impact-copilot.png) | ![多部连载管理](./docs/images/16-series-view.png) |

| 审批留痕与自动定稿事后补审 | 写作模式热切换与暂停控制 |
| :---: | :---: |
| ![审批留痕与事后补审](./docs/images/12-approval-trail-post-review.png) | ![写作模式切换与暂停](./docs/images/13-mode-switch-pause.png) |

---

## 系统架构

```text
Next.js 工作台 (web/) ── HTTP / SSE ──▶ FastAPI 服务 (novelstudio/api.py)
                                               │
                                               ▼
                                 持久化确定性状态机 (machine.py)
                                 ├── Architect  (设定集 / 粗纲 / 滚动细纲 / 改纲)
                                 ├── Writer     (Context Pack 组装 / 写稿 / 段落 Patch)
                                 ├── Detector   (规则 / 约束扫描 / 动机 / 细纲覆盖 / 文风 Lint)
                                 ├── Editor     (分诊 / 证据核实 / 修订方案)
                                 ├── Continuity (增量抽取 / 引句校验 / 时态重放 / 分层摘要)
                                 ├── Router     (自然语言指令分类 / 预览 / 改设定影响扫描)
                                 └── Scope View (多部可见性过滤 / 前传终点约束 / 文本脱敏)
                                               │
                                               ▼
                                 SQLite 单库 (studio.db, WAL) + 全局文风库 (styles.db)
```

---

## 快速开始

### 方式一：离线演示模式（零后端依赖，推荐先体验）

需要 `Node.js 20+`：

```bash
cd web
npm install
npm run dev
```

浏览器打开 [http://localhost:3000](http://localhost:3000) 即可体验内置示范书的完整工作流。

### 方式二：Live 模式（连接本地书架与真实大模型）

需要 `Python 3.11+` 与 `Node.js 20+`。

1. **安装 Python 后端依赖**（在项目根目录执行）：

   ```bash
   pip install -e ".[dev]"
   # 如需运行 eval/ 下的评测脚本，可附加 eval 依赖：
   # pip install -e ".[dev,eval]"
   ```

2. **配置环境变量**：

   复制 `.env.example` 为 `.env` 并填入你的 OpenAI 兼容模型配置（如 DeepSeek、Qwen、vLLM 等）：

   ```bash
   cp .env.example .env
   ```

3. **启动后端服务**（内置异步推进器，无需另开 `worker` 进程）：

   ```bash
   # 指定多书架根目录（未设置时默认使用当前目录下的 novels/）
   # Linux / macOS:
   export NS_ROOT=./novels
   # Windows PowerShell:
   # $env:NS_ROOT = "./novels"

   uvicorn novelstudio.api:app --port 8765
   ```

   > 若未配置 `LLM_API_KEY`，后端会回退到内置占位模型（`FakeLLM`），可用于联调流程。

4. **启动前端并切到 Live**：

   在 `web/` 目录运行 `npm run dev`，打开页面后点击顶栏右侧的连接开关切至 **`Live`** 即可管理、新建与续写本地书架中的小说。

---

## CLI 命令行用法

不开 Web 界面也可以直接通过命令行运行全流程：

```bash
# 一句话开新书
python -m novelstudio --home ./novels/demo start "一句话核心灵感"

# 导入未完残稿续写或导入提纲开书
python -m novelstudio --home ./novels/cont import --manuscript ./draft.txt --chapters 50
python -m novelstudio --home ./novels/re   import --outline ./outline.md --prompt "冷硬悬疑风"

# 启动常驻推进器（停在审批点时输出审阅单）
python -m novelstudio --home ./novels/demo worker

# 终端交互审批当前审批点（设定集 / 粗纲 / 接管 / 细纲 / 审校 / 回灌）
python -m novelstudio --home ./novels/demo review

# 查看或切换写作模式（collab 人机协作 / autopilot 自动值守 / batch 批处理）
python -m novelstudio --home ./novels/demo mode collab

# 自然语言副驾查询或指令
python -m novelstudio --home ./novels/demo say "查询主角在第5章末的状态"

# 多部连载：上一部写完后处理线索并新开一部（支持 --before 写前传 / --episodic 单元剧）
python -m novelstudio --home ./novels/demo thread promote <thread_id>
python -m novelstudio --home ./novels/demo book new "第二部" -n 30 --brief "主角入京"

# 导出成书（支持 .md / .txt，可加 --split 按章拆分）
python -m novelstudio --home ./novels/demo export -f md
```

---

## 环境变量参考

| 变量名 | 必填 | 说明 |
| :--- | :---: | :--- |
| `LLM_BASE_URL` | 是 | OpenAI 兼容的 Chat Completions 接口地址（如 `https://api.deepseek.com/v1`） |
| `LLM_API_KEY` | 是 | 模型 API 密钥 |
| `LLM_MODEL_ID` | 是 | 模型名称（如 `deepseek-chat`） |
| `EMBED_BASE_URL` / `EMBED_API_KEY` / `EMBED_MODEL_ID` | 否 | OpenAI 兼容 `/embeddings` 服务，供文风工坊本地语料动态 RAG 使用 |
| `SEARCH_PROVIDER` / `SEARCH_API_KEY` | 否 | 联网搜索服务（支持 `tavily` 或 `bocha`），供文风工坊联网通道使用 |
| `NS_ROOT` | 否 | 多书架根目录（每个子目录为一部独立小说的 `studio.db`） |
| `NS_HOME` | 否 | 单本书目录路径 |
| `NS_BUDGET_CHARS` | 否 | 单次运行字符预算上限 |
| `NEXT_PUBLIC_STUDIO_API_URL` | 否 | 前端访问后端的地址（默认 `http://127.0.0.1:8765`） |

---

## 目录结构

```text
NovelStudio/
├── novelstudio/          # Python 后端：状态机、时态 Canon、多 Agent、FastAPI、CLI
│   ├── kernel/           # 轻量 Agent 内核（session / tool loop / compaction / LLM 适配）
│   ├── api.py            # FastAPI HTTP + SSE 服务与内置异步推进器
│   ├── machine.py        # 确定性状态机与审批点流转
│   ├── canon.py          # 增量抽取落库、时态事实重放与文本脱敏
│   ├── scope.py          # 多部连载可见性视图（防剧透 / 防串戏）
│   ├── hierarchy.py      # Series / Book / Volume / Chapter 层级与故事序号 seq
│   ├── gates.py          # 审批点策略表与留痕
│   ├── context.py        # 带预算的 Context Pack 与分层摘要
│   ├── detect.py         # 四路一致性检测器与前传终点约束
│   ├── editor.py         # 问题分诊与修改方案
│   ├── writer.py         # 正文生成与段落级 Patch
│   ├── architect.py      # 设定集 / 粗纲 / 滚动细纲规划
│   ├── impact.py         # 改设定影响扫描与单向连锁修复
│   ├── router.py         # 自然语言指令路由（副驾）
│   ├── ingest.py         # 残稿与提纲导入、冷热分层抽取
│   └── style*.py         # 文风蒸馏、文风资产库与动态风格 RAG
├── web/                  # Next.js 16 + React 19 + Tailwind CSS + Zustand 可视化工作台
├── tests/                # 单元测试（覆盖状态机、时态重放、隔离护栏、审批流、API 等）
├── eval/                 # 评测框架（矛盾植入评测、Inspect AI 任务、跨部隔离评测）
├── docs/                 # 演示视频、字幕与界面截图
├── pyproject.toml        # Python 项目与依赖声明
└── .env.example          # 环境变量配置模板
```

---

## 测试与评测

```bash
# 运行全部单元测试
pytest

# 运行跨部隔离输入侧暴露评测
python -m eval.series_iso --home ./tmp_series_eval

# 运行矛盾植入评测（需配置真实模型与目标书库）
python -m eval.run --book ./novels/demo --work ./tmp_eval --n 30 --systems ours full_context chunk_rag
```
