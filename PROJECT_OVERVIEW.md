# SWE Agent Trajectory Evaluator

## 1. 项目背景

随着大语言模型从单轮问答逐步走向工具调用、多步规划和自主执行，软件工程 Agent 成为 Agentic AI 中最具代表性的应用方向之一。以 OpenHands、Aider、SWE-agent 等项目为代表，当前开源社区已经出现了多种能够阅读代码、调用终端、修改文件并运行测试的 AI 编程系统。

然而，现有软件工程 Agent 的能力评估仍存在几个明显问题：

- 只关注最终是否修复成功，缺少对中间执行过程的结构化记录。
- 不同 Agent 的执行方式、工具调用成本、失败模式难以横向比较。
- 缺少可复用的 trajectory 数据，难以支持后续 Agentic RL 训练或 reward modeling。
- 很多项目演示效果较好，但在真实代码仓库、真实测试反馈下的稳定性和成本缺少系统分析。

本项目拟构建一个面向软件工程 Agent 的评测与轨迹分析平台，以 OpenHands 作为主评测对象，并在后续引入 Aider 作为 baseline，对真实代码修复任务进行自动化运行、日志采集、reward 计算和失败归因。

## 2. 项目意义

本项目的核心意义不只是“调用一个代码 Agent 修 bug”，而是搭建一套可分析、可复现、可扩展的软件工程 Agent 评测基础设施。

### 2.1 面向 Agentic RL 的数据基础

Agentic RL 训练依赖完整的交互轨迹，而不是简单的输入输出样本。本项目会记录 Agent 在任务中的完整行为链路：

```text
task -> observation -> action -> tool result -> test feedback -> reward
```

这些 trajectory 数据可用于：

- 分析高成功率轨迹和失败轨迹的差异。
- 构造 test-based reward 和 cost penalty。
- 为后续 SFT、DPO、PPO、GRPO 等训练方法提供数据基础。
- 训练或评估 reward model、failure classifier、verifier 等辅助模块。

### 2.2 面向真实软件工程任务的评估

与普通代码生成 benchmark 不同，软件工程 Agent 需要在真实仓库中完成多步任务：

- 理解 issue 或测试失败信息。
- 搜索相关代码。
- 修改一个或多个文件。
- 运行测试并根据反馈修正。
- 控制修改范围，避免引入回归。

本项目通过自动化任务运行和测试验证，评估 Agent 在真实工程流程中的表现，而不仅仅是评估最终生成代码是否语法正确。

### 2.3 面向面试和工程展示的项目价值

该项目覆盖多个高价值技术点：

- LLM Agent 架构设计。
- OpenHands 等开源 Agent 项目二次开发。
- trajectory logging。
- test-based reward design。
- benchmark runner。
- sandbox / Docker 环境管理。
- 自动化测试与失败归因。
- Agent 成本、效率和稳定性分析。

相比简单的 RAG 或聊天机器人项目，该项目更能体现对 Agentic AI、软件工程自动化和强化学习数据闭环的理解。

## 3. 项目目标

项目目标是实现一个可复现的软件工程 Agent 评测平台，支持对代码修复任务进行自动运行、轨迹记录、结果评估和报告生成。

### 3.1 MVP 目标

第一阶段只聚焦 OpenHands，完成以下能力：

- 定义统一的任务格式 `tasks.json`。
- 支持从指定 Git 仓库和 commit 初始化任务环境。
- 调用 OpenHands 执行代码修复任务。
- 收集执行日志、终端命令、文件修改和测试反馈。
- 运行目标测试命令并判断任务是否成功。
- 根据测试结果和执行成本计算 reward。
- 输出结构化结果文件和 Markdown 报告。

### 3.2 扩展目标

第二阶段引入 Aider 作为 baseline，并增加横向对比：

- 支持 OpenHands 与 Aider 在同一任务集上的运行。
- 比较成功率、耗时、工具调用次数、patch 大小和测试通过率。
- 统计不同 Agent 的失败模式。
- 生成对比分析报告。

### 3.3 长期目标

长期可以扩展为一个轻量级 Agentic RL 数据平台：

