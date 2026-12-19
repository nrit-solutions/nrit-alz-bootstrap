#!/usr/bin/env python3
"""Offline check that scripts/create-backend.sh tags what it creates, with az and curl stubbed."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "create-backend.sh"
SCALARS = """
management_subscription_id = "00000000-0000-0000-0000-000000000000"
location                   = "westeurope"
location_short             = "weu"
"""
TAGS = """
tags = { Owner = "team a" # comment
  "cost-center" = "a=b" }
"""
EXPECTED = ["Owner=team a", "cost-center=a=b"]
AZ = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["AZ_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
exists = os.environ["EXISTS"] == "true"
if args[:2] == ["group", "exists"]:
    print(os.environ["EXISTS"])
elif args[:2] == ["provider", "show"]:
    print("Registered")
elif args[:3] == ["storage", "account", "show"] and "--query" not in args and not exists:
    sys.exit(3)
"""


def tags_per_command(tfvars, exists):
    """The tags each az command receives, for the commands that can set them."""
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        for name, content in {"az": AZ, "curl": "#!/bin/sh\necho 192.0.2.1\n"}.items():
            (directory / name).write_text(content)
            (directory / name).chmod(0o755)
        (directory / "customer.tfvars").write_text(tfvars)
        env = os.environ | {
            "PATH": f"{directory}:{os.environ['PATH']}",
            "AZ_LOG": str(directory / "az.log"),
            "EXISTS": exists,
        }
        subprocess.run(
            ["bash", SCRIPT, "-f", "customer.tfvars"], cwd=directory, env=env, check=True, stdout=subprocess.DEVNULL
        )
        calls = [json.loads(line) for line in (directory / "az.log").read_text().splitlines()]
    found = {}
    for call in calls:
        if call[0] == "tag":
            assert call[call.index("--operation") + 1] == "Merge", call
            found[call[call.index("--resource-id") + 1].split("/")[-2]] = call[call.index("--tags") + 1 : -2]
        elif "create" in call and "--location" in call:
            found[" ".join(call[: call.index("create") + 1])] = (
                call[call.index("--tags") + 1 : -2] if "--tags" in call else []
            )
    return found


def main():
    created = ["group create", "storage account create"]
    existing = ["resourceGroups", "storageAccounts"]
    cases = [
        ("new, tags", SCALARS + TAGS, "false", dict.fromkeys(created, EXPECTED)),
        ("new, no tags", SCALARS, "false", dict.fromkeys(created, [])),
        ("existing, tags", SCALARS + TAGS, "true", dict.fromkeys(existing, EXPECTED)),
        ("existing, no tags", SCALARS, "true", {}),
    ]
    failed = False
    for name, tfvars, exists, expected in cases:
        found = tags_per_command(tfvars, exists)
        failed |= found != expected
        print(f"{'ok  ' if found == expected else 'FAIL'} {name}: {found}")
    return failed


if __name__ == "__main__":
    sys.exit(main())
