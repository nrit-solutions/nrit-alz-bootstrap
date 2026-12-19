# Changelog

Operator changelog. This repository has no releases: a change takes effect
when an operator runs `terraform apply` against a customer's state. Every entry
therefore states whether it needs a manual apply, and with which targets, var
file, and environment. `[Unreleased]` holds merged changes. A dated section
marks when its changes were applied. Tenants may lag, so check the plan, not
this file, for a tenant's actual state.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Markdown is linted with markdownlint-cli2, as a pre-commit hook and so in
  `pr-checks.yml` too. `.markdownlint-cli2.jsonc` turns off line length
  (MD013) and inline HTML (MD033) and allows repeated headings under
  different parents (MD024), such as `### Added` in each changelog section.
  `mise.toml` and the dev container pin the node the hook runs on. No apply
  needed.
- `SECURITY.md` names private vulnerability reporting on this repository as
  the route for security problems, with scope and response times. No apply
  needed.
- A dev container (`.devcontainer/`) with the pinned toolchain for operators
  on Windows, and a Workstation section in the README that states what the
  scripts need and which Windows setups work. No apply needed.
- This repository was published on 2026-10-14 from the private operator
  repository. It carries no earlier history. No apply needed.
- `tags` now reaches every taggable resource the runners module creates, with
  one exception on the build-from-source fallback (last point below). The
  virtual network was left out, because the module passes no tags to it; the
  azapi provider's default tags fill that gap.
  `scripts/create-backend.sh` puts the same tags on the bootstrap state account
  and its resource group. The README section
  [Tags](README.md#tags) describes the input.
  - With `tags` empty (the default) nothing changes and no apply is needed.
  - Setting `tags` for the first time updates every taggable resource, so it
    needs a full apply with the usual keys exported.
  - With `tags` already set, the next plan adds them to the virtual network in
    place. On the default image import, apply with
    `terraform apply -var-file=<tfvars> -target='module.runners'`.
    The next `scripts/create-backend.sh` run adds them to the state account and
    its resource group and removes no other tag.
  - When a tag policy has added tags the code does not know, the first plan
    removes them, as before. Set the same names and values in `tags` first. The
    plan then shows no change where they match. Never apply the removal: the
    policy adds the tags again.
  - Adding tags replaces no Azure resource. On the build-from-source fallback
    it starts a new image build that a plain apply makes fail, so follow the
    three steps in the README section. The registry's private endpoint stays
    untagged there.
- `tests/test_create_backend.py`: an offline test for the tags
  `scripts/create-backend.sh` sets, run by `pr-checks.yml`. No apply needed.
- `tests/options.tftest.hcl`: an offline `terraform test` with mocked providers
  that plans the bootstrap without CODEOWNERS and with self-hosted runners, run
  by `pr-checks.yml`. No apply needed.

### Changed

- `customers/_example.tfvars` no longer sets `tags`. It shows the customer
  template's set as a commented example to replace. Existing tfvars files are
  not affected. No apply needed.
- The build-from-source runner fallback builds the public
  `nrit-alz-runner-image` repository instead of a vendored copy in this
  repository, so it gets the same non-root image as the prebuilt one. The old
  copy ran jobs as root with passwordless sudo, so a job could read the
  runners App private key (nrit-alz-bootstrap-ops#67). The variable is
  renamed from `runner_image_commit` (a bootstrap commit) to
  `runner_image_build_ref` (a runner-image release tag such as `v2.5.0`, or a
  full commit SHA). The build needs no GitHub token any more:
  `runner_image_context_token` is only for a private mirror. A stamp on the
  default import path needs no apply. A stamp that set `runner_image_commit`
  replaces it with `runner_image_build_ref` and applies
  `-target='module.runners'`.
- A new stamp waits 120 seconds between the runner environment and the runner
  job, as the runners module did for its own environment. An existing stamp
  adds only the wait resource on its next apply.
- The bootstrap now creates the runner Container Apps environment itself, with
  its logs destination set to `azure-monitor`, and the runners module no longer
  creates a Log Analytics workspace. The module's workspace could not receive
  logs from the private runner network, so runner logs were never stored.
  Runner logs now follow the environment's diagnostic settings, and the
  bootstrap sets none. The landing zone's `Deploy-Diag-LogsCat` policy adds
  one, but on a new stamp the environment exists before the policy, so run a
  remediation task after the landing zones apply. Until then the logs are not
  stored. Needs a manual apply on an
  existing stamp. Move the state first, or the plan replaces the environment
  and the job:
  `terraform state mv 'module.runners[0].azapi_resource.container_app_environment[0]' 'azapi_resource.runner_environment[0]'`,
  then `terraform apply -var-file=<tfvars> -target='module.runners' -target='azapi_resource.runner_environment'`.
- The build-from-source fallback image (`runner_image_commit`) starts the
  runner through `run.sh`, like the published image since 2.3.0, so a runner
  GitHub asks to update re-launches instead of leaving its job queued. Only
  customers on the fallback see it, on their next rebuild from a
  `runner_image_commit` that includes this change.
- The build-from-source fallback image (`runner_image_commit`) takes checkov
  3.4.0 and conftest 0.71.1, matching the published runner image 2.1.0. Only
  customers on the fallback see it, on their next rebuild from a
  `runner_image_commit` that includes this change. The default digest import
  is untouched.
- The PR checks workflow pins `jdx/mise-action` by full commit SHA, like its
  other actions, so the repository can require SHA-pinned actions. No apply
  needed.
- `scripts/onboard.sh` stops before the plan when the customer repository
  already exists on GitHub but is not in the bootstrap state, for example one
  made with "Use this template". It names the fix (delete it or pick another
  `customer_repository_name`) instead of failing the apply on a name clash.
  Re-runs for an onboarded customer are unaffected. `github.tf` comments name
  the `tfpr / merge-gate` check. No apply needed.
- Neutral wording where the MSP reads it: the build-from-source runner image is
  tagged `github-runner:alz-<sha>` instead of `nrit-<sha>`, the Dockerfile
  marker is `# Platform additions`, and the README, `runner-image.tf` and the
  dev container no longer name NRIT. The tag change only affects the
  build-from-source fallback; the default digest import is untouched.
- Generated `live/customer.hcl` and `.github/CODEOWNERS` say "written once by
  the bootstrap", and comments, variable descriptions and the example tfvars
  no longer cite private repositories or issues. The runner image pin points
  at the public versions page. No apply needed: both files are written once
  and the bootstrap ignores later content changes, so existing repositories
  see no diff.

### Removed

- `runner-image/github-runner-aca/`, the vendored fallback image.
- The `business_unit` input. New repositories get a `live/customer.hcl` without
  `business_unit`: the customer template reads it from each `subscription.hcl`.
  No apply needed: the file is written once and later content changes are
  ignored, so existing repositories see no diff. An existing repository keeps
  `business_unit` in `customer.hcl` until its `live/root.hcl` reads it from
  `subscription.hcl`, as the current template does. Until then, do not delete
  `customer.hcl` to have the bootstrap write it again: the new file lacks the
  value and every unit fails to plan. Delete the `business_unit` line from a
  tfvars that sets it, or the plan warns about an undeclared variable.
- The `runner_compute_type` and `container_instance_count` inputs. Self-hosted
  runners are always Container App Jobs, which was the default. The
  `azure_container_instance` type never planned: it failed with
  `Invalid index`. Delete both lines from a tfvars that sets them, or the plan
  warns about an undeclared variable. No apply needed: on the default runners
  the plan does not change.

### Fixed

- `write_codeowners = false` with an empty `apply_approvers` can be planned. It
  failed on a null value in the CODEOWNERS text, also when the file was not
  written. No apply needed.
- The plan identity is back on Storage Blob Data Contributor on the state
  container. With Storage Blob Data Reader (since 2026-10-12) every pull
  request that adds a unit failed at `terraform init`, because init creates
  the state blob of a unit that has never been applied. Needs a targeted
  apply per customer, no keys required:
  `terraform apply -var-file=<tfvars> -target='azurerm_role_assignment.state_blob["plan"]'`.
  Expect one role assignment replaced. The replacement deletes a role
  assignment under the locked state resource group, so lift the lock first
  and put it back after: `az lock delete -n state-cannot-delete -g
  rg-cicd-state-<region>`, the targeted apply, then
  `terraform apply -var-file=<tfvars> -target=azurerm_management_lock.state`.

## [2026-12-15]

### Changed

- The default runner image registry is now Basic on its public endpoint
  instead of Premium behind a private endpoint. The prebuilt image is still
  imported by digest and the job still pulls with the runner identity. The
  private endpoint, its `privatelink.azurecr.io` zone and the vnet link are
  gone. This saves about EUR 52 a month per stamp. The registry allows Entra
  auth only and holds a copy of a public image. A direct pull from ghcr.io
  was tested and rejected: the AVM runners module (0.6.0 to 0.6.2) always
  writes a managed-identity registry entry, and Container Apps refuses one
  for a registry outside ACR. Needs a two-step apply per stamp, see
  [Moving an existing stamp to the Basic registry](README.md#moving-an-existing-stamp-to-the-basic-registry).
- The `container_app_max_execution_count` description no longer calls a
  higher cap cost-neutral: in an outage every slot can hold a hung execution
  until `container_app_replica_timeout`. No apply needed.
- `scripts/create-backend.sh` creates the bootstrap resource group only when
  it is missing. `az group create` on an existing group drops its tags, so
  every run removed tags an operator had set. No apply needed.

## [2026-10-22]

### Changed

- The engine is renamed to tfpr, and every consumer runs tfpr v12. The
  `required_status_checks` default is `["tfpr / merge-gate"]`, and the
  `allowed_actions` default drops the `nrit-solutions/tf-pr-ops` entries.
  `scripts/create-github-app.sh` names a new checks App `tfpr-<org>` by
  default. A customer whose tfvars sets `required_status_checks` explicitly
  changes it after its engine bump, per the v12 release notes. Applied per
  customer, after its callers ran v12:
  `terraform apply -var-file=<customer>.tfvars -target=github_actions_repository_permissions.live -target='github_repository_ruleset.require_approved_pr'`.
- The `allowed_actions` default also allows `nrit-solutions/tfpr@*` and
  `nrit-solutions/tfpr/*`, next to the current `tf-pr-ops` entries. The engine
  is being renamed to `tfpr`, and a consumer can only move to the renamed
  entrypoint once its repository allows it. Additive: the `tf-pr-ops` entries
  stay until every consumer has moved. Applied per customer with:
  `terraform apply -var-file=<customer>.tfvars -target=github_actions_repository_permissions.live`.