- 支持更多 Agent backend，如 SWE-agent、LangGraph-based agent。
- 支持自动构造 failing test 任务。
- 支持 trajectory replay。
- 支持 reward model 打分。
- 支持基于成功轨迹的数据筛选和训练数据导出。
- 支持 Web dashboard 可视化执行过程。

## 4. 核心概念

### 4.1 Task

Task 表示一个待修复的软件工程问题，通常包括：

- 仓库地址。
- 基准 commit。
- 任务说明。
- 测试命令。
- 超时时间。
- 允许修改范围。

示例：

```json
{
  "id": "task_001",
  "repo": "https://github.com/example/project",
  "base_commit": "abc123",
  "instruction": "Fix the failing parser test in tests/test_parser.py.",
  "test_command": "pytest tests/test_parser.py",
  "timeout_sec": 1800
}
```

### 4.2 Trajectory

Trajectory 是 Agent 完成任务过程中的完整交互记录。

每一步可以包含：

- 当前观察信息。
- Agent 选择的动作。
- 调用的工具。
- 工具参数。
- 工具返回结果。
- 文件修改。
- 测试反馈。
- 时间戳。
- token 或费用估计。

示例：

```json
{
  "task_id": "task_001",
  "agent": "openhands",
  "steps": [
    {
      "step": 1,
      "action_type": "shell",
      "command": "pytest tests/test_parser.py",
      "observation": "AssertionError in test_parse_nested_expr",
      "timestamp": "2026-05-21T10:00:00Z"
    },
    {
      "step": 2,
      "action_type": "edit",
      "file": "src/parser.py",
      "summary": "Handle nested parentheses in parse_expr",
      "timestamp": "2026-05-21T10:04:00Z"
    }
  ]
}
```

### 4.3 Reward

Reward 用于衡量任务执行质量。第一版采用规则奖励，重点关注测试结果和执行成本。

基础设计：

```text
final_reward =
  +1.0 if target tests passed
  +0.3 if full tests passed
  -0.1 if changed files > 5
  -0.1 if tool calls > 30
  -0.2 if no tests were run
  -0.5 if new regressions introduced
  -1.0 if timeout
```

后续可以引入 LLM judge 或 reward model，对 patch 合理性、修改最小性、失败原因等进行更细粒度评估。

### 4.4 Failure Type

失败归因用于理解 Agent 为什么没完成任务。

初始分类包括：

- `localization_failed`: 没有找到正确代码位置。
- `wrong_fix`: 找到了相关位置，但修改逻辑错误。
- `test_not_run`: 没有运行关键测试。
- `timeout`: 执行超时。
- `over_editing`: 修改范围过大。
- `regression`: 目标测试可能通过，但引入其他测试失败。
- `environment_error`: 环境安装、依赖或测试配置失败。

## 5. 项目基础架构

项目采用模块化架构，核心流程如下：

```text
                 +------------------+
                 |    tasks.json    |
                 +---------+--------+
                           |
                           v
                 +------------------+
                 |   Task Loader    |
                 +---------+--------+
                           |
                           v
                 +------------------+
                 | Environment Mgr  |
                 | Git / Docker     |
                 +---------+--------+
                           |
                           v
                 +------------------+
                 |  Agent Runner    |
                 | OpenHands/Aider  |
                 +---------+--------+
                           |
                           v
        +------------------+------------------+
        |                                     |
        v                                     v
+---------------+                    +----------------+
| Trajectory    |                    | Test Executor  |
| Logger        |                    | pytest / custom|
+-------+-------+                    +-------+--------+
        |                                    |
        v                                    v
+-----------------------------------------------+
|              Reward Evaluator                 |
+----------------------+------------------------+
                       |
                       v
+-----------------------------------------------+
|              Failure Analyzer                 |
+----------------------+------------------------+
                       |
                       v
+-----------------------------------------------+
|          Report Generator / Dashboard         |
+-----------------------------------------------+
```

## 6. 模块设计

### 6.1 Task Loader

负责读取任务配置并进行基础校验。

职责：

- 读取 `tasks.json` 或 `tasks.yaml`。
- 校验必填字段。
- 生成任务运行目录。
- 标准化测试命令、超时时间和 agent 配置。

### 6.2 Environment Manager

负责为每个任务准备隔离环境。

职责：

