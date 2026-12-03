# CLAUDE.md — rules for working in this repo

1. **Never run git commands.** The user handles all git (add, commit, push).
2. **Python 3.12, src layout, package name `project`.** Tools: ruff, mypy (strict), pytest, pre-commit.
3. **Add, don't edit.** Every later phase only adds new files, agents or plug-ins. After Phase 1 these
   are frozen: `src/project/orchestrator/`, `src/project/agents/base.py`,
   `src/project/plugins/interfaces.py`, `src/project/languages/interfaces.py`.
4. **Agents never call each other.** They hand work over only through JSON files in the run folder;
   only the orchestrator knows the order (from `pipeline.yaml`).
5. **All agent inputs and outputs are Pydantic models.**
6. **No secrets in code.** Settings come from environment variables / `.env` via pydantic-settings.
7. **Hooks never write run.json.** Only the orchestrator writes it. To record numbers (cost, tokens),
   fire a `metrics` event through the agent's RunContext, e.g. `ctx.fire("metrics", cost_usd=0.02,
   tokens=1200)`; the orchestrator sums them into that agent's `metrics` in run.json. Any event fired
   through a RunContext without `agent=` belongs to the agent that is running.
8. **Keep code simple and explainable.** The user must be able to explain every file line by line.

## How things plug in (no list to edit)
- New agent: a module in `src/project/agents/` with a class decorated `@register_agent`.
- New plug-in version: a module in `src/project/plugins/` using `register_storage` /
  `register_source` / `register_approval` / `register_delivery`.
- New hook: a module in `src/project/plugins/` calling `register_hook_factory`.
- New CLI commands: a module in `src/project/commands/` with a `register(app)` function.
- New settings: a small settings class in your own folder reading the same `.env`.
- Input field names = file stem of each file in `reads` (`count.json` -> `count`).

## Commands (Windows, from the repo folder)
- Setup: `py -3.12 -m venv .venv`, then `.venv\Scripts\Activate.ps1`, then `pip install -e ".[dev]"`
- Checks: `ruff check .`, `ruff format --check .`, `mypy src tests`, `pytest -q`
