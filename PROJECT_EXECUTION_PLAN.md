# SWE Agent Trajectory Evaluator 执行计划

## 0. 项目定位

本项目的目标不是再实现一个代码生成 Agent，而是实现一个面向软件工程 Agent 的评测、轨迹采集和失败分析框架。它负责把真实代码修复任务标准化，调用 OpenHands / Aider 等 Agent 执行任务，收集执行过程、patch、测试结果和成本信息，并生成可复现的分析报告。

最终应形成一个可以放在简历和 GitHub 上展示的完整工程项目：

- 可运行：用户可以用命令跑通一个或多个 bug-fix 任务。
- 可复现：每个任务都有 repo、base commit、setup、test command 和 timeout。
- 可扩展：新增 Agent backend、新增任务、新增 reward 规则不需要改核心流程。
- 可分析：不仅知道任务是否成功，还能看到执行轨迹、失败类型、成本和 patch 特征。
- 可展示：可以生成 Markdown 报告、CSV 结果表，后续可加 Streamlit dashboard。

## 1. MVP 范围

第一版只追求稳定闭环，不追求覆盖所有语言和所有 Agent。

### 1.1 必须完成

- Python 项目任务支持。
- `pytest` 测试命令支持。
- `tasks.json` 任务定义。
- Git repo + base commit 初始化。
- 独立 workspace 运行目录。
- OpenHands runner。
- 原始日志保存。
- patch diff 保存。
- 目标测试执行与结果保存。
- 基础 trajectory 生成。
- 规则 reward 计算。
- 规则 failure analyzer。
- Markdown report + CSV summary。

### 1.2 第二阶段完成

- Aider runner。
- OpenHands vs Aider 对比实验。
- 更丰富的 trajectory 解析。
- 失败案例详情报告。
- 简单 dashboard。

### 1.3 暂不做

- 自己训练 RL 模型。
- 大规模 SWE-bench 全量评测。
- 多语言全覆盖。
- 复杂 Kubernetes / 云端调度。
- 完整 Web 后端服务。
- 深度修改 OpenHands 内部逻辑。

这些可以作为后续扩展，但不进入 MVP，避免范围失控。

## 2. 推荐技术栈

- Python 3.11+
- Typer 或 argparse：命令行入口。
- Pydantic：配置和数据模型校验。
- subprocess：Git、测试命令、Agent 命令执行。
- pathlib / shutil：文件和目录管理。
- pytest：项目自身测试。
- pandas：结果汇总。
- matplotlib 或 plotly：后续图表。
- Streamlit：后续 dashboard。
- Docker：第二阶段增强环境隔离。
- JSONL：trajectory 存储。
- CSV / Markdown：报告输出。

建议 MVP 优先使用标准库 + Pydantic + pandas，不要过早引入复杂框架。

## 3. 总体架构

```text
tasks.json
   |
   v
Task Loader
   |
   v
Environment Manager
   |-- clone repo
   |-- checkout base commit
   |-- run setup command
   |-- create run workspace
   v
Agent Runner
   |-- OpenHands runner
   |-- Aider runner
   v
Artifact Collector
   |-- raw logs
   |-- patch diff
   |-- changed files
   |-- runtime metadata
   v
Trajectory Logger
   |-- parse raw logs
   |-- normalize steps
   |-- write trajectory.jsonl
   v
Test Executor
   |-- target tests
   |-- optional full tests
   v
Reward Evaluator
   |
   v
Failure Analyzer
   |
   v
Report Generator
   |-- results.csv
   |-- report.md
   |-- per-task summary.json
```

核心思想：每个模块只做一件事，模块之间通过结构化数据对象传递结果。

## 4. 目录结构

建议最终目录如下：