- clone 指定 Git 仓库。
- checkout 到指定 base commit。
- 安装依赖或执行 setup command。
- 创建独立运行目录。
- 可选使用 Docker 进行隔离。
- 在任务结束后收集 diff 和日志。

### 6.3 Agent Runner

负责调用具体 Agent 执行任务。

第一阶段支持：

- OpenHands runner。

第二阶段支持：

- Aider runner。

统一接口：

```python
class AgentRunner:
    def run(self, task: Task, workspace: Path) -> AgentRunResult:
        ...
```

输出：

- 原始 agent 日志。
- 运行状态。
- 执行耗时。
- 工具调用记录。
- 文件变更 diff。

### 6.4 Trajectory Logger

负责将 Agent 执行过程转换为结构化轨迹。

职责：

- 解析 agent 日志。
- 提取 shell command、file edit、browser action 等动作。
- 记录每一步 observation 和 tool result。
- 写入 JSONL 文件。

输出示例：

```text
outputs/
  runs/
    task_001/
      trajectory.jsonl
      raw_agent.log
      patch.diff
      test_result.json
```

### 6.5 Test Executor

负责任务执行后的验证。

职责：

- 运行任务指定的测试命令。
- 可选运行全量测试。
- 捕获 stdout、stderr 和 exit code。
- 判断目标测试是否通过。
- 生成测试结果摘要。

### 6.6 Reward Evaluator

负责根据测试结果、执行成本和 patch 特征计算 reward。

输入：

- 任务配置。
- 测试结果。
- trajectory。
- patch diff。
- agent 运行元数据。

输出：

```json
{
  "task_id": "task_001",
  "agent": "openhands",
  "reward": 1.1,
  "target_tests_passed": true,
  "full_tests_passed": true,
  "changed_files": 2,
  "tool_calls": 12,
  "timeout": false
}
```

### 6.7 Failure Analyzer

负责对失败任务进行自动归因。

第一版可以使用规则判断：

- 没有 diff 且测试失败：可能是 localization failed。
- 有 diff 但目标测试失败：可能是 wrong fix。
- 没有测试命令记录：test not run。
- 执行超过 timeout：timeout。
- 修改文件过多：over editing。

后续可以接入 LLM judge 对失败日志和 diff 进行语义分析。

### 6.8 Report Generator

负责生成最终分析报告。

输出内容：

- 总任务数。
- 成功率。
- 平均耗时。
- 平均工具调用数。
- 平均修改文件数。
- reward 分布。
- 失败类型分布。
- OpenHands vs Aider 对比结果。
- 典型成功案例和失败案例。

## 7. 推荐目录结构

```text
swe-agent-trajectory-evaluator/
  README.md
  PROJECT_OVERVIEW.md
  configs/
    agents.yaml
    reward.yaml
  tasks/
    tasks.example.json
  src/
    main.py
    task_loader.py
    environment.py
    runners/
      base.py
      openhands_runner.py
      aider_runner.py
    logging/
      trajectory_logger.py
    evaluation/
      test_executor.py
      reward.py
      failure_analyzer.py
    reporting/
      report_generator.py
  outputs/
    runs/
    reports/
  scripts/
    run_task.py
    run_benchmark.py
  docs/
    architecture.md
    reward_design.md
    experiment_protocol.md
```

## 8. 技术栈

推荐技术栈：

- Python: 主开发语言。
- Docker: 任务环境隔离。
- GitPython 或 subprocess git: 仓库管理和 diff 采集。
- pytest: Python 项目测试执行。
- JSONL / SQLite: trajectory 和 run metadata 存储。
- pandas: 结果统计。
- matplotlib 或 plotly: 结果可视化。
- Streamlit: 快速构建 dashboard。
- OpenHands: 主 Agent backend。
- Aider: baseline Agent backend。

## 9. 数据流

一次任务运行的数据流如下：

```text
1. Task Loader 读取任务定义。
2. Environment Manager clone repo 并 checkout base commit。
3. Agent Runner 将 instruction 交给 OpenHands。
4. OpenHands 在 workspace 中执行命令、读写文件、运行测试。
5. Trajectory Logger 记录执行过程。
6. Test Executor 运行指定测试命令。
7. Environment Manager 采集 git diff。
8. Reward Evaluator 计算最终 reward。
9. Failure Analyzer 判断失败类型。
10. Report Generator 更新结果报告。
```

