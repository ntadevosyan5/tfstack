"""Terminal prompts. With use_defaults=True nothing is asked, so scripts and tests can drive tfstack."""

from __future__ import annotations

import builtins
from typing import Any, Callable, Dict, List, Optional

from .services import SERVICES, Field
from .spec import SpecError


def _parse_text(raw: str) -> str:
    return raw


def _parse_int(raw: str) -> int:
    return int(raw)


def _parse_bool(raw: str) -> bool:
    lowered = raw.lower()
    if lowered in ("y", "yes"):
        return True
    if lowered in ("n", "no"):
        return False
    raise ValueError(raw)


PARSERS: Dict[str, Callable[[str], Any]] = {"str": _parse_text, "int": _parse_int, "bool": _parse_bool}


class Prompter:
    def __init__(self, use_defaults: bool = False, ask=builtins.input, say=print):
        self.use_defaults = use_defaults
        self.ask = ask
        self.say = say

    def text(self, label: str, default: Optional[str], check: Optional[Callable[[Any], Optional[str]]]) -> str:
        return self._prompt(label, default, _parse_text, check, hint=default)

    def field(self, field: Field) -> Any:
        if field.kind == "bool":
            hint = "Y/n" if field.default else "y/N"
        else:
            hint = None if field.default is None else str(field.default)
        return self._prompt(field.prompt, field.default, PARSERS[field.kind], field.check, hint=hint)

    def choose_services(self) -> List[str]:
        if self.use_defaults:
            raise SpecError("--defaults needs --services, e.g. --services vpc,lambda")
        keys = list(SERVICES)
        self.say("Choose services by number (e.g. 1,3) or type 'all':")
        for number, key in enumerate(keys, start=1):
            self.say(f"  {number}) {SERVICES[key].label}")
        while True:
            raw = self.ask("> ").strip().lower()
            if raw == "all":
                return keys
            parts = [part.strip() for part in raw.split(",")]
            if all(part.isdigit() and 1 <= int(part) <= len(keys) for part in parts):
                return [keys[int(part) - 1] for part in parts]
            self.say(f"  enter numbers from 1 to {len(keys)}, or 'all'")

    def _prompt(self, label: str, default: Any, parse: Callable[[str], Any], check, hint: Optional[str]) -> Any:
        if self.use_defaults:
            if default is None:
                raise SpecError(f"--defaults cannot answer '{label}'; pass it as a flag")
            return default

        suffix = f" [{hint}]" if hint is not None else ""
        while True:
            raw = self.ask(f"{label}{suffix}: ").strip()
            if raw == "":
                if default is None:
                    self.say("  a value is required")
                    continue
                value = default
            else:
                try:
                    value = parse(raw)
                except ValueError:
                    self.say("  invalid input")
                    continue
            error = check(value) if check else None
            if error:
                self.say(f"  {error}")
                continue
            return value