```text
swe-agent-trajectory-evaluator/
  README.md
  PROJECT_OVERVIEW.md
  PROJECT_EXECUTION_PLAN.md
  pyproject.toml
  .gitignore

  configs/
    agents.example.yaml
    reward.example.yaml
    runtime.example.yaml

  tasks/
    tasks.example.json
    local_demo/
      task_001.json
      task_002.json

  src/
    swe_eval/
      __init__.py
      cli.py
      models.py
      constants.py

      task_loader.py
      environment.py
      artifacts.py

      runners/
        __init__.py
        base.py
        openhands_runner.py
        aider_runner.py

      trajectory/
        __init__.py
        logger.py
        parsers.py
        schema.py

      evaluation/
        __init__.py
        test_executor.py
        reward.py
        failure_analyzer.py

      reporting/
        __init__.py
        report_generator.py
        tables.py

      utils/
        __init__.py
        subprocess_utils.py
        git_utils.py
        file_utils.py
        time_utils.py

  scripts/
    run_task.py
    run_benchmark.py

  tests/
    test_task_loader.py
    test_reward.py
    test_failure_analyzer.py
    test_report_generator.py

  outputs/
    runs/
    reports/
```

MVP 初期可以先不创建所有文件，但架构上按这个方向推进。

## 5. 核心数据模型

所有核心数据建议集中在 `src/swe_eval/models.py`，使用 Pydantic 定义。这样可以保证配置、结果和报告字段稳定。

### 5.1 Task

```python
class Task(BaseModel):
    id: str
    repo: str
    base_commit: str
    instruction: str
    test_command: str
    setup_command: str | None = None
    full_test_command: str | None = None
    timeout_sec: int = 1800
    allowed_paths: list[str] = []
    language: str = "python"
    metadata: dict[str, Any] = {}
```

示例：

```json
{
  "id": "demo_parser_001",
  "repo": "https://github.com/example/parser-demo",
  "base_commit": "abc123",
  "instruction": "Fix the failing parser test in tests/test_parser.py.",
  "setup_command": "pip install -e . pytest",
  "test_command": "pytest tests/test_parser.py",
  "full_test_command": "pytest",
  "timeout_sec": 1800,
  "allowed_paths": ["src/", "tests/"],
  "language": "python"
}
```

### 5.2 AgentConfig

```python
class AgentConfig(BaseModel):
    name: str
    type: Literal["openhands", "aider"]
    command: list[str]
    model: str | None = None
    env: dict[str, str] = {}
    max_turns: int | None = None
    timeout_sec: int | None = None
```

示例：

```yaml
agents:
  - name: openhands_default
    type: openhands
    command:
      - openhands
      - --task
      - "{instruction}"
    timeout_sec: 1800

  - name: aider_default
    type: aider
    command:
      - aider
      - --message
      - "{instruction}"
    timeout_sec: 1800
```

实际接入时根据 OpenHands / Aider 的真实 CLI 调整 `command` 模板。

### 5.3 AgentRunResult

```python
class AgentRunResult(BaseModel):
    task_id: str
    agent_name: str
    status: Literal["completed", "failed", "timeout", "error"]
    start_time: str
    end_time: str
    runtime_sec: float
    exit_code: int | None = None
    raw_log_path: str
    stdout_path: str | None = None
    stderr_path: str | None = None
    patch_path: str | None = None
    changed_files: list[str] = []
    error_message: str | None = None
    metadata: dict[str, Any] = {}
```

### 5.4 TrajectoryEvent

第一版不追求完美解析 OpenHands 内部状态，先定义统一格式：

```python
class TrajectoryEvent(BaseModel):
    task_id: str
    agent_name: str
    step: int
    event_type: Literal[
        "agent_message",
        "shell_command",
        "shell_result",
        "file_edit",
        "test_run",
        "observation",
        "error",
        "unknown"
    ]
    timestamp: str
    content: str
    command: str | None = None
    file_path: str | None = None
    exit_code: int | None = None
    duration_sec: float | None = None
    metadata: dict[str, Any] = {}
```

输出为 JSONL：

```jsonl
{"task_id":"demo_parser_001","agent_name":"openhands_default","step":1,"event_type":"shell_command","timestamp":"2026-05-25T10:00:00Z","content":"pytest tests/test_parser.py","command":"pytest tests/test_parser.py"}
{"task_id":"demo_parser_001","agent_name":"openhands_default","step":2,"event_type":"file_edit","timestamp":"2026-05-25T10:02:00Z","content":"Modified src/parser.py","file_path":"src/parser.py"}
```

### 5.5 TestResult

```python
class TestResult(BaseModel):
    task_id: str
    command: str
    passed: bool
    exit_code: int
    runtime_sec: float
    stdout_path: str
    stderr_path: str
    summary: str | None = None
```