## 10. 评估指标

基础指标：

- `success_rate`: 任务成功率。
- `avg_runtime`: 平均运行时间。
- `avg_tool_calls`: 平均工具调用次数。
- `avg_changed_files`: 平均修改文件数量。
- `avg_patch_lines`: 平均 patch 行数。
- `target_test_pass_rate`: 目标测试通过率。
- `full_test_pass_rate`: 全量测试通过率。
- `timeout_rate`: 超时率。
- `avg_reward`: 平均 reward。

失败分析指标：

- 定位失败比例。
- 错误修复比例。
- 未运行测试比例。
- 过度修改比例。
- 环境错误比例。
- 回归错误比例。

Agent 对比指标：

- OpenHands vs Aider 成功率。
- OpenHands vs Aider 平均耗时。
- OpenHands vs Aider 平均 patch 大小。
- OpenHands vs Aider 平均 reward。
- OpenHands vs Aider 失败类型分布。

## 11. 项目里程碑

### Milestone 1: 文档与任务格式

- 完成项目简介和基础架构文档。
- 定义 `tasks.json` schema。
- 准备 5-10 个本地可运行 demo 任务。

### Milestone 2: OpenHands-only MVP

- 实现 task loader。
- 实现环境初始化。
- 接入 OpenHands runner。
- 保存原始日志和 patch diff。
- 执行测试并生成结果。

### Milestone 3: Trajectory 与 Reward

- 解析 OpenHands 执行日志。
- 生成 `trajectory.jsonl`。
- 实现规则 reward。
- 实现基础 failure analyzer。

### Milestone 4: 报告生成

- 生成 `report.md` 和 `results.csv`。
- 统计成功率、耗时、工具调用、patch 大小和失败类型。
- 输出典型案例分析。

### Milestone 5: Aider Baseline

- 接入 Aider runner。
- 在同一任务集上运行对照实验。
- 生成 OpenHands vs Aider 对比报告。

### Milestone 6: Dashboard 与扩展

- 使用 Streamlit 构建可视化页面。
- 支持查看每条 trajectory。
- 支持筛选成功/失败任务。
- 支持导出 Agentic RL 训练数据。

## 12. 简历描述示例

```text
SWE Agent Trajectory Evaluator | OpenHands, Aider, Python, Docker, Agentic RL
- 基于 OpenHands 构建软件工程 Agent 评测框架，支持从 GitHub repo/commit 自动初始化任务环境、执行代码修复、运行测试并生成结构化评测结果。
- 设计 trajectory logger，记录 observation、action、tool call、file edit、test feedback、耗时与成本，为后续 Agentic RL 训练提供可复用轨迹数据。
- 实现 test-based reward 与失败类型归因机制，将任务结果分解为定位失败、修改错误、未验证、超时和过度修改等类别。
- 引入 Aider 作为 baseline，在真实 bug 修复任务上对比自主 Agent 与结对编程 Agent 的成功率、平均步数、耗时和 patch 规模。
```

## 13. 风险与挑战

### 13.1 环境可复现性

不同开源仓库依赖复杂，可能出现安装失败、测试不稳定或平台差异。需要优先选择依赖简单、测试快速的小型任务，并逐步引入 Docker 隔离。

### 13.2 日志结构化难度

OpenHands 和 Aider 的原始日志格式可能不完全适合直接解析。第一版可以保存 raw log 与 patch diff，后续再逐步增强结构化解析。

### 13.3 任务难度控制

任务太简单会缺少区分度，任务太难则 Agent 成功率过低。MVP 阶段建议选择小型 bug、单文件或少量文件修改、测试命令明确的任务。

### 13.4 成本控制

Agent 运行可能消耗较多 token 和时间。需要设置 timeout、最大工具调用次数和最大重试次数，并记录成本指标。

## 14. 后续扩展方向

- 接入 SWE-bench Lite 风格任务。
- 增加 trajectory replay 功能。
- 增加基于 LLM judge 的 patch quality 评分。
- 基于成功轨迹生成 SFT 数据。
- 基于失败轨迹训练 failure predictor。
- 支持多 Agent 策略比较。
- 增加 reward model 和 preference data 构造。
- 将结果导出为 Hugging Face Dataset 格式。

