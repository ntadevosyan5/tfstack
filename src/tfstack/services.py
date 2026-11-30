"""The catalogue of AWS services tfstack can generate.

Each service declares its options (`fields`) and the other services it needs
(`requires`), as a function of its own options. render.py turns the configured
services into Terraform.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from .checks import (
    check_api_auth,
    check_audience,
    check_az_count,
    check_bool,
    check_cidr,
    check_https_url,
    check_positive_int,
    check_runtime,
)


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # "str", "int" or "bool": decides how a terminal answer is parsed
    default: object
    prompt: str
    check: Callable[[object], Optional[str]]
    # Asked and validated only when this returns True for the options answered so far.
    when: Optional[Callable[[dict], bool]] = None

    def applies(self, config: dict) -> bool:
        return self.when is None or self.when(config)


def _jwt(config: dict) -> bool:
    return config.get("auth") == "jwt"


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
                "Create NAT Gateways? (billed hourly: one in total outside prod, one per AZ in prod)",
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
        fields=(
            Field("auth", "str", "none", "Authorization (none, jwt or iam)", check_api_auth),
            Field("jwt_issuer", "str", None, "JWT issuer URL", check_https_url, when=_jwt),
            Field("jwt_audience", "str", None, "JWT audience (comma-separated client IDs)", check_audience, when=_jwt),
            Field("throttle_rate", "int", 100, "Throttling: steady requests per second", check_positive_int),
            Field("throttle_burst", "int", 50, "Throttling: burst limit", check_positive_int),
        ),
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
    raw = raw or {}
    config: dict = {}
    for field in SERVICES[key].fields:
        if field.applies(config):
            config[field.name] = raw.get(field.name, field.default)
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
    for name in raw or {}:
        if name not in config:
            return f"option '{name}' does not apply with these settings"
    for name, field in known.items():
        if name not in config:
            continue
        if config[name] is None:
            return f"'{name}' is required"
        error = field.check(config[name])
        if error:
            return f"'{name}': {error}"
    return None