### 5.6 RewardResult

```python
class RewardResult(BaseModel):
    task_id: str
    agent_name: str
    reward: float
    target_tests_passed: bool
    full_tests_passed: bool | None = None
    changed_files_count: int
    patch_lines: int
    tool_calls: int | None = None
    timeout: bool
    penalties: dict[str, float] = {}
    bonuses: dict[str, float] = {}
```

### 5.7 FailureAnalysis

```python
class FailureAnalysis(BaseModel):
    task_id: str
    agent_name: str
    failed: bool
    failure_type: Literal[
        "none",
        "localization_failed",
        "wrong_fix",
        "test_not_run",
        "timeout",
        "over_editing",
        "regression",
        "environment_error",
        "agent_error",
        "unknown"
    ]
    reason: str
    evidence: list[str] = []
```

### 5.8 RunSummary

```python
class RunSummary(BaseModel):
    run_id: str
    task_id: str
    agent_name: str
    success: bool
    reward: float
    failure_type: str
    runtime_sec: float
    changed_files_count: int
    patch_lines: int
    target_tests_passed: bool
    full_tests_passed: bool | None = None
    output_dir: str
```

`results.csv` 可以直接由 `RunSummary` 列表生成。

## 6. 输出目录约定

每次执行一个 task + agent，创建一个独立 run 目录：

```text
outputs/
  runs/
    20260525_100000_demo_parser_001_openhands_default/
      task.json
      agent_config.json
      workspace/
      logs/
        raw_agent.log
        stdout.log
        stderr.log
      artifacts/
        patch.diff
        changed_files.json
      trajectory.jsonl
      test_result.json
      full_test_result.json
      reward.json
      failure.json
      summary.json

  reports/
    20260525_110000_benchmark/
      results.csv
      report.md
```

注意：`workspace/` 可能很大，后续可以通过配置选择是否保留。

## 7. 模块设计

### 7.1 CLI

文件：`src/swe_eval/cli.py`

建议提供以下命令：

```bash
python -m swe_eval run-task --task tasks/local_demo/task_001.json --agent openhands_default
python -m swe_eval run-benchmark --tasks tasks/tasks.example.json --agents openhands_default
python -m swe_eval report --runs outputs/runs --output outputs/reports/latest
python -m swe_eval validate-task --task tasks/local_demo/task_001.json
```

MVP 最少实现：

- `run-task`
- `run-benchmark`
- `report`

### 7.2 Task Loader

文件：`src/swe_eval/task_loader.py`

职责：

- 读取单个 task JSON。
- 读取任务列表 JSON。
- 用 Pydantic 校验字段。
- 检查 `id` 唯一。
- 检查 timeout、repo、test_command 是否存在。
- 返回 `list[Task]`。

验收：

- 有合法 task 时能正确加载。
- 缺少必填字段时报清晰错误。
- 重复 task id 报错。

### 7.3 Environment Manager

文件：`src/swe_eval/environment.py`

职责：

- 创建 run 目录。
- clone repo 到 `workspace/`。
- checkout `base_commit`。
- 运行 `setup_command`。
- 记录 setup stdout/stderr。
- 提供 `collect_patch()`。
- 提供 `collect_changed_files()`。

接口草案：

```python
class EnvironmentManager:
    def prepare(self, task: Task, run_dir: Path) -> Path:
        ...

    def run_setup(self, task: Task, workspace: Path) -> CommandResult:
        ...

    def collect_patch(self, workspace: Path, output_path: Path) -> Path:
        ...

    def collect_changed_files(self, workspace: Path) -> list[str]:
        ...
```

MVP 先用本地进程执行。Docker 可以在第二阶段加：

```python
class DockerEnvironmentManager(EnvironmentManager):
    ...
```

验收：

- 能 clone 公共 GitHub repo。
- 能 checkout 指定 commit。
- 能生成干净 workspace。
- Agent 修改后能保存 patch diff。

### 7.4 Subprocess Utils

文件：`src/swe_eval/utils/subprocess_utils.py`

职责：

- 统一执行命令。
- 支持 cwd。
- 支持 timeout。
- 捕获 stdout/stderr。
- 记录 runtime。
- 返回 `CommandResult`。

