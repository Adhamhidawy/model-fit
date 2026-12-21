"""model-fit's replay agent for Harbor: applies a patch produced on the host by a delegated agent (the user's own
Claude Code or Codex, under their own login) to /app, then stops. The task's own verifier then grades /app exactly
as it grades any other agent. This agent makes no model calls.

Loaded by Harbor's interpreter through PYTHONPATH (it imports only Harbor), as `mf_replay:ReplayAgent`, with
`--ak patch_file=<host path>`. An empty patch is applied as "no change" and graded like any other attempt.
"""
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

APPLIED = "MF_PATCH_APPLIED"


class PatchNotAppliedError(RuntimeError):
    pass


class ReplayAgent(BaseAgent):
    def __init__(self, logs_dir: Path, model_name: str | None = None, patch_file: str | None = None, **kwargs):
        super().__init__(logs_dir=logs_dir, model_name=model_name,
                         **{k: v for k, v in kwargs.items() if k in ("logger", "mcp_servers", "skills_dir", "extra_env")})
        if not patch_file:
            raise ValueError("ReplayAgent needs --ak patch_file=<path>")
        self._patch = Path(patch_file)

    @staticmethod
    def name() -> str:
        return "model-fit-replay"

    def version(self) -> str:
        return "1"

    async def setup(self, environment: BaseEnvironment) -> None:
        return

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await environment.upload_file(self._patch, "/tmp/mf.patch")
        r = await environment.exec(
            command=f"cd /app && if [ -s /tmp/mf.patch ]; then git apply --whitespace=nowarn /tmp/mf.patch; fi && echo {APPLIED}",
            timeout_sec=300)
        log = f"exit {r.return_code}\n--- stdout\n{r.stdout or ''}\n--- stderr\n{r.stderr or ''}\n"
        Path(self.logs_dir).mkdir(parents=True, exist_ok=True)
        (Path(self.logs_dir) / "replay.txt").write_text(log)
        if APPLIED not in (r.stdout or ""):
            raise PatchNotAppliedError(f"the host patch did not apply to /app: {(r.stderr or '')[-500:]}")
