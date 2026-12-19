#!/usr/bin/env python3
"""Offline proof that var.tags reaches every taggable Azure resource and never replaces one.

The real azurerm and azapi providers plan against a synthetic state, so their
own diff and replacement logic decides. A local server answers the token and
GitHub lookups: no Azure or GitHub account is used and nothing is applied.

Usage: python3 tests/test_tags.py
"""

import base64
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

# BASE_DIR builds the starting state from another checkout, to test an upgrade.
ROOT = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("BASE_DIR", ROOT)).resolve()
ZERO = "00000000-0000-0000-0000-000000000000"
TAGS = {"Owner": "team a", "cost-center": "42"}
POLICY_TAGS = {"env": "prod"}

AZURE_PROVIDERS = {
    "registry.terraform.io/hashicorp/azurerm",
    "registry.terraform.io/azure/azapi",
}
# Every azapi resource has a tags argument, so the types Azure cannot tag are listed.
UNTAGGABLE_AZAPI_TYPES = {
    "Microsoft.Authorization/roleAssignments",
    "Microsoft.Network/virtualNetworks/subnets",
    "Microsoft.Storage/storageAccounts/blobServices/containers",
}
# The runners module sets no tags here and the azurerm provider has no default tags.
UNREACHABLE = {
    "module.runners[0].module.container_registry[0].module.container_registry"
    '.azurerm_private_endpoint.this["container_registry"]'
}
# Not an Azure resource: the module starts a new image build when its task changes.
REBUILDS = {
    "module.runners[0].module.container_registry[0]"
    '.azurerm_container_registry_task_schedule_run_now.task_run["container_app"]'
}

PRIVATE = {
    "network_posture": "self_hosted_private",
    "github_runners_token": "x",
    "runner_image_version": "1.0.0",
    "runner_image_digest": "sha256:" + "0" * 64,
}
# No azure_container_instance case: that compute type has no runner image entry and does not plan.
CASES = {
    "github_hosted": {},
    "container_app": PRIVATE,
    "image_from_source": PRIVATE | {"runner_image_build_ref": "v1.0.0"},
}
VARIABLES = {
    "customer_name": "contoso",
    "location": "westeurope",
    "location_short": "weu",
    "tenant_id": ZERO,
    "management_subscription_id": ZERO,
    "github_organization": "contoso",
    "customer_repository_name": "contoso-alz-live",
    "github_token": "x",
    "write_customer_hcl": False,
    "write_codeowners": False,
    "apply_approvers": ["someone"],
}

# Computed values that other arguments or the provider parse.
PARSED_VALUES = {
    "random_string": {"result": "abcd"},
    "azurerm_public_ip": {"ip_address": "192.0.2.1"},
    "time_sleep": {"id": "2026-01-01T00:00:00Z"},
}


class FakeEndpoints(BaseHTTPRequestHandler):
    def do_GET(self):
        encode = lambda part: base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=")
        expiry = int(time.time()) + 86400
        claims = {"tid": ZERO, "oid": ZERO, "appid": ZERO, "sub": ZERO, "exp": expiry}
        body = {
            "access_token": f"{encode({'alg': 'none'})}.{encode(claims)}.x",
            "expires_in": "86400",
            "expires_on": str(expiry),
            "token_type": "Bearer",
            "id": 1,
            "login": "contoso",
        }
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *_):
        pass


def override(url):
    return {
        "terraform": {"backend": {"local": {}}},
        "provider": {
            "azurerm": {
                "tenant_id": ZERO,
                "client_id": ZERO,
                "use_cli": False,
                "use_msi": True,
                "msi_endpoint": f"{url}/token",
                "resource_provider_registrations": "none",
            },
            # True would read the resource from Azure whenever its body changes.
            "azapi": {"tenant_id": ZERO, "use_cli": False, "use_msi": True, "ignore_no_op_changes": False},
            "github": {"base_url": f"{url}/"},
        },
        "data": {"http": {"github_org": {"url": f"{url}/org"}}},
    }