接口草案：

```python
class CommandResult(BaseModel):
    command: list[str] | str
    exit_code: int
    stdout: str
    stderr: str
    runtime_sec: float
    timeout: bool = False
```

这是整个项目的基础模块，要优先写测试。

### 7.5 Agent Runner

文件：

- `src/swe_eval/runners/base.py`
- `src/swe_eval/runners/openhands_runner.py`
- `src/swe_eval/runners/aider_runner.py`

统一接口：

```python
class AgentRunner(Protocol):
    def run(self, task: Task, agent_config: AgentConfig, workspace: Path, run_dir: Path) -> AgentRunResult:
        ...
```

Base runner 负责：

- 渲染 command template。
- 执行命令。
- 保存 stdout/stderr/raw log。
- 处理 timeout。
- 返回 `AgentRunResult`。

OpenHands runner 第一版可以先作为 CLI wrapper：

```python
class OpenHandsRunner:
    def run(...):
        command = render_command(agent_config.command, task, workspace)
        result = run_command(command, cwd=workspace, timeout=...)
        save_logs(...)
        return AgentRunResult(...)
```

Aider runner 第二阶段同理。

验收：

- 即使 Agent 失败，也能保存日志并返回结构化错误。
- timeout 不会卡死整个 benchmark。
- patch diff 能在 Agent 执行后被收集。

### 7.6 Artifact Collector

文件：`src/swe_eval/artifacts.py`

职责：

- 保存 task config。
- 保存 agent config。
- 保存 patch。
- 统计 patch 行数。
- 保存 changed files。
- 计算文件修改数量。

建议把 patch 统计逻辑独立出来：

```python
def count_patch_lines(patch_text: str) -> int:
    ...

def list_changed_files(workspace: Path) -> list[str]:
    ...
```

验收：

- 对新增、修改、删除文件都能统计。
- 不把 `.git/`、缓存目录计入修改文件。

### 7.7 Test Executor

文件：`src/swe_eval/evaluation/test_executor.py`

职责：

- 在 workspace 中执行 `test_command`。
- 可选执行 `full_test_command`。
- 保存 stdout/stderr。
- 判断 pass/fail。
- 生成 `test_result.json`。

接口草案：

```python
class TestExecutor:
    def run_target_tests(self, task: Task, workspace: Path, run_dir: Path) -> TestResult:
        ...

    def run_full_tests(self, task: Task, workspace: Path, run_dir: Path) -> TestResult | None:
        ...
```

验收：

- 测试 exit code 为 0 时 passed = true。
- 测试 exit code 非 0 时 passed = false。
- 测试超时时能正确记录。

### 7.8 Trajectory Logger

文件：

- `src/swe_eval/trajectory/logger.py`
- `src/swe_eval/trajectory/parsers.py`
- `src/swe_eval/trajectory/schema.py`

MVP 分三层：

1. 保底层：保存 raw log。
2. 基础结构化层：从日志中粗略提取 shell command、file edit、test run。
3. 增强层：针对 OpenHands / Aider 的具体日志格式做 parser。

接口草案：

```python
class TrajectoryLogger:
    def build(
        self,
        task: Task,
        agent_result: AgentRunResult,
        test_result: TestResult,
        run_dir: Path,
    ) -> list[TrajectoryEvent]:
        ...

    def write_jsonl(self, events: list[TrajectoryEvent], output_path: Path) -> Path:
        ...
```

MVP 解析规则可以简单：

- 包含 `pytest` 的行标记为 `test_run` 或 `shell_command`。
- 包含 `git diff` 或命令提示符的行标记为 `shell_command`。
- patch 中出现的文件标记为 `file_edit`。
- Agent 输出的大段文本标记为 `agent_message`。

不要一开始追求 100% 准确。先保证 schema 稳定、数据可用。

验收：

- 每个 run 都生成 `trajectory.jsonl`。
- 至少包含 agent start、agent end、changed file、test result 事件。
- JSONL 每行都是合法 JSON。

### 7.9 Reward Evaluator

文件：`src/swe_eval/evaluation/reward.py`

默认规则：

