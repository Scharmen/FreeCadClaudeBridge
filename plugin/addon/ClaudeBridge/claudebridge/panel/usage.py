"""Real token usage, plan limits and model names, from Claude Code's stream-json events.

Pure Python, no Qt, so it is unit-tested. Claude Code reports per API call the context it sent
(message_start) and the tokens it wrote including thinking (message_delta), the context window
and cost with the turn's result, and the subscription's usage windows in rate_limit_event.
"""

from __future__ import annotations

import re
import time
from typing import Any

WINDOW_LABELS = {"five_hour": ("5 h", "5-hour limit"), "seven_day": ("week", "Weekly limit"),
                 "seven_day_opus": ("Opus week", "Weekly Opus limit"),
                 "seven_day_sonnet": ("Sonnet week", "Weekly Sonnet limit")}
WARN, CRITICAL = 0.8, 0.95


def short(n: float) -> str:
    """950, 1k, 12.3k, 1M, 1.25M."""
    n = float(n)
    if n < 1000:
        return f"{n:.0f}"
    if n < 1_000_000:
        return f"{n / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    return f"{n / 1_000_000:.2f}".rstrip("0").rstrip(".") + "M"


def _when(ts: float, now: float) -> str:
    t, today = time.localtime(ts), time.localtime(now)
    return time.strftime("%H:%M" if t.tm_yday == today.tm_yday and t.tm_year == today.tm_year else "%a %H:%M", t)