def environment(url):
    skipped = ("TF_", "ARM_", "GITHUB_", "GH_", "AZURE_")
    env = {key: value for key, value in os.environ.items() if not key.startswith(skipped)}
    return env | {
        "ARM_PROVIDER_ENHANCED_VALIDATION": "false",
        "IDENTITY_ENDPOINT": f"{url}/token",
        "IDENTITY_HEADER": "x",
        "CHECKPOINT_DISABLE": "1",
        "TF_IN_AUTOMATION": "1",
        "TF_CLI_ARGS": "-no-color",
    }


def terraform(directory, env, *args):
    result = subprocess.run(
        ["terraform", *args], cwd=directory, env=env, capture_output=True, text=True, timeout=300
    )
    if result.returncode:
        raise RuntimeError(f"terraform {args[0]} failed:\n{result.stderr or result.stdout}")
    return result.stdout


def prepare(source, directory, url, env):
    directory.mkdir()
    for file in [*source.glob("*.tf"), source / ".terraform.lock.hcl"]:
        shutil.copy(file, directory)
    (directory / "offline_override.tf.json").write_text(json.dumps(override(url)))
    terraform(directory, env, "init", "-input=false")


def plan(directory, env, variables, state):
    (directory / "terraform.tfstate").write_text(json.dumps(state))
    (directory / "test.tfvars.json").write_text(json.dumps(variables))
    # A dead proxy proves the plan is offline: only the local server stays reachable.
    offline = env | {"HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}
    terraform(
        directory, offline, "plan", "-input=false", "-refresh=false", "-lock=false",
        "-var-file=test.tfvars.json", "-out=test.plan",
    )
    changes = json.loads(terraform(directory, env, "show", "-json", "test.plan"))["resource_changes"]
    return [change for change in changes if change["mode"] == "managed"]


def dynamic_type(value):
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, dict):
        return ["object", {key: dynamic_type(item) for key, item in value.items()}]
    if isinstance(value, list):
        return ["tuple", [dynamic_type(item) for item in value]]
    return "string" if value is not None else "dynamic"


def placeholder(attribute_type):
    if isinstance(attribute_type, list):
        return {} if attribute_type[0] in ("map", "object") else []
    return {"number": 1, "bool": False, "dynamic": {"identity": {"principalId": ZERO}}}.get(attribute_type, ZERO)


def azure_id(change, values):
    if change["type"] == "azapi_resource":
        resource_type, parent = values["type"].split("@")[0], values["parent_id"]
        parent_type = resource_type.rpartition("/")[0]
        if "/" in parent_type and f"/providers/{parent_type.split('/')[0]}/" in parent:
            return f"{parent}/{resource_type.rpartition('/')[2]}/{values['name']}"
        return f"{parent}/providers/{resource_type}/{values['name']}"
    group = f"/subscriptions/{ZERO}/resourceGroups/{values.get('resource_group_name', values.get('name'))}"
    provider_path = {
        "azurerm_resource_group": "",
        "azurerm_storage_account": "/providers/Microsoft.Storage/storageAccounts/{name}",
        "azurerm_user_assigned_identity": "/providers/Microsoft.ManagedIdentity/userAssignedIdentities/{name}",
        "azurerm_container_registry": "/providers/Microsoft.ContainerRegistry/registries/{name}",
        "azurerm_public_ip": "/providers/Microsoft.Network/publicIPAddresses/{name}",
        "azurerm_private_dns_zone": "/providers/Microsoft.Network/privateDnsZones/{name}",
        "azurerm_private_endpoint": "/providers/Microsoft.Network/privateEndpoints/{name}",
        "azurerm_subnet": "/providers/Microsoft.Network/virtualNetworks/{virtual_network_name}/subnets/{name}",
    }.get(change["type"])
    return ZERO if provider_path is None else group + provider_path.format(**values)