```text
reward = 0
+1.0  target tests passed
+0.3  full tests passed
-0.5  target tests failed
-0.5  timeout
-0.2  no patch generated
-0.1  changed files > max_changed_files
-0.1  patch lines > max_patch_lines
-0.2  full tests failed after target tests passed
```

建议放入 `configs/reward.example.yaml`：

```yaml
target_pass_bonus: 1.0
full_pass_bonus: 0.3
target_fail_penalty: -0.5
timeout_penalty: -0.5
no_patch_penalty: -0.2
over_edit_penalty: -0.1
large_patch_penalty: -0.1
regression_penalty: -0.2
max_changed_files: 5
max_patch_lines: 300
```

验收：

- reward 结果可解释，输出 bonuses 和 penalties。
- 所有 reward 规则有单元测试。

### 7.10 Failure Analyzer

文件：`src/swe_eval/evaluation/failure_analyzer.py`

规则优先级建议：

1. Agent timeout -> `timeout`
2. setup/test 环境报错 -> `environment_error`
3. Agent 运行错误且无 patch -> `agent_error`
4. 没有运行测试 -> `test_not_run`
5. 无 patch 且目标测试失败 -> `localization_failed`
6. 有 patch 但目标测试失败 -> `wrong_fix`
7. 目标测试通过但 full tests 失败 -> `regression`
8. changed files 超阈值 -> `over_editing`
9. 目标测试通过且无明显问题 -> `none`
10. 其他 -> `unknown`

验收：

- 每个失败 run 都有 failure type 和 reason。
- 归因规则有单元测试。
- 报告里能按 failure type 聚合统计。

### 7.11 Report Generator

文件：

- `src/swe_eval/reporting/report_generator.py`
- `src/swe_eval/reporting/tables.py`

输入：

- 多个 `summary.json`
- 多个 `reward.json`
- 多个 `failure.json`

输出：

- `results.csv`
- `report.md`

`report.md` 建议结构：

```markdown
# SWE Agent Benchmark Report

## Overview
- Total runs
- Total tasks
- Agents
- Success rate
- Avg reward
- Avg runtime

## Agent Comparison
| Agent | Runs | Success Rate | Avg Reward | Avg Runtime | Avg Patch Lines |

## Failure Distribution
| Failure Type | Count | Ratio |

## Task Results
| Task | Agent | Success | Reward | Runtime | Failure Type | Changed Files |

## Representative Success Cases

## Representative Failure Cases
```

验收：

- 跑完 benchmark 后自动生成 report。
- CSV 可以直接被 pandas 读取。
- Markdown 可以直接放进 README 或简历展示截图。

## 8. 开发里程碑

### Milestone 0: 项目骨架

目标：创建最小 Python 项目结构。

任务：

- 创建 `pyproject.toml`。
- 创建 `src/swe_eval/` 包。
- 创建 `tests/`。
- 配置基础依赖。
- 增加 README 的快速开始部分。

验收：

- `python -m swe_eval --help` 能运行。
- `pytest` 能发现测试。

### Milestone 1: Task schema 与加载

目标：任务配置可校验、可加载。

任务：

- 实现 `Task` 模型。
- 实现 `TaskLoader`。
- 创建 `tasks/tasks.example.json`。
- 写 `test_task_loader.py`。

验收：

- 合法任务加载成功。
- 非法任务给出明确错误。
- 支持单任务和多任务文件。

### Milestone 2: 命令执行与环境管理

目标：可以 clone repo、checkout commit、运行 setup。

任务：

- 实现 `CommandResult`。
- 实现 `run_command()`。
- 实现 `EnvironmentManager.prepare()`。
- 实现 patch / changed files 收集。
- 写单元测试和一个本地 demo repo。

验收：

- 能准备 workspace。
- 能运行 setup command。
- 能收集 patch.diff。

### Milestone 3: Test Executor

目标：可以在 workspace 中执行目标测试并结构化保存结果。

任务：

- 实现 `TestExecutor`。
- 保存 stdout/stderr。
- 生成 `test_result.json`。
- 支持 timeout。

验收：

- 测试成功 / 失败 / timeout 三种情况都能正确记录。

### Milestone 4: OpenHands Runner MVP

目标：可以调用 OpenHands 执行一个任务。

任务：

