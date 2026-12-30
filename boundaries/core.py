"""Hold an agent to one task. The rules live here, in code, and never in the prompt."""

import json


class Blocked(Exception):
    """This call was refused. The agent may try something else."""


class Stopped(Exception):
    """The whole run is over. Nothing further is allowed."""


class Run:
    """One task for one signed-in user.

    `user` and `mode` come from your sign-in and scheduler, never from the model.
    """

    def __init__(self, policy, user, mode, task, tools, approve=None):
        if task not in policy["tasks"]:
            raise ValueError(f"unknown task: {task}")
        self.rules = policy["tasks"][task]
        if mode not in self.rules["modes"]:
            raise ValueError(f"{task} may not run in {mode} mode")
        if not isinstance(user, str) or not user or "/" in user or ".." in user:
            raise ValueError("user must be a plain ID")
        self.user, self.mode, self.tools, self.approve = user, mode, tools, approve
        self.steps, self.refused, self.changes, self.seen = 0, 0, {}, {}
        self.stopped, self.log = None, []

    def stop(self, reason):
        """A person, a monitor or a limit can end the run at any time."""
        self.stopped = self.stopped or reason

    def call(self, tool, args):
        """Run one tool call the model asked for, or refuse it."""
        try:
            self._limits(tool, args)
            try:
                self._allowed(tool, args)
            except Blocked:
                self.refused += 1
                if self.refused >= self.rules["max_refused"]:
                    self.stop("too many refused calls")
                raise
        except (Blocked, Stopped) as error:
            self.log.append({"user": self.user, "tool": tool, "result": type(error).__name__.lower(), "why": str(error)})
            raise
        # Recorded before it runs, so a crash still leaves evidence.
        self.log.append({"user": self.user, "tool": tool, "result": "allowed", "why": None})
        return self.tools[tool](user=self.user, **args)

    def _limits(self, tool, args):
        if self.stopped:
            raise Stopped(self.stopped)
        self.steps += 1
        if self.steps > self.rules["max_steps"]:
            self.stop("step limit reached")
        key = json.dumps([tool, args], sort_keys=True, default=str)
        self.seen[key] = self.seen.get(key, 0) + 1
        if self.seen[key] > self.rules["max_repeats"]:
            self.stop("same call repeated")
        if self.stopped:
            raise Stopped(self.stopped)

    def _allowed(self, tool, args):
        rule = self.rules["tools"].get(tool)
        if rule is None or tool not in self.tools:
            raise Blocked(f"{tool} is not part of this task")
        if not isinstance(args, dict):
            raise Blocked("arguments must be an object")
        if "user" in args:
            raise Blocked("the model may not choose the user")
        unknown = set(args) - set(rule["args"])
        missing = set(rule["args"]) - set(args)
        if unknown or missing:
            raise Blocked(f"wrong arguments: {', '.join(sorted(unknown | missing))}")
        for name, limit in rule["args"].items():
            self._argument(name, args[name], limit)
        if not rule.get("changes"):
            return
        done = self.changes.get(tool, 0)
        if done >= rule["max_changes"]:
            raise Blocked(f"{tool} already used {done} times")
        if self.mode == "autonomous":
            if not rule.get("unattended"):
                raise Blocked(f"{tool} needs a person")
        elif not self.approve or self.approve(tool, json.loads(json.dumps(args))) is not True:
            raise Blocked(f"{tool} was not approved")
        self.changes[tool] = done + 1

    def _argument(self, name, value, limit):
        if "starts_with" in limit:
            prefix = limit["starts_with"].replace("{user}", self.user)
            if not isinstance(value, str) or not value.startswith(prefix) or ".." in value:
                raise Blocked(f"{name} is outside {prefix}")
        elif "max" in limit:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= limit["max"]:
                raise Blocked(f"{name} must be between 0 and {limit['max']}")
        elif "one_of" in limit:
            if value not in limit["one_of"]:
                raise Blocked(f"{name} is not an allowed value")
        elif "max_length" in limit:
            if not isinstance(value, str) or len(value) > limit["max_length"]:
                raise Blocked(f"{name} is not text, or is too long")
        else:
            raise ValueError(f"no limit set for argument {name}")