def fill(value, unknown):
    """Replace the unknown parts of one attribute."""
    if unknown is True:
        return ZERO
    if isinstance(unknown, dict):
        return (value or {}) | {key: fill((value or {}).get(key), item) for key, item in unknown.items()}
    if isinstance(unknown, list) and value:
        return [fill(item, flag) for item, flag in zip(value, unknown)]
    return value


def fill_block(values, unknown, before, block):
    """Replace the unknown parts of a resource or nested block."""
    values = dict(values)
    for key, flag in unknown.items():
        if key in block.get("attributes", {}):
            if flag is True:
                values[key] = before.get(key) or placeholder(block["attributes"][key]["type"])
            else:
                values[key] = fill(values.get(key), flag)
        elif flag is True:
            values[key] = before.get(key) or []
        elif isinstance(flag, list):
            nested = block["block_types"][key]["block"]
            values[key] = [fill_block(item, inner, {}, nested) for item, inner in zip(values[key], flag)]
    return values


def sensitive_paths(marks, path=()):
    if marks is True:
        return [list(path)]
    if isinstance(marks, dict):
        steps = [({"type": "get_attr", "value": key}, item) for key, item in marks.items()]
    elif isinstance(marks, list):
        steps = [
            ({"type": "index", "value": {"value": index, "type": "number"}}, item) for index, item in enumerate(marks)
        ]
    else:
        return []
    return [found for step, item in steps for found in sensitive_paths(item, (*path, step))]


def instance(change, schemas):
    """State entry for a resource, as if the planned change had been applied."""
    schema = schemas[change["provider_name"]]["resource_schemas"][change["type"]]
    attributes = schema["block"]["attributes"]
    before = change["change"]["before"] or {}
    unknown = change["change"]["after_unknown"]
    values = fill_block(change["change"]["after"], unknown, before, schema["block"])
    for key, value in PARSED_VALUES.get(change["type"], {}).items():
        if unknown.get(key):
            values[key] = value
    if unknown.get("id") is True and change["provider_name"] in AZURE_PROVIDERS:
        values["id"] = azure_id(change, values)
    for key, value in values.items():
        if attributes.get(key, {}).get("type") == "dynamic" and value is not None:
            values[key] = {"value": value, "type": dynamic_type(value)}
    return {
        "module": change.get("module_address"),
        "mode": "managed",
        "type": change["type"],
        "name": change["name"],
        "provider": f'provider["{change["provider_name"]}"]',
        "instances": [{
            "index_key": change.get("index"),
            "schema_version": schema["version"],
            "attributes": values,
            "sensitive_attributes": sensitive_paths(change["change"]["after_sensitive"]),
        }],
    }


def state_of(resources):
    merged = {}
    for entry in copy.deepcopy(list(resources.values())):
        key = (entry["module"], entry["type"], entry["name"])
        entry = {name: value for name, value in entry.items() if value is not None}
        for item in entry["instances"]:
            if item["index_key"] is None:
                del item["index_key"]
        if key in merged:
            merged[key]["instances"] += entry["instances"]
        else:
            merged[key] = entry
    return {"version": 4, "terraform_version": "1.9.0", "serial": 1, "lineage": ZERO, "resources": list(merged.values())}


def settle(directory, env, variables, schemas, resources=None):
    """Fold planned changes into the state until the plan is empty."""
    resources = dict(resources or {})
    for _ in range(12):
        changes = plan(directory, env, variables, state_of(resources))
        pending = [change for change in changes if change["change"]["actions"] not in (["no-op"], ["forget"])]
        if not pending:
            return resources
        for change in pending:
            # Its id needs the parent's id, which the next round knows.
            if change["type"] == "azapi_resource" and change["change"]["after_unknown"].get("parent_id"):
                continue
            if change["change"]["actions"] == ["delete"]:
                del resources[change["address"]]
            else:
                resources[change["address"]] = instance(change, schemas)
    raise RuntimeError(f"the synthetic state does not settle: {json.dumps(pending, indent=1)}")