- 实现 `AgentConfig`。
- 实现 `AgentRunner` base interface。
- 实现 `OpenHandsRunner`。
- 保存 raw log、stdout、stderr。
- 执行后收集 patch。

验收：

- 至少一个 demo task 能从命令行触发 OpenHands。
- 不管成功失败，run 目录都有完整 artifact。

### Milestone 5: 单任务闭环

目标：`run-task` 从 task 到 summary 全流程跑通。

任务：

- 编排流程：
  - load task
  - prepare environment
  - run agent
  - collect patch
  - run tests
  - build trajectory
  - compute reward
  - analyze failure
  - write summary
- 实现 `run-task` CLI。

验收：

- 一条命令生成完整 run 目录。
- 包含 `summary.json`、`patch.diff`、`test_result.json`、`reward.json`、`failure.json`。

### Milestone 6: Trajectory MVP

目标：生成可用的 `trajectory.jsonl`。

任务：

- 实现 `TrajectoryEvent`。
- 实现基础 parser。
- 从 patch 生成 file edit events。
- 从 test result 生成 test events。
- 写 JSONL。

验收：

- 每个 run 都有合法 JSONL。
- 能看到 Agent 执行、文件修改、测试反馈三个关键阶段。

### Milestone 7: Reward 与 Failure Analyzer

目标：结果不只是 pass/fail，还能解释质量和失败原因。

任务：

- 实现 reward config。
- 实现 reward evaluator。
- 实现 failure analyzer。
- 写单元测试。

验收：

- reward 可解释。
- failure type 聚类稳定。
- 规则覆盖 timeout、wrong_fix、localization_failed、regression。

### Milestone 8: Benchmark Runner 与报告

目标：多个任务批量运行并生成报告。

任务：

- 实现 `run-benchmark`。
- 支持任务列表。
- 支持同一 Agent 跑多个任务。
- 实现 report generator。
- 生成 `results.csv` 和 `report.md`。

验收：

- 5 个 demo tasks 可以批量跑。
- 报告中有成功率、平均耗时、平均 reward、失败类型分布。

### Milestone 9: Aider Baseline

目标：支持横向对比。

任务：

- 实现 `AiderRunner`。
- 调整 agent config。
- 允许同一任务集跑多个 agents。
- 报告中增加 Agent comparison。

验收：

- 同一批任务可以分别跑 OpenHands 和 Aider。
- report 展示二者成功率、耗时、patch lines、failure type。

### Milestone 10: Dashboard

目标：提升展示效果。

任务：

- 用 Streamlit 读取 `results.csv`。
- 展示总体指标。
- 展示 agent 对比。
- 展示 failure distribution。
- 支持点击查看单个 task 的 patch、trajectory、日志摘要。

验收：

- `streamlit run app.py` 可以打开 dashboard。
- 可以筛选 agent、任务状态和 failure type。

### Milestone 11: 数据导出

目标：强化“Agentic RL 数据基础设施”的简历卖点。

任务：

- 实现导出 `trajectories.dataset.jsonl`。
- 每条样本包含 task、trajectory、final_reward、patch、test_result。
- 可选导出 Hugging Face Dataset 兼容格式。

验收：

- 成功和失败轨迹都可以导出。
- 数据字段文档化。

## 9. 推荐开发顺序

严格按以下顺序推进，避免先陷入 OpenHands 集成细节：

1. 建项目骨架。
2. 做 Task schema。
3. 做命令执行工具。
4. 做 Environment Manager。
5. 做 Test Executor。
6. 用一个假 Agent runner 验证全流程。
7. 接 OpenHands。
8. 做 reward / failure。
9. 做 benchmark / report。
10. 接 Aider。
11. 做 dashboard。

其中第 6 步很重要。建议先实现一个 `DummyRunner`，它不调用真实 Agent，只复制一个预设 patch 或执行一个简单脚本。这样可以先把评测框架跑通，再接入昂贵且不稳定的真实 Agent。

## 10. Demo 任务策略

MVP 不建议一开始直接上复杂开源项目。任务选择优先级：

1. 自己构造的本地小型 Python repo。
2. 小型开源 Python repo 的固定 commit。
3. SWE-bench Lite 风格任务。

### 10.1 本地 demo repo 要求

