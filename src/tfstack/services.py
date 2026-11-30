"""The catalogue of AWS services tfstack can generate.

Each service declares its options (`fields`) and the other services it needs
(`requires`), as a function of its own options. render.py turns the configured
services into Terraform.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from .checks import check_az_count, check_bool, check_cidr, check_runtime


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # "str", "int" or "bool": decides how a terminal answer is parsed
    default: object
    prompt: str
    check: Callable[[object], Optional[str]]


@dataclass(frozen=True)
class Service:
    key: str
    label: str
    fields: Tuple[Field, ...]
    requires: Callable[[dict], List[str]]


def _nothing(config: dict) -> List[str]:
    return []


def _lambda_requires(config: dict) -> List[str]:
    return ["vpc"] if config.get("in_vpc") else []


def _apigw_requires(config: dict) -> List[str]:
    return ["lambda"]


SERVICES: Dict[str, Service] = {
    "vpc": Service(
        key="vpc",
        label="VPC: network with public and private subnets",
        fields=(
            Field("cidr", "str", "10.0.0.0/16", "VPC CIDR", check_cidr),
            Field("az_count", "int", 2, "Availability zones (1-3)", check_az_count),
            Field(
                "nat",
                "bool",
                False,
                "Create a NAT Gateway? (billed hourly; private subnets need it for internet egress)",
                check_bool,
            ),
        ),
        requires=_nothing,
    ),
    "lambda": Service(
        key="lambda",
        label="Lambda: serverless function",
        fields=(
            Field("runtime", "str", "python3.12", "Runtime", check_runtime),
            Field(
                "in_vpc",
                "bool",
                False,
                "Run inside the VPC? (then it needs NAT to reach the internet)",
                check_bool,
            ),
        ),
        requires=_lambda_requires,
    ),
    "apigw": Service(
        key="apigw",
        label="API Gateway: HTTP API in front of the Lambda function",
        fields=(),
        requires=_apigw_requires,
    ),
    "s3": Service(
        key="s3",
        label="S3: bucket with all public access blocked",
        fields=(Field("versioning", "bool", True, "Enable versioning?", check_bool),),
        requires=_nothing,
    ),
}


def effective_config(key: str, raw: Optional[dict]) -> dict:
    """The service's options with defaults filled in."""
    config = {field.name: field.default for field in SERVICES[key].fields}
    config.update(raw or {})
    return config


def requirements(key: str, raw: Optional[dict]) -> List[str]:
    """Services that `key` needs, given its options."""
    return SERVICES[key].requires(effective_config(key, raw))


def dependents(key: str, services: Dict[str, Optional[dict]]) -> List[str]:
    """Services in the spec that need `key`."""
    return [name for name, raw in services.items() if key in requirements(name, raw)]


def validate_service(key: str, raw: Optional[dict]) -> Optional[str]:
    """Error message for a service's options, or None when they are valid."""
    known = {field.name: field for field in SERVICES[key].fields}
    for name in raw or {}:
        if name not in known:
            return f"unknown option '{name}'"
    config = effective_config(key, raw)
    for name, field in known.items():
        error = field.check(config[name])
        if error:
            return f"'{name}': {error}"
    return None