def taggable(change, schemas):
    if change["provider_name"] not in AZURE_PROVIDERS:
        return False
    if change["type"] == "azapi_resource":
        return change["change"]["after"]["type"].split("@")[0] not in UNTAGGABLE_AZAPI_TYPES
    return "tags" in schemas[change["provider_name"]]["resource_schemas"][change["type"]]["block"]["attributes"]


def actions(changes):
    return {
        change["address"]: "/".join(change["change"]["actions"])
        for change in changes
        if change["change"]["actions"] not in (["no-op"], ["forget"])
    }


def run_case(name, work, env, schemas):
    variables = VARIABLES | CASES[name]
    failures, report = [], []

    def check(condition, message):
        if not condition:
            failures.append(f"{name}: {message}")

    base, current = work / f"{name}-base", work / f"{name}-current"
    shutil.copytree(work / "base", base, symlinks=True)
    shutil.copytree(work / "current", current, symlinks=True)

    untagged = settle(base, env, variables, schemas)

    for empty in (variables, variables | {"tags": {}}):
        changed = actions(plan(current, env, empty, state_of(untagged)))
        check(not changed, f"an empty map changes {changed}")

    changes = plan(current, env, variables | {"tags": TAGS}, state_of(untagged))
    for address, action in actions(changes).items():
        check(action == "update" or address in REBUILDS, f"adding tags plans {action} on {address}")
    for change in changes:
        if change["provider_name"] not in AZURE_PROVIDERS:
            continue
        address, tags = change["address"], change["change"]["after"].get("tags")
        if not taggable(change, schemas):
            report.append(f"cannot carry tags  {address}")
            check(not tags, f"{address} cannot carry tags but plans {tags}")
        elif address in UNREACHABLE:
            report.append(f"NOT TAGGED         {address}")
            check(not tags, f"{address} now gets tags: remove it from UNREACHABLE")
        else:
            report.append(f"tagged             {address}")
            check(tags == TAGS, f"{address} plans tags {tags}")

    # Tags a policy added are in the state after a refresh, not in the code.
    stamped = copy.deepcopy(untagged)
    reached = {change["address"] for change in changes if taggable(change, schemas)} - UNREACHABLE
    for address in reached:
        stamped[address]["instances"][0]["attributes"]["tags"] = POLICY_TAGS
    changed = actions(plan(current, env, variables, state_of(stamped)))
    check(reached <= changed.keys(), f"policy tags stay on {reached - changed.keys()} without the input")
    check(
        all(action == "update" or address in REBUILDS for address, action in changed.items()),
        f"without the input, policy tags plan {changed}",
    )
    changed = actions(plan(current, env, variables | {"tags": POLICY_TAGS}, state_of(stamped)))
    check(not changed, f"with the same values in the input, policy tags plan {changed}")
    return failures, report


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeEndpoints)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    env = environment(url)

    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary).resolve()
        plugins = Path(os.environ.get("TF_PLUGIN_CACHE_DIR", work / "plugins"))
        plugins.mkdir(parents=True, exist_ok=True)
        env["TF_PLUGIN_CACHE_DIR"] = str(plugins)
        prepare(ROOT, work / "current", url, env)
        if BASE == ROOT:
            shutil.copytree(work / "current", work / "base", symlinks=True)
        else:
            prepare(BASE, work / "base", url, env)
        schemas = json.loads(terraform(work / "current", env, "providers", "schema", "-json"))["provider_schemas"]
        with ThreadPoolExecutor(len(CASES)) as pool:
            results = list(pool.map(lambda name: run_case(name, work, env, schemas), CASES))

    failures = []
    for name, (case_failures, report) in zip(CASES, results):
        print(f"\n{name}\n  " + "\n  ".join(sorted(report)))
        failures += case_failures
    print("\n" + ("\n".join(f"FAIL {failure}" for failure in failures) or f"ok: {len(CASES)} cases"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