class Usage:
    def __init__(self, saved: dict[str, Any] | None = None) -> None:
        saved = saved or {}
        self.windows: dict[str, dict[str, Any]] = dict(saved.get("windows") or {})
        self.seen_at = float(saved.get("seen_at") or 0)
        self.windows_by_model: dict[str, int] = dict(saved.get("context_windows") or {})
        self.model = ""
        self.context = 0
        self.cost: float | None = None
        self._out: dict[str, int] = {}
        self._thinking: dict[str, int] = {}
        self._models: list[str] = []

    def save(self) -> dict[str, Any]:
        return {"windows": self.windows, "seen_at": self.seen_at, "context_windows": self.windows_by_model}

    def start_turn(self) -> None:
        self._out, self._thinking, self._models, self.cost = {}, {}, [], None

    @property
    def turn_output(self) -> int:
        return sum(self._out.values())

    @property
    def turn_thinking(self) -> int:
        return sum(self._thinking.values())

    def on_event(self, ev: dict[str, Any], now: float | None = None) -> None:
        kind = ev.get("kind")
        if kind == "usage":
            msg = ev.get("message") or "?"
            self._out[msg] = max(self._out.get(msg, 0), int(ev.get("output") or 0))
            self._thinking[msg] = max(self._thinking.get(msg, 0), int(ev.get("thinking") or 0))
            if ev.get("context"):
                self.context = int(ev["context"])
            if ev.get("model"):
                self.model = ev["model"]
                if self.model not in self._models:
                    self._models.append(self.model)
        elif kind == "rate_limit" and ev.get("windows"):
            self.windows = dict(ev["windows"])
            self.seen_at = time.time() if now is None else now
        elif kind == "result":
            for model, mu in (ev.get("model_usage") or {}).items():
                if isinstance(mu, dict) and mu.get("contextWindow"):
                    self.windows_by_model[model] = int(mu["contextWindow"])
            if ev.get("cost_usd") is not None:
                self.cost = float(ev["cost_usd"])

    def turn_models(self, models: list[dict[str, Any]]) -> str:
        """The model or models that really answered in this turn, by exact name."""
        return ", ".join(dict.fromkeys(model_name(m, models) for m in self._models))

    def context_window(self) -> int | None:
        return self.windows_by_model.get(self.model)

    def turn_text(self) -> str:
        """Tokens Claude wrote this turn (thinking included) and how full the context is."""
        parts = []
        if self.turn_output:
            text = f"{short(self.turn_output)} tokens"
            if self.turn_thinking:
                text += f" ({short(self.turn_thinking)} thinking)"
            parts.append(text)
        if self.context:
            window = self.context_window()
            parts.append(f"context {short(self.context)} of {short(window)} ({100 * self.context / window:.0f} %)"
                         if window else f"context {short(self.context)}")
        return " · ".join(parts)

    def _live(self, now: float) -> list[tuple[str, dict[str, Any]]]:
        return [(name, w) for name, w in self.windows.items()
                if isinstance(w, dict) and w.get("utilization") is not None and float(w.get("resets_at") or 0) > now]

    def limits_text(self, now: float | None = None) -> str:
        """Plan usage, e.g. '5 h 85 % · week 44 %'; windows that have reset since are left out."""
        now = time.time() if now is None else now
        return " · ".join(f"{WINDOW_LABELS.get(n, (n, n))[0]} {100 * float(w['utilization']):.0f} %"
                          for n, w in self._live(now))

    def limits_tooltip(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        lines = [f"{WINDOW_LABELS.get(n, (n, n))[1]}: {100 * float(w['utilization']):.0f} % used, resets "
                 f"{_when(float(w['resets_at']), now)}" for n, w in self._live(now)]
        if lines and self.seen_at:
            lines.append(f"As reported by Claude with the last answer ({_when(self.seen_at, now)}).")
        return "\n".join(lines)

    def level(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        top = max((float(w["utilization"]) for _, w in self._live(now)), default=0.0)
        return "critical" if top >= CRITICAL else "warn" if top >= WARN else "ok"


ANY_MODEL_ID = re.compile(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)")        # also inside other platforms' IDs


def exact_name(model_id: Any) -> str | None:
    """'Opus 5.6' of 'claude-opus-5-6' or 'us.anthropic.claude-opus-5-6-v1:0'; None if the ID names no version."""
    m = ANY_MODEL_ID.search(str(model_id or ""))
    return f"{m[1].capitalize()} {m[2]}{'.' + m[3] if m[3] else ''}" if m else None


def _label(m: dict[str, Any]) -> str:
    """A list entry's name with its exact version. Claude Code may list only "Opus" or "Default"."""
    label = str(m.get("displayName") or m.get("value") or "").replace(" (recommended)", "")
    exact = exact_name(m.get("resolvedModel"))
    if not exact:
        described = re.match(r"\s*([A-Z][a-z]+ \d+(?:\.\d+)?)\s*·", str(m.get("description") or ""))
        exact = described[1] if described else None
    if not exact or re.search(re.escape(exact) + r"(?![.\d])", label):
        return label
    family = exact.split()[0]
    named = re.sub(rf"\b{family}\b(?! \d)", exact, label, count=1)
    return named if named != label else f"{label} · {exact}"


def model_name(model_id: str, models: list[dict[str, Any]]) -> str:
    """A model id's display name ('claude-opus-5-5' -> 'Opus 5.5'), or the id."""
    for m in models:
        if m.get("value") != "default" and m.get("resolvedModel") == model_id and m.get("displayName"):
            return _label(m)
    exact = exact_name(model_id)
    return (exact + (" (1M context)" if "[1m]" in model_id else "")) if exact else model_id


def model_items(models: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """(label, value, tooltip) per model; every label says which version it is."""
    out = []
    for m in models:
        tip = str(m.get("description") or "")
        resolved = m.get("resolvedModel")
        if resolved:
            tip = (tip + "\n" if tip else "") + f"Model ID: {resolved}"
        out.append((_label(m), str(m.get("value") or ""), tip))
    return out


def picture_line(paths: list[str]) -> str:
    """Asks Claude to check the finished model against the user's pictures."""
    if not paths:
        return ""
    files = "; ".join(paths)
    return (f"[Pictures attached, saved at: {files}. Before modelling, read their details with study_picture "
            "(shadows, raised or recessed) and model every one. When the model is built, "
            "call compare_to_picture with each picture from the matching view, list every difference "
            "(missing parts, proportions, details, colors), fix them and check again before you answer.]")



def read_profile() -> dict[str, Any]:
    """The account profile Claude Code keeps in its global config (it refreshes it itself). Its
    organizationType follows a plan change right away, unlike the login token's subscriptionType."""
    import json
    import os

    base = os.environ.get("CLAUDE_CONFIG_DIR")
    path = os.path.join(base, ".claude.json") if base else os.path.join(os.path.expanduser("~"), ".claude.json")
    try:
        with open(path, encoding="utf-8") as f:
            account = json.load(f).get("oauthAccount")
    except (OSError, ValueError, AttributeError):
        return {}
    return account if isinstance(account, dict) else {}


PLAN_NAMES = {"claude_max": "Claude Max", "claude_pro": "Claude Pro", "claude_team": "Claude Team",
              "claude_enterprise": "Claude Enterprise", "max": "Claude Max", "pro": "Claude Pro",
              "team": "Claude Team", "enterprise": "Claude Enterprise"}


def plan_name(profile: dict[str, Any], token_type: str | None = None) -> str | None:
    """"Claude Max 5x" from the profile; else the plan the login token names; None when neither says."""
    import re

    org = str(profile.get("organizationType") or "").lower()
    name = PLAN_NAMES.get(org)
    if name:
        tier = re.search(r"(\d+x)$", str(profile.get("organizationRateLimitTier") or ""))
        return f"{name} {tier[1]}" if tier and name == "Claude Max" else name
    if token_type:
        return PLAN_NAMES.get(token_type.lower(), token_type)
    return None


# The newest model of each family. Claude Code's own list wins; this fills the gap while it lags behind.
CURRENT_MODELS = (("claude-opus-5-6", "Opus 5.6", "Best for everyday, complex tasks"),
                  ("claude-sonnet-5-6", "Sonnet 5.6", "Efficient for routine tasks"),
                  ("claude-fable-5-2", "Fable 5.2", "Most capable for your hardest and longest-running tasks"),
                  ("claude-haiku-5-5", "Haiku 5.5", "Fastest for quick answers"))
MODEL_ID = re.compile(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?(?:\[1m\])?")


def _version(model_id: Any) -> tuple[str, tuple[int, int]] | None:
    """('opus', (5, 6)) of 'claude-opus-5-6'; None for anything else (other platforms' IDs)."""
    m = MODEL_ID.fullmatch(str(model_id or ""))
    return (m.group(1), (int(m.group(2)), int(m.group(3) or 0))) if m else None


def with_current(models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Claude Code's list, plus the current model of a family it only knows an older version of. An older
    Claude Code runs a newer model when it gets the full ID. Default is the newest Opus."""
    newest: dict[str, tuple[int, int]] = {}
    for m in models:
        found = _version(m.get("resolvedModel"))
        if found:
            newest[found[0]] = max(newest.get(found[0], (0, 0)), found[1])
    extra = []
    for model_id, name, what in CURRENT_MODELS:
        family, version = _version(model_id) or ("", (0, 0))
        if family in newest and newest[family] < version:
            extra.append({"value": model_id, "resolvedModel": model_id, "displayName": name,
                          "description": f"{what}\nYour Claude Code does not list it yet; `claude update` in a "
                                         "terminal brings the short names up to date.",
                          "supportsEffort": True, "supportedEffortLevels": ["low", "medium", "high", "xhigh", "max"]})
    at = next((i + 1 for i, m in enumerate(models) if m.get("value") == "default"), 0)
    return _default_opus([*models[:at], *extra, *models[at:]])


def _default_opus(models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Default stands for the newest Opus, started by its ID: without one Claude Code takes the model it knows.
    An account or platform without that Opus keeps Claude Code's own default."""
    found = [(v[1], "[1m]" not in m["resolvedModel"], i) for i, m in enumerate(models)
             if m.get("value") != "default" and (v := _version(m.get("resolvedModel"))) and v[0] == "opus"]
    if not found:
        return models
    opus = models[max(found)[2]]
    default = {**{k: v for k, v in opus.items() if k != "value"}, "value": "default", "displayName": "Default",
               "runs": opus["resolvedModel"]}
    return [default if m.get("value") == "default" else m for m in models]


def model_to_start(chosen: str | None, models: list[dict[str, Any]]) -> str | None:
    """What Claude Code is told to run for a choice in the list; None leaves it to Claude Code."""
    if chosen and chosen != "default":
        return chosen
    return next((m.get("runs") for m in models if m.get("value") == "default"), None)


def first_models(saved: str) -> list[dict[str, Any]]:
    """The list until Claude Code has sent its own: the current models by ID. The saved choice stays in it,
    or the first message would go to another model than the one picked."""
    out: list[dict[str, Any]] = [{"value": "default", "displayName": "Default"}]
    out += [{"value": i, "resolvedModel": i, "displayName": name, "description": what}
            for i, name, what in CURRENT_MODELS]
    if all(m["value"] != saved for m in out):
        exact = exact_name(saved)
        out.append({"value": saved, "resolvedModel": saved, "displayName": exact} if exact else
                   {"value": saved, "displayName": f"{saved.capitalize()} (latest)",
                    "description": "Which version this is shows here as soon as Claude Code has sent its model list"})
    return _default_opus(out)


def listed_value(saved: str, models: list[dict[str, Any]]) -> str:
    """The list's entry for a saved choice: itself, or the alias that now stands for the same model."""
    if any(m.get("value") == saved for m in models):
        return saved
    return next((str(m["value"]) for m in models if m.get("resolvedModel") == saved and m.get("value") != "default"),
                saved)


def new_models(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[str]:
    """Display names of models in `new` that `old` did not list (none when there was no list before)."""
    if not old:
        return []
    known = {str(m.get("value")) for m in old}
    return [str(m.get("displayName") or m.get("value")) for m in new if str(m.get("value")) not in known]


def should_compact(context: int, threshold_k: float) -> bool:
    """Compact the conversation once its context passes the threshold (thousands of tokens; 0 = never)."""
    return threshold_k > 0 and context >= threshold_k * 1000
