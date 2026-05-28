# SWE Agent Trajectory Evaluator

A local evaluation framework for software engineering agents.

This project runs coding agents such as Aider and OpenHands on reproducible bug-fix tasks, records their execution trajectories, evaluates their patches with tests, and generates reports, datasets, and dashboards for analysis.

## Why This Project Exists

Large language models are increasingly used as software engineering agents. They can read code, edit files, run tests, inspect failures, and iterate toward a working fix. However, simply asking an agent to solve a bug is not enough to understand whether it is reliable.

For software engineering agents, the important questions are:

- Did the generated patch actually fix the bug?
- Did the patch pass the target tests and the full test suite?
- Which files did the agent modify?
- How large was the patch?
- How long did the agent take?
- What actions did the agent perform before reaching the final answer?
- Why did a failed run fail?
- How do different agents compare on the same task set?

This project is built around those questions. It provides a small but complete evaluation pipeline for coding agents, inspired by the core ideas behind SWE-bench-style evaluation:

1. Define a bug-fix task.
2. Prepare an isolated workspace.
3. Run a coding agent.
4. Collect the generated patch.
5. Run tests.
6. Score the result.
7. Record the trajectory.
8. Export reports and analysis artifacts.

The goal is not to build another chat interface. The goal is to evaluate agents as systems that take actions in a codebase.

## Features

- Task-based evaluation for local Git repositories
- Isolated workspace per run
- Aider runner
- OpenHands runner through WSL on Windows
- Dummy runner for pipeline testing
- Patch extraction with changed-file statistics
- Target test and full test execution
- Test-based reward scoring
- Failure type analysis
- Structured trajectory logging
- JSONL trajectory dataset export
- Markdown and CSV benchmark reports
- Static HTML dashboard
- Patch dry-run and apply command
- DeepSeek model configuration support

## Current Status

The project currently supports a complete local benchmark workflow.

Implemented commands:

```text
run-task
run-benchmark
report
validate-task
init-demo
create-task
doctor-aider
doctor-openhands
export-trajectories
apply-patch
dashboard
```

The demo benchmark contains five small bug-fix tasks. The project has been tested with two real coding agents:

- `aider_deepseek_v4_pro`
- `openhands_deepseek_v4_pro`

Example benchmark result:

| Agent | Runs | Success Rate | Avg Runtime | Avg Patch Lines |
|---|---:|---:|---:|---:|
| `aider_deepseek_v4_pro` | 5 | 100.0% | 35.74s | 4.2 |
| `openhands_deepseek_v4_pro` | 5 | 100.0% | 46.89s | 3.6 |

These numbers come from the included local demo tasks. They are useful for validating the evaluation pipeline, but they should not be interpreted as a broad ranking of the agents.

## Architecture

```text
Task JSON / Task Set
        |
        v
Task Loader and Validator
        |
        v
Evaluation Pipeline
        |
        +--> Workspace Manager
        |       - clone repository
        |       - checkout base commit
        |       - create isolated workspace
        |
        +--> Agent Runner
        |       - Aider
        |       - OpenHands
        |       - Dummy
        |
        +--> Artifact Collector
        |       - patch.diff
        |       - changed_files.json
        |       - raw logs
        |
        +--> Test Executor
        |       - target tests
        |       - full tests
        |
        +--> Reward and Failure Analyzer
        |       - success
        |       - reward
        |       - failure type
        |
        +--> Trajectory Logger
        |       - agent messages
        |       - shell commands
        |       - file edits
        |       - test runs
        |       - token usage when available
        |
        v
Run Artifacts / Reports / Dataset / Dashboard
```

## Repository Structure

```text
.
  configs/
    agents.example.json
    reward.example.json
    runtime.example.json

  demo_repos/
    calculator_bug/
    config_defaults_bug/
    date_parser_bug/
    path_normalizer_bug/
    tag_parser_bug/

  src/swe_eval/
    cli.py
    pipeline.py
    models.py
    task_loader.py
    task_factory.py
    environment.py
    artifacts.py
    exporter.py
    dashboard.py
    patch_applier.py

    runners/
      base.py
      aider_runner.py
      openhands_runner.py

    evaluation/
      test_executor.py
      reward.py
      failure_analyzer.py

    trajectory/
      logger.py

    reporting/
      report_generator.py

    utils/
      subprocess_utils.py
      git_utils.py
      env_utils.py

  tasks/
    demo_tasks.json
    tasks.example.json

  tests/
```