每个 demo repo 包含：

- 一个明确 failing test。
- 一个小 bug。
- 一个清晰 instruction。
- 修复范围最好 1-2 个文件。
- `pytest` 在 30 秒内跑完。

建议准备这些类型：

- parser 边界条件 bug。
- date/time 格式处理 bug。
- list/dict 数据转换 bug。
- config loader 默认值 bug。
- path normalization bug。
- exception handling bug。
- simple API behavior bug。

### 10.2 任务难度分层

- Easy：单文件，错误位置明显。
- Medium：需要搜索 2-3 个文件。
- Hard：需要理解测试和业务逻辑，有多个候选位置。

MVP 至少准备：

- 3 个 Easy。
- 2 个 Medium。

第二阶段扩展到：

- 10-20 个任务。
- 包含至少 3 个 Hard。

## 11. 测试策略

项目自身测试重点不在 Agent 成功率，而在框架行为稳定。

必须有单元测试：

- task loader。
- command timeout。
- reward evaluator。
- failure analyzer。
- patch line counter。
- report generator。

建议有集成测试：

- 使用 dummy repo。
- 使用 dummy runner。
- 跑完整 `run-task`。
- 验证输出文件都存在。

不建议在 CI 中跑真实 OpenHands，因为慢、贵、不稳定。真实 Agent 运行作为手动 benchmark。

## 12. 配置文件设计

### 12.1 `configs/runtime.example.yaml`

```yaml
output_root: outputs
keep_workspace: true
default_timeout_sec: 1800
command_timeout_sec: 600
max_parallel_runs: 1
```

MVP 先串行运行，不做并发。

### 12.2 `configs/agents.example.yaml`

```yaml
agents:
  - name: openhands_default
    type: openhands
    command:
      - openhands
      - --task
      - "{instruction}"
    timeout_sec: 1800

  - name: aider_default
    type: aider
    command:
      - aider
      - --message
      - "{instruction}"
    timeout_sec: 1800
```

### 12.3 `configs/reward.example.yaml`

```yaml
target_pass_bonus: 1.0
full_pass_bonus: 0.3
target_fail_penalty: -0.5
timeout_penalty: -0.5
no_patch_penalty: -0.2
over_edit_penalty: -0.1
large_patch_penalty: -0.1
regression_penalty: -0.2
max_changed_files: 5
max_patch_lines: 300
```

## 13. 关键工程难点与解决方案

### 13.1 OpenHands 日志格式不稳定

解决：

- MVP 不依赖完美日志解析。
- 一定保存 raw log。
- trajectory 先从 patch、test result、简单日志规则构造。
- 后续针对具体版本增强 parser。

### 13.2 任务环境难复现

解决：

- MVP 选择小型 Python 任务。
- 每个任务必须写 `setup_command`。
- 记录 setup 日志。
- 第二阶段引入 Dockerfile 或 devcontainer。

### 13.3 Agent 执行成本高

解决：

- 每个任务设置 timeout。
- benchmark 默认串行。
- 先用 dummy runner 调试框架。
- 真实 Agent 只跑精选任务。

### 13.4 失败归因可能不准

解决：

- 第一版明确叫 rule-based failure analysis。
- 每个 failure type 附 evidence。
- 不伪装成绝对正确。
- 后续可引入 LLM judge 辅助。

### 13.5 简历表述容易显得夸大

解决：

- 强调 evaluation framework、trajectory logging、test-based reward。
- 不说自己训练了 RL，除非确实完成。
- 可以说为 Agentic RL 数据构建提供基础。

## 14. 简历展示目标

项目完成 MVP + Aider baseline 后，简历可以写：

```text
SWE Agent Trajectory Evaluator | Python, Docker, OpenHands, Aider, Agent Evaluation
- 构建软件工程 Agent 评测框架，支持从 Git repo/commit 自动初始化任务环境、执行 bug 修复、运行 pytest 验证并采集 patch diff。
- 设计统一 AgentRunner 与 trajectory schema，将 shell command、file edit、test feedback、耗时和成本等过程数据结构化为 JSONL。
- 实现 test-based reward evaluator 与规则化 failure analyzer，对定位失败、错误修复、未验证、超时、回归和过度修改等失败模式进行归因。
- 在同一任务集上对比 OpenHands 与 Aider，生成成功率、平均耗时、patch 大小、reward 分布和失败类型分布报告。
```

