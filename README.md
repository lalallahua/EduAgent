# EduAgent · 多智能体自适应教学系统

学生写下 `return { sum: numbers.length }`，把数组的长度当成了总和。课堂该直接给出答案，还是先让他看看 `[4, -2, 7]` 为什么会返回 3？

EduAgent 把一个学习目标或一份资料转成可交互的课程。教师、助教和 AI 同学可以围绕同一个问题展开讨论，学生在实验中预测结果、在项目里运行代码，再通过独立复测检查自己是否掌握。

[![观看 1 分 7 秒课堂演示，从 AI 同学举手到代码验收](docs/media/cover.png)](docs/media/EduAgent-demo.mp4)

**[▶ 播放 MP4](docs/media/EduAgent-demo.mp4)**　·　[离线分章播放器](docs/media/index.html)　·　[现场演示步骤](docs/主动课堂与体验验收.md#现场演示)　·　[开发与运行手册](docs/开发与运行手册.md)

> **面试时可以直接双击 `docs/media/index.html`**，无需启动服务、登录或联网。在 GitHub 上点击封面进入视频文件页，可用 Download raw file 下载 MP4。分章播放器需将整个 `docs/media` 目录保存到本地。视频为隔离测试课堂的分段录屏，配有中文字幕，无音轨。讲解做了加速，00:19 的同伴讨论来自已保存的真实课堂会话。

## 一分钟看懂课堂

| 时间 | 画面 | 值得观察的细节 |
| --- | --- | --- |
| 00:00 | 教师讲解数组求和 | 讲稿与课件高亮同步。讲解结束时出现可跳过的举手提示，学生没有输入辩论指令。 |
| 00:19 | 两位 AI 同学讨论初始值 | 从 0 开始与从首项开始，对空数组会有什么不同？切到实验后，右侧仍能看到刚才的观点。 |
| 00:28 | 预测下一步 | 累加器当前为 22，下一项是 9。学生输入 31，验证通过后进入测验。 |
| 00:34 | 提交项目方案和代码 | 故意用数组长度求和。**00:41** 查看失败用例，含负数的数组实际返回 3，期望值为 9。 |
| 00:48 | 修改后重新运行 | 改成从 0 开始逐项累加。**00:58** 查看最终报告，两个里程碑完成，4 项测试通过，包含空数组和单元素数组。 |

## 课堂如何决定下一步

在「沉浸课堂」中，讲解结束、连续错答、实验预测错误和项目测试失败都可以触发决策。学生可以跳过举手提示，也可以切到「专注听课」关闭主动介入。

```mermaid
flowchart LR
    A[课堂事件或学生提问] --> B[读取场景、学习记忆与工具权限]
    B --> C{Director 决策}
    C -->|委派| D[教师 / 助教 / 同学 / 项目导师]
    D -->|带回本次发言| C
    C -->|操作课堂| E[板书 / 切页 / 实验 / 测验]
    C -->|结束| F[等待学生操作]
    E --> F
    F -->|作答或提交代码| G[记录结果与知识状态]
    G -->|下一次学习| B
```

**实现栈**　Next.js / TypeScript · FastAPI · LangGraph · PostgreSQL / pgvector · Redis / ARQ · Docker

| 工程问题 | 设计与取舍 | 代码入口 |
| --- | --- | --- |
| 谁来讲，什么时候停？ | 8 个可委派职责共用 4 个发言身份。每次委派后重新决策，可追问、补充反例或把发言权交给学生。 | [事件判断](services/agent_service/app/initiatives.py) · [角色注册](services/agent_service/app/delegation.py) · [决策图](services/agent_service/app/graph.py) |
| 如何控制长任务？ | 每次决策和委派保存检查点，工具执行前检查权限与预算。单轮最多 5 次角色发言、18 个图节点、220 秒，异常后可从检查点恢复。 | [Harness](services/harness_runtime/app/runtime.py) · [工具权限](services/harness_runtime/app/tools.py) |
| 课件怎样变成实验？ | 生成课程时规划讨论点、演示与检查点。前端用音频时间同步高亮和白板，服务端校验实验状态与预测。当前支持 4 类算法和 5 类参数曲线。 | [课程生成](services/generation_service/app/graph.py) · [媒体时钟](apps/web/src/app/learn/timeline.ts) · [实验引擎](services/generation_service/app/experiments.py) |
| 项目怎样验收？ | 分里程碑保存方案、代码和测试结果。JavaScript 在断网且限制内存和 CPU 的 Docker 容器中运行，失败用例可供助教定位问题。 | [项目工作台](services/learner_service/app/workspace.py) · [执行沙箱](services/harness_runtime/app/sandbox.py) |
| 如何判断学生是否学会？ | 压缩对话上下文，召回历史错误。区分提示后修正、独立复答、迁移应用与至少间隔 24 小时的延迟复测。 | [上下文](services/agent_service/app/context.py) · [长期记忆](services/learner_service/app/memory.py) · [复测](services/learner_service/app/study.py) |

## 实测与边界

**多角色讨论值得额外等待吗？** 在同一道数组初始值争议题上，动态组依次调用两位同学、助教和教师板书，主动组在两人发言后把问题交回学生。两种课堂采取了不同的结束时机。

| 争议题复测 | 单教师 | 固定双人 | 动态协作 | 开启主动教学 |
| --- | ---: | ---: | ---: | ---: |
| 图执行耗时 | 6.60 秒 | 9.18 秒 | 35.52 秒 | 16.03 秒 |

每组仅运行一次，耗时不含浏览器和语音合成。固定组对 JavaScript 空数组行为的解释仍不够严谨。这组结果说明了协作的时间成本，无法据此推断稳定延迟或真人学习收益。[评测脚本](eval/orchestration/initiative_bench.py) · [原始结果](artifacts/pulse/conflict-retest.json) · [失败案例与改进](docs/主动课堂与体验验收.md#量化结果与失败样例)

- **主动介入**　[浏览器记录](artifacts/pulse/live.json) 显示一次主动事件带来两条角色发言和一次场景切换，刷新后未重复触发。
- **上下文压缩**　[80 条合成消息](artifacts/rise/context.json) 在短场景中由 4,532 缩至 731 tokens，保留早期错误与最近请求。使用 `cl100k_base` 计数，实际模型账单另计。
- **回归测试**　[已有测试日志](artifacts/pulse/tests.log) 记录 119 项通过、1 条警告。视频中的 4/4 是本次示例项目的测试结果。

## 本地运行

仅观看演示时，保留 [docs/media](docs/media/) 文件夹中的三个文件即可。运行完整系统需要 Linux 或 WSL、Node.js 22、pnpm 10、Python 3.11、uv、Docker Compose、tmux 和 systemd 用户会话。

1. 在项目根目录执行 `cp -n .env.example .env`，参考 [配置示例](.env.example) 填写数据库、对话模型、向量模型及语音服务配置。课堂规划需要支持工具调用的模型。
2. 安装依赖，准备 JavaScript 沙箱默认镜像，再启动服务。

```bash
pnpm install --frozen-lockfile
uv sync
docker pull node:22-alpine
bash scripts/start_local.sh
```

3. 打开 [本地课堂](http://127.0.0.1:3000/)，登录后进入「自主学习」，开启互动讲解。可用以下主题生成一门演示课。

> 用 JavaScript 遍历 [4, -2, 7]，比较数组长度和累加值，解释空数组的初始值。安排累加器预测实验，再设计一个需要通过边界测试的编程项目。

现场演示建议提前生成课程，用新会话播放有互动标记的讲解页。同一会话已触发的讨论节点不会因刷新再次举手。角色顺序和发言次数由当次决策决定。

[详细运行与扩展说明](docs/开发与运行手册.md) · [自适应教学与面试实证](docs/自适应教学与面试实证.md) · [工程化清单与实测](docs/工程化清单与实测.md) · [技术架构与取舍](docs/技术架构与取舍.md)
