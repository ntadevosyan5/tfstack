"""Command-line interface: tfstack init | add | remove | generate | check."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from .checks import check_env, check_project, check_region
from .prompts import Prompter
from .render import render_generated, seed_files
from .services import SERVICES, dependents, requirements
from .spec import SPEC_FILE, SpecError, load_spec, new_spec, save_spec


def configure_services(prompter: Prompter, services: Dict[str, Optional[dict]], names: List[str]) -> None:
    """Ask for the options of each named service, then of whatever it requires."""
    queue = list(names)
    while queue:
        key = queue.pop(0)
        if key in services:
            continue
        config: dict = {}
        for field in SERVICES[key].fields:
            if field.applies(config):
                config[field.name] = prompter.field(field)
        services[key] = config
        for dep in requirements(key, config):
            if dep not in services and dep not in queue:
                prompter.say(f"  + {dep} (required by {key})")
                queue.append(dep)


def write_stack(directory: Path, spec: dict, say) -> None:
    """Rewrite tfstack-owned files; create user-owned seed files only where they are missing."""
    directory.mkdir(parents=True, exist_ok=True)
    generated = render_generated(spec)
    for name, content in generated.items():
        (directory / name).write_text(content, encoding="utf-8")
    for name, content in seed_files(spec).items():
        target = directory / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
    say(f"Generated {len(generated)} files from {SPEC_FILE}.")


def cmd_init(args, directory: Path, prompter: Prompter) -> None:
    if (directory / SPEC_FILE).exists() and not args.force:
        raise SpecError(f"{SPEC_FILE} already exists in {directory}; use --force to replace it")

    project = args.project or prompter.text("Project name (e.g. shop-api)", None, check_project)
    env = args.env or prompter.text("Environment", "dev", check_env)
    region = args.region or prompter.text("AWS region", "eu-central-1", check_region)

    if args.services:
        names = [name.strip() for name in args.services.split(",") if name.strip()]
    else:
        names = prompter.choose_services()
    unknown = [name for name in names if name not in SERVICES]
    if unknown:
        raise SpecError(f"unknown service(s): {', '.join(unknown)}")

    services: Dict[str, Optional[dict]] = {}
    configure_services(prompter, services, names)
    spec = new_spec(project, env, region, services)
    save_spec(directory, spec)
    write_stack(directory, spec, prompter.say)
    prompter.say(f"Next: cd {directory} && terraform init && terraform plan")


def cmd_add(args, directory: Path, prompter: Prompter) -> None:
    spec = load_spec(directory)
    services = spec["services"]
    if args.service in services:
        raise SpecError(f"'{args.service}' is already in {SPEC_FILE}")
    configure_services(prompter, services, [args.service])
    save_spec(directory, spec)
    write_stack(directory, spec, prompter.say)


def cmd_remove(args, directory: Path, prompter: Prompter) -> None:
    spec = load_spec(directory)
    services = spec["services"]
    if args.service not in services:
        raise SpecError(f"'{args.service}' is not in {SPEC_FILE}")
    blocking = dependents(args.service, services)
    if blocking:
        raise SpecError(
            f"cannot remove '{args.service}': {', '.join(blocking)} depends on it; remove those first"
        )
    del services[args.service]
    save_spec(directory, spec)
    write_stack(directory, spec, prompter.say)
    prompter.say("Run `terraform plan` to review what will be destroyed.")


def cmd_generate(directory: Path, prompter: Prompter) -> None:
    write_stack(directory, load_spec(directory), prompter.say)


def cmd_check(directory: Path, prompter: Prompter) -> int:
    load_spec(directory)
    terraform = shutil.which("terraform")
    if terraform is None:
        raise SpecError("terraform is not on PATH; install it to run checks")
    steps = (
        ["fmt", "-check", "-recursive"],
        ["init", "-backend=false", "-input=false"],
        ["validate"],
    )
    for step in steps:
        result = subprocess.run([terraform, *step], cwd=directory, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"terraform {' '.join(step)} failed:\n{result.stdout}{result.stderr}", file=sys.stderr)
            return 1
        prompter.say(f"ok: terraform {' '.join(step)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tfstack", description="Generate and evolve AWS Terraform stacks.")
    parser.add_argument("-C", "--dir", default=".", help="project directory (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="create infra.yaml and generate the stack")
    init.add_argument("--project", help="project name, e.g. shop-api")
    init.add_argument("--env", help="environment name (default: dev)")
    init.add_argument("--region", help="AWS region (default: eu-central-1)")
    init.add_argument("--services", help="comma-separated services, e.g. vpc,lambda,apigw,s3")
    init.add_argument("--defaults", action="store_true", help="accept defaults instead of prompting")
    init.add_argument("--force", action="store_true", help="replace an existing infra.yaml")

    add = commands.add_parser("add", help="add a service to infra.yaml and regenerate")
    add.add_argument("service", choices=list(SERVICES))
    add.add_argument("--defaults", action="store_true", help="accept defaults instead of prompting")

    remove = commands.add_parser("remove", help="remove a service from infra.yaml and regenerate")
    remove.add_argument("service", choices=list(SERVICES))

    commands.add_parser("generate", help="regenerate tfstack-owned files from infra.yaml")
    commands.add_parser("check", help="run terraform fmt -check, init and validate")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    directory = Path(args.dir)
    prompter = Prompter(use_defaults=getattr(args, "defaults", False))
    try:
        if args.command == "init":
            cmd_init(args, directory, prompter)
        elif args.command == "add":
            cmd_add(args, directory, prompter)
        elif args.command == "remove":
            cmd_remove(args, directory, prompter)
        elif args.command == "generate":
            cmd_generate(directory, prompter)
        elif args.command == "check":
            return cmd_check(directory, prompter)
        return 0
    except SpecError as exc:
        print(f"tfstack: error: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\ntfstack: aborted", file=sys.stderr)
        return 130