如果后续完成数据导出，可以增加：

```text
- 支持将成功/失败轨迹导出为 Agentic RL 训练数据格式，为 SFT、verifier 和 reward model 数据构建提供基础。
```

## 15. 面试讲解路线

面试时建议按这个顺序讲：

1. 为什么做：现有 Agent 评测只看最终结果，不看过程。
2. 你做了什么：搭建任务运行、轨迹采集、测试验证、reward、失败分析的闭环。
3. 技术架构：Task -> Environment -> Agent Runner -> Trajectory -> Test -> Reward -> Report。
4. 工程难点：环境复现、日志结构化、Agent timeout、失败归因。
5. 结果展示：成功率、失败类型、OpenHands vs Aider 对比。
6. 后续扩展：SWE-bench Lite、LLM judge、trajectory replay、训练数据导出。

## 16. 第一周执行清单

第一周不要接 OpenHands，先把框架地基打好。

### Day 1

- 创建项目骨架。
- 配置 `pyproject.toml`。
- 实现 `models.py` 中的 `Task`、`CommandResult`。
- 实现 `task_loader.py`。

### Day 2

- 实现 `subprocess_utils.py`。
- 支持 timeout、cwd、stdout/stderr。
- 写对应测试。

### Day 3

- 实现 `EnvironmentManager.prepare()`。
- 支持 clone、checkout、setup。
- 创建一个本地 demo repo。

### Day 4

- 实现 `TestExecutor`。
- 支持 target test 和 full test。
- 保存测试结果。

### Day 5

- 实现 `DummyRunner`。
- 跑通完整 `run-task` 流程。
- 生成 run 目录和 summary。

第一周验收标准：

- 不依赖真实 Agent，也能完整跑通一个任务。
- 输出目录结构稳定。
- `pytest` 通过。

## 17. 第二周执行清单

第二周接入真实 Agent 和基础报告。

### Day 1

- 实现 `AgentConfig`。
- 实现 runner base。
- 实现 OpenHands CLI command template。

### Day 2

- 跑通第一个 OpenHands demo task。
- 修复日志和 patch 收集问题。

### Day 3

- 实现 trajectory MVP。
- 生成 `trajectory.jsonl`。

### Day 4

- 实现 reward evaluator。
- 实现 failure analyzer。
- 写单元测试。

### Day 5

- 实现 `run-benchmark`。
- 实现 `report.md` 和 `results.csv`。

第二周验收标准：

- OpenHands 至少跑通 3 个任务。
- 每个任务有完整 artifact。
- 可以生成第一版 benchmark report。

## 18. 第三周执行清单

第三周做对比和展示。

任务：

- 接入 Aider runner。
- 扩展任务集到 8-10 个。
- 跑 OpenHands vs Aider。
- 优化 report。
- 整理 README。
- 截取 dashboard 或 report 展示图。

验收标准：

- GitHub README 中有安装、运行、示例输出。
- 报告中有 agent comparison。
- 简历 bullet 有真实指标支撑。

## 19. 后续增强路线

优先级从高到低：

1. Docker 隔离。
2. 更多真实任务。
3. Dashboard。
4. SWE-bench Lite 风格任务适配。
5. LLM judge patch quality。
6. trajectory replay。
7. Hugging Face Dataset 导出。
8. failure classifier 训练。

## 20. 最小可交付版本定义

当满足以下条件时，可以认为项目达到可放简历的 MVP：

- 有清晰 README。
- 至少 5 个可复现任务。
- OpenHands runner 可用。
- 每个 run 都生成 patch、test result、reward、failure、summary。
- 可以批量运行 benchmark。
- 可以生成 `results.csv` 和 `report.md`。
- 有至少一张结果表展示成功率、耗时、失败类型。
- 项目自身有基础单元测试。

达到以下条件时，可以认为项目比较亮眼：

- 支持 OpenHands 和 Aider 两个 Agent。
- 至少 10 个任务。
- 有 Agent 对比报告。
- 有 trajectory JSONL 数据。
- 有 dashboard 或可视化图表。
- 有数据导出功能。

