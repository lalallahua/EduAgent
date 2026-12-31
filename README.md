# EduAgent · 多智能体自适应教学系统

EduAgent 面向自主学习者。输入学习目标或上传资料后，系统会生成分章课程。学习者可以随时打断讲解、追问资料出处、和 AI 同学讨论，或退出课堂后从上次的位置继续。

**课堂会根据学习者的表现调整下一步。** 同一句“这个地方怎么理解？”，第一次学习时可能由教师解释概念。如果上次答题暴露了尚未解决的误解，助教可以结合错题给出提示。学习者随后通过新题独立作答，系统分开记录提示后的修正与独立完成的结果。

[快速开始](#快速开始) · [课堂录像](docs/media/EduAgent-demo.mp4) · [技术架构](docs/技术架构与取舍.md) · [评测与复现](#评测与复现) · [开发手册](docs/开发与运行手册.md)

## 从一个学习目标开始

以「理解图像缩放为什么会变模糊」为例，可以这样使用 EduAgent。

| 学习过程 | 学习者可以做什么 | 系统如何响应 |
| --- | --- | --- |
| 制定课程 | 上传讲义，说明已有基础和学习目标 | 规划章节与知识点，生成课件、讲稿和练习。首章就绪后可以先开始学习 |
| 进入课堂 | 暂停讲解，问“为什么这里要取四个相邻像素？” | 结合当前页面、已授权资料与历史提问作答，必要时通过分步白板解释 |
| 参与讨论 | 比较两种插值方法，质疑某个结论 | 教师、助教或 AI 同学可以补充例子、提出反例，也可以停下来等待学习者判断 |
| 检查理解 | 先预测结果，再回答一道换过数据的题 | 区分初次作答、提示后修正和独立复答，更新知识点掌握度 |
| 回来复习 | 从历史错题或另一门相关课程继续 | 恢复学习位置，召回相关学习记录，通过变式题、迁移题和延迟复测检查理解 |

[课件示例](artifacts/interface/classW.png) · [资料引用](artifacts/interface/qa5.png) · [跨课程知识图谱](artifacts/interface/graph5.png) · [自主学习流程](docs/自主学习实测.md)

## 课堂实录

[![EduAgent 课堂实录，教师讲解、同伴讨论与实践反馈](docs/media/cover.png)](docs/media/EduAgent-demo.mp4)

[下载视频](https://github.com/lalallahua/EduAgent/raw/refs/heads/main/docs/media/EduAgent-demo.mp4) · [离线分章播放器](docs/media/index.html) · 1 分 7 秒 · 无声中文字幕

这段录像选取一节编程课，展示讲解结束后同学主动举手、不同观点的讨论，以及学习者根据反馈修正方案的过程。录像来自隔离测试课堂，讲解已加速，同伴发言取自已保存的课堂会话。离线播放时，下载整个 [docs/media](docs/media/) 目录后打开 `index.html`。

## 教学决策如何工作

在「沉浸课堂」中，讲解结束、连续错答、实验预测错误和项目测试失败都可以触发教学决策。学习者可以跳过当前互动，或选择「先询问我」「专注听课」调整主动介入的方式。

```mermaid
flowchart TD
    A[学习目标与资料] --> B[课程大纲与分章内容]
    B --> C[课堂事件或学习者提问]
    C --> D{Director 选择下一步}
    M[长期记忆与知识状态] --> D
    D -->|委派| E[教师、助教、同学或项目导师]
    E -->|返回发言与结果| D
    D -->|操作课堂| F[课件、白板、实验或测验]
    D -->|结束本轮| G[等待学习者操作]
    F --> G
    G -->|提问| C
    G -->|作答与实践| H[记录证据并安排复习]
    H --> M
```

| 模块 | 实现 | 代码 |
| --- | --- | --- |
| 课程生成与编辑 | 课程结构、讲稿、互动节点和测验按版本保存，支持局部修改、按章生成和中断续作 | [生成图](services/generation_service/app/graph.py) · [课程编辑](services/generation_service/app/author.py) |
| 多智能体协作 | 8 项职责复用 4 个发言身份。Director 在每次委派后根据返回内容重新选择角色、工具或结束本轮 | [课堂事件](services/agent_service/app/initiatives.py) · [委派](services/agent_service/app/delegation.py) · [决策图](services/agent_service/app/graph.py) |
| 记忆与个性化 | 将近期对话、角色上下文与跨课学习记忆分开管理，结合答题记录和未解决错误选择教学策略 | [上下文](services/agent_service/app/context.py) · [长期记忆](services/learner_service/app/memory.py) · [学习状态](services/learner_service/app/learning.py) |
| 多模态课堂与实践 | 用音频进度同步课件高亮和白板步骤。交互实验由服务端核对预测，编程项目在隔离容器中按里程碑验收 | [媒体时钟](apps/web/src/app/learn/timeline.ts) · [实验](services/generation_service/app/experiments.py) · [项目工作台](services/learner_service/app/workspace.py) |
| 运行控制 | 工具按角色和场景授权，决策与委派保存检查点。单轮上限为 5 次角色发言、18 个图节点、220 秒 | [Harness](services/harness_runtime/app/runtime.py) · [工具权限](services/harness_runtime/app/tools.py) · [执行沙箱](services/harness_runtime/app/sandbox.py) |

前端使用 Next.js 和 TypeScript，后端使用 FastAPI 和 LangGraph。PostgreSQL 与 pgvector 保存业务数据和向量，Redis 与 ARQ 处理异步任务，MinIO 存储资料。

## 评测与复现

| 问题 | 已记录的结果 | 证据 |
| --- | --- | --- |
| 历史错题会改变教学决策吗？ | 同一请求在保留未解决错误时由助教诊断，只使用对话历史时由教师直接解释 | [决策回放](artifacts/teaching/replay.json) · [自适应教学验证](docs/自适应教学与验证.md) |
| 无人提问时课堂能主动组织讨论吗？ | 一次浏览器验收中，讲解结束触发两条角色发言和一次场景切换，刷新后未重复触发 | [浏览器记录](artifacts/pulse/live.json) · [主动课堂验收](docs/主动课堂与体验验收.md) |
| 长对话压缩后还能保留关键事实吗？ | 80 条合成消息在短场景中由 4,532 缩至 731 tokens，保留早期错误和最近请求。计数器为 `cl100k_base` | [上下文测试](artifacts/rise/context.json) |
| 多角色协作需要等待多久？ | 同一道争议题中，单教师 6.60 秒、固定双人 9.18 秒、动态协作 35.52 秒、开启主动教学 16.03 秒 | [四组对照](artifacts/pulse/conflict-retest.json) · [评测脚本](eval/orchestration/initiative_bench.py) |

耗时为每组一次图执行的记录，不含浏览器和语音合成，不能代表稳定延迟。系统支持独立复答、迁移应用和至少间隔 24 小时的延迟复测。现有脚本回放和[自动化测试](artifacts/pulse/tests.log)用于验证系统行为，尚无充分的真人学习数据证明教学收益。

## 快速开始

运行完整系统需要 Linux 或 WSL、Node.js 22、pnpm 10、Python 3.11、uv、Docker Compose、tmux 和 systemd 用户会话。

1. 在项目根目录执行 `cp -n .env.example .env`，参考 [配置示例](.env.example) 填写数据库、对话模型、向量模型及语音服务配置。课堂规划需要支持工具调用的模型。
2. 安装依赖，准备可执行项目的沙箱镜像，再启动服务。

```bash
pnpm install --frozen-lockfile
uv sync
docker pull node:22-alpine
bash scripts/start_local.sh
```

3. 打开 [EduAgent](http://127.0.0.1:3000/)，登录后选择「自主学习」，输入目标或上传资料。需要编辑大纲、课件和讲稿时，进入「创建课程」。

[开发与运行手册](docs/开发与运行手册.md) · [技术架构与取舍](docs/技术架构与取舍.md) · [工程化清单与实测](docs/工程化清单与实测.md)