## Installation

Python 3.10 or later is recommended.

```bash
python -m pip install -e .[dev]
```

Check the CLI:

```bash
swe-eval --help
```

Run tests:

```bash
python -m pytest
```

## Quick Start

Create the demo repositories and task file:

```bash
swe-eval init-demo --force
```

Validate the generated task file:

```bash
swe-eval validate-task --task tasks/demo_tasks.json
```

Run the demo benchmark with the dummy runner:

```bash
swe-eval run-benchmark --tasks tasks/demo_tasks.json --agents dummy
```

Run one task:

```bash
swe-eval run-task --task tasks/manual_calculator_fix_001.json --agent dummy
```

## Task Format

A task is a JSON object that describes a reproducible bug-fix problem.

Example:

```json
{
  "id": "demo_calculator_add_001",
  "repo": "demo_repos/calculator_bug",
  "base_commit": "abc123",
  "instruction": "Fix add(a, b) so it returns the sum.",
  "test_command": "python -m pytest",
  "target_test_command": "python -m pytest test_calculator.py",
  "allowed_paths": ["calculator.py"],
  "metadata": {
    "source": "local_demo"
  }
}
```

| Field | Meaning |
|---|---|
| `id` | Unique task identifier |
| `repo` | Local Git repository to evaluate |
| `base_commit` | Commit used as the starting point |
| `instruction` | Natural-language instruction given to the agent |
| `test_command` | Full test command |
| `target_test_command` | Bug-specific test command |
| `allowed_paths` | Files the agent is expected to modify |
| `metadata` | Optional task metadata |

In a benchmark dataset, the instruction usually comes from the dataset. For manually created tasks, the instruction is written by the user.

## Running Aider

Install and configure Aider separately, then check the integration:

```bash
swe-eval doctor-aider --agent aider_deepseek_v4_pro
```

Run the demo benchmark:

```bash
swe-eval run-benchmark \
  --tasks tasks/demo_tasks.json \
  --agents aider_deepseek_v4_pro \
  --report-output outputs/reports/aider_demo
```

API keys should be provided through environment variables, not committed to config files.

Example:

```bash
export DEEPSEEK_API_KEY="your-deepseek-key"
```

On Windows PowerShell:

```powershell
$env:DEEPSEEK_API_KEY="your-deepseek-key"
```

## Running OpenHands

On Windows, this project invokes OpenHands through WSL.

Set the model and API key inside WSL:

```bash
export DEEPSEEK_API_KEY="your-deepseek-key"
export LLM_API_KEY="$DEEPSEEK_API_KEY"
export LLM_MODEL="deepseek/deepseek-v4-pro"
```

Check the integration:

```bash
swe-eval doctor-openhands --agent openhands_deepseek_v4_pro
```

Run the demo benchmark:

```bash
swe-eval run-benchmark \
  --tasks tasks/demo_tasks.json \
  --agents openhands_deepseek_v4_pro \
  --report-output outputs/reports/openhands_demo
```

The OpenHands runner uses headless JSON mode and stores raw stdout/stderr under the run directory.

## Run Artifacts

Each run creates a timestamped directory:

```text
outputs/runs/<run_id>/
  task.json
  agent_config.json
  agent_result.json
  test_result.json
  target_test_result.json
  full_test_result.json
  reward.json
  failure.json
  summary.json
  trajectory.jsonl

  artifacts/
    patch.diff
    changed_files.json

  logs/
    raw_agent.log
    agent_stdout.log
    agent_stderr.log
    full_test_stdout.log
    full_test_stderr.log
    target_test_stdout.log
    target_test_stderr.log
```

These artifacts make each run inspectable and reproducible.

## Reports

Generate a report from existing runs:

```bash
swe-eval report --runs outputs/runs --output outputs/reports/latest
```

The report command writes:

```text
outputs/reports/latest/
  report.md
  results.csv
```

The Markdown report includes:

- overall success rate
- target and full test pass rates
- average reward
- runtime summary
- agent comparison
- failure distribution
- patch size statistics
- trajectory event statistics
- representative success cases

The CSV file contains one row per run and can be used for downstream analysis.

## Dashboard

Generate a static dashboard:

```bash
swe-eval dashboard --runs outputs/runs --output outputs/dashboard/latest
```

Or generate it from an exact CSV report:

```bash
swe-eval dashboard \
  --results-csv outputs/reports/latest/results.csv \
  --output outputs/dashboard/latest
```

The dashboard command writes:

```text
outputs/dashboard/latest/
  dashboard.html
  analysis.md
  dashboard_data.json
```

By default, the dashboard uses the latest run for each `task_id + agent_name` pair. Use `--all-runs` to include historical runs.

## Exporting Trajectories

Export all runs as a JSONL dataset:

```bash
swe-eval export-trajectories \
  --runs outputs/runs \
  --output outputs/datasets/trajectories.jsonl
```

Export only one agent:

```bash
swe-eval export-trajectories \
  --runs outputs/runs \
  --output outputs/datasets/aider_trajectories.jsonl \
  --agent aider_deepseek_v4_pro
```

Export only successful runs:

```bash
swe-eval export-trajectories \
  --runs outputs/runs \
  --output outputs/datasets/aider_success.jsonl \
  --agent aider_deepseek_v4_pro \
  --successful-only
```

Each JSONL row contains task metadata, agent metadata, trajectory events, patch content, changed files, test results, reward, failure analysis, and summary metrics.

## Applying a Patch

By default, `apply-patch` performs a dry run and does not modify files:

```bash
swe-eval apply-patch \
  --run outputs/runs/<run_id> \
  --repo /path/to/repo
```

Apply the patch explicitly:

```bash
swe-eval apply-patch \
  --run outputs/runs/<run_id> \
  --repo /path/to/repo \
  --apply \
  --yes
```

Dirty worktrees are rejected by default. Use `--allow-dirty` only when the target repository intentionally contains existing changes.

## Creating a Task From a Real Repository

Create a task JSON from a local Git repository:

```bash
swe-eval create-task \
  --repo /path/to/repo \
  --id real_fix_001 \
  --instruction "Fix the failing authentication test." \
  --test-command "python -m pytest tests/test_auth.py" \
  --output tasks/real_fix_001.json \
  --allowed-path src/auth.py
```

Run the task:

```bash
swe-eval run-task \
  --task tasks/real_fix_001.json \
  --agent aider_deepseek_v4_pro
```

This makes the project useful beyond demo benchmarks: a real repository can be converted into an evaluation task, solved by an agent, and inspected through the generated patch and trajectory.

## What Is Recorded in a Trajectory?

The trajectory is stored as JSONL:

```text
outputs/runs/<run_id>/trajectory.jsonl
```

Typical events include:

- task instruction
- model selection
- agent invocation
- agent messages
- shell commands
- observations
- proposed edits
- applied edits
- test runs
- token usage when available

This is useful for debugging, dataset construction, agent comparison, and behavior analysis.

## Design Principles

- Evaluate patches, not model text.
- Keep every run inspectable.
- Make results reproducible through task metadata and isolated workspaces.
- Keep API keys out of repository files.
- Support multiple agents through a shared runner interface.
- Store both high-level metrics and low-level execution logs.

## Limitations

- The included demo tasks are intentionally small and are mainly used to validate the pipeline.
- OpenHands token usage may not be as complete as Aider token usage because their logs expose different information.
- The test suite is still being expanded.
- WSL-based OpenHands execution requires additional local setup on Windows.
- This project is a local evaluation framework, not a full cloud sandbox or distributed benchmark service.

## Roadmap

- Add broader automated tests for pipeline, exporter, reporting, patch application, and runner configuration.
- Improve OpenHands trajectory parsing for action and observation events.
- Add support for larger real-world task sets.
- Add dashboard screenshots and richer visual summaries.
- Add more runner backends through the shared AgentRunner interface.
- Improve environment preparation for WSL and Python dependencies.

## License

This project is currently intended for personal research and learning. Add a license before publishing or accepting external contributions.
