"""infra.yaml: the one file that describes a stack. Everything generated comes from it."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from .checks import check_env, check_project, check_region
from .services import SERVICES, requirements, validate_service

SPEC_FILE = "infra.yaml"
SPEC_VERSION = 1


class SpecError(ValueError):
    """infra.yaml is missing, malformed, or describes a stack that cannot be built."""


def new_spec(project: str, env: str, region: str, services: Dict[str, Optional[dict]]) -> dict:
    return {
        "version": SPEC_VERSION,
        "project": project,
        "env": env,
        "region": region,
        "services": services,
    }


def validate_spec(spec: Any) -> None:
    if not isinstance(spec, dict):
        raise SpecError(f"{SPEC_FILE} must contain a mapping")
    if spec.get("version") != SPEC_VERSION:
        raise SpecError(f"unsupported version {spec.get('version')!r}, expected {SPEC_VERSION}")

    for key, check in (("project", check_project), ("env", check_env), ("region", check_region)):
        error = check(spec.get(key))
        if error:
            raise SpecError(f"'{key}': {error}")

    services = spec.get("services")
    if not isinstance(services, dict) or not services:
        raise SpecError("'services' must list at least one service")

    for key, raw in services.items():
        if key not in SERVICES:
            raise SpecError(f"unknown service '{key}' (known: {', '.join(SERVICES)})")
        if raw is not None and not isinstance(raw, dict):
            raise SpecError(f"'{key}' must be a mapping of options")
        error = validate_service(key, raw)
        if error:
            raise SpecError(f"{key}: {error}")

    for key, raw in services.items():
        missing = [dep for dep in requirements(key, raw) if dep not in services]
        if missing:
            raise SpecError(f"'{key}' needs {', '.join(missing)}: add it to the spec")


def load_spec(directory: Path) -> dict:
    path = Path(directory) / SPEC_FILE
    if not path.exists():
        raise SpecError(f"{SPEC_FILE} not found in {directory}. Run `tfstack init` first.")
    try:
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SpecError(f"{path} is not valid YAML: {exc}") from exc
    validate_spec(spec)
    return spec


def save_spec(directory: Path, spec: dict) -> None:
    validate_spec(spec)  # nothing is written unless the spec is valid
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True)
    (directory / SPEC_FILE).write_text(text, encoding="utf-8")
