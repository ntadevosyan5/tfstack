"""Value checks shared by the spec loader and the terminal prompts.

Each check returns an error message, or None when the value is acceptable.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Optional


def check_project(value: Any) -> Optional[str]:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]{1,18}[a-z0-9]", value):
        return "3-20 characters: lowercase letters, digits and hyphens, starting with a letter"
    return None


def check_env(value: Any) -> Optional[str]:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9]{2,10}", value):
        return "2-10 characters: lowercase letters or digits"
    return None


def check_region(value: Any) -> Optional[str]:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z]{2}(-[a-z]+)+-\d", value):
        return "expected an AWS region such as eu-central-1"
    return None


def check_cidr(value: Any) -> Optional[str]:
    try:
        network = ipaddress.ip_network(str(value), strict=True)
    except ValueError:
        return "expected an IPv4 network such as 10.0.0.0/16 (the network address, not a host)"
    if network.version != 4 or not 16 <= network.prefixlen <= 24:
        return "IPv4 prefix must be between /16 and /24"
    return None


def check_runtime(value: Any) -> Optional[str]:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z]+[0-9][a-z0-9.]*", value):
        return "expected a runtime such as python3.12 or nodejs20.x"
    return None


def check_az_count(value: Any) -> Optional[str]:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 3:
        return "must be a whole number from 1 to 3"
    return None


def check_bool(value: Any) -> Optional[str]:
    return None if isinstance(value, bool) else "must be true or false"


def check_positive_int(value: Any) -> Optional[str]:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 10000:
        return "must be a whole number from 1 to 10000"
    return None


API_AUTH_MODES = ("none", "jwt", "iam")


def check_api_auth(value: Any) -> Optional[str]:
    return None if value in API_AUTH_MODES else f"must be one of: {', '.join(API_AUTH_MODES)}"


def check_https_url(value: Any) -> Optional[str]:
    if not isinstance(value, str) or not re.fullmatch(r"https://[^\s\"]+", value):
        return "expected an https:// URL, e.g. https://cognito-idp.<region>.amazonaws.com/<pool-id>"
    return None


def check_audience(value: Any) -> Optional[str]:
    if not isinstance(value, str) or not [part for part in value.split(",") if part.strip()]:
        return "expected one or more comma-separated audiences (client IDs)"
    if '"' in value:
        return "must not contain quotes"
    return None
