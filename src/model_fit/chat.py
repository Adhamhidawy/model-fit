"""model-fit's own chat: the same skill that drives model-fit inside Claude Code, Codex, OpenCode, and Antigravity, run
inside mini-swe-agent's interactive interface with a cheap driver model (DeepSeek V4.1 Flash 1214 on DeepSeek's own
endpoint, through the user's OpenRouter key).

How it behaves:
  - The person types anything; the driver answers and runs model-fit commands for them.
  - Free commands (doctor, models, mine, build, gate, init, results) run without asking, and only as one plain model-fit
    command: a second command, a pipe, a redirect, a variable, a quote, or a line break makes it wait. Everything else
    (price, run, text, review, install, auth, and any command that is not model-fit) waits for the person to press Enter
    (mini-swe-agent's confirm mode).
  - When the driver needs the person, it ends its turn; whatever the person types comes back as its next message.
  - The driver's own spending stops at --cost-limit (default $0.50 per chat).
"""
import os
import sys
from datetime import datetime, timezone

from . import keys, paths, registry

# mini-swe-agent tests these with re.match, which only anchors the start, so each pattern must cover the whole command
# (\Z). An argument is made of characters the shell gives no meaning to, and the options that name a file to write or
# read (--out, --instruction-file) are left to the person.
FREE = (r"\s*echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\s*\Z",  # ending a turn to talk to the person
        r"\s*model-fit (?:doctor|models|mine|build|gate|init|results)"
        r"(?: +(?!--(?:out|instruction-file)\b)[\w@.,:/+~=-]+)*\s*\Z")

CHAT_RULES = """

## You are model-fit's own chat

You run inside model-fit's chat (mini-swe-agent) in the person's terminal, not inside another AI tool. These rules
replace anything above about slash commands or how the host shows messages.

- Every reply runs exactly one bash command.
- To talk to the person (a question, a short explanation, the results), write your message in plain words, then run
  exactly `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` as the command. Their answer comes back as your next message.
- Commands that cost money, record an approval, or write files (model-fit price, run, text, review) wait for the person
  to press Enter. Before you run one, say what it does and what it costs.
- Run one plain model-fit command at a time: no pipes, `&&`, redirects, quotes, or variables. Those wait for Enter too.
- Run only model-fit commands. If something else seems needed, explain why and ask first.
"""


def skill_text() -> str:
    text = (paths.DATA / "skill" / "SKILL.md").read_text()
    if text.startswith("---"):
        text = text.split("---", 2)[2]  # drop the frontmatter: it is for tools that load skills
    return text.strip() + CHAT_RULES


def driver_config(model_key: str) -> dict:
    spec = registry.resolve(model_key)
    if spec["kind"] != "openrouter":
        raise SystemExit(f"the chat's driver must be an OpenRouter model (got {model_key})")
    kw = {"max_tokens": 16000}
    if spec["provider"]:
        kw["provider"] = {"only": [spec["provider"]], "allow_fallbacks": False}
    if spec["effort"]:
        kw["reasoning"] = {"effort": spec["effort"]}
    return {"model_class": "openrouter", "model_name": spec["id"], "cost_tracking": "ignore_errors", "model_kwargs": kw}


def start(model_key: str | None = None, cost_limit: float = 0.5, first_message: str | None = None):
    key, source = keys.get_key()
    if not key:
        raise SystemExit("The chat runs on a cheap model through your OpenRouter key: run `model-fit auth` first.\n"
                         "Inside Claude Code, Codex, OpenCode, or Antigravity you don't need a key: run `model-fit install` "
                         "and use model-fit from there.")
    model_key = model_key or registry.cheap_model()
    os.environ["OPENROUTER_API_KEY"] = key  # this process only; never written to a file
    from minisweagent.agents.interactive import InteractiveAgent
    from minisweagent.config import builtin_config_dir, get_config_from_spec
    from minisweagent.environments import get_environment
    from minisweagent.exceptions import Submitted
    from minisweagent.models import get_model
    from minisweagent.utils.serialize import recursive_merge

    class ChatAgent(InteractiveAgent):
        """mini-swe-agent's interactive agent with chat wording: the driver's finished turn is a reply to the person."""

        def _check_for_new_task_or_submit(self, e: Submitted):
            if self.config.confirm_exit:
                msg = "[bold green]Your reply[/bold green] ([bold]Enter[/bold] to finish, [bold]/h[/bold] for commands)\n[bold yellow]>[/bold yellow] "
                reply = self._prompt_and_handle_slash_commands(msg).strip()
                if reply == "/u":
                    self._interrupt("Switched to human mode.")
                elif reply in self._MODE_COMMANDS_MAPPING:
                    return self._check_for_new_task_or_submit(e)
                elif reply:
                    self._interrupt(f"The person replied: {reply}", itype="UserNewTask")
            raise e

    base = get_config_from_spec(str(builtin_config_dir / "mini.yaml"))
    out = paths.home() / "chats" / datetime.now(timezone.utc).strftime("chat-%Y%m%d-%H%M%S.traj.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    config = recursive_merge(base, {
        "agent": {"system_template": skill_text(), "instance_template": "{{task}}", "mode": "confirm",
                  "whitelist_actions": list(FREE), "cost_limit": cost_limit, "step_limit": 0, "confirm_exit": True,
                  "output_path": str(out)},
        "model": driver_config(model_key),
        # A run takes minutes; mini's default is 30 s. The commands the driver runs don't get the key: model-fit reads it
        # from the keychain itself. (A key the person set in their own shell is passed on: model-fit has no other copy.)
        "environment": {"cwd": os.getcwd(), "timeout": 4 * 3600,
                        "env": {"OPENROUTER_API_KEY": ""} if source == "keychain" else {}},
    })
    model = get_model(config=config["model"])
    env = get_environment(config["environment"], default_type="local")
    agent = ChatAgent(model, env, **config["agent"])
    print("model-fit chat: a cheap model drives model-fit for you. Free steps run on their own; anything that costs money "
          f"waits for your Enter. The chat itself stops at ${cost_limit:.2f}.", file=sys.stderr)
    agent.run(first_message or "Start: in a few short lines, tell the person what model-fit is and how it works, then ask "
                                "which models they want to compare and on what: their own repository, or the demo pack.")
    return out
