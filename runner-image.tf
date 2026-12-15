# Runner image: import the prebuilt signed image into an in-tenant registry.
#
# Default path for self_hosted_private. The image is built, scanned, signed and
# published once (ghcr.io/nrit-solutions/alz-runner); the bootstrap imports the
# pinned digest into a small bootstrap-owned ACR with the server-side
# importImage action.
# No docker, no GitHub token, and no cross-tenant PAT stored in the customer
# tenant, and no runtime dependency on ghcr.io: the Container App Job pulls
# from this registry with the runner identity. The job cannot pull from
# ghcr.io directly, because the AVM module always writes a managed-identity
# registry entry and Container Apps accepts those only for ACR.
# Setting runner_image_build_ref switches to the build-from-source fallback
# (module-owned ACR with build tasks) and disables this whole file.

resource "azurerm_container_registry" "runner" {
  count               = local.runner_image_import ? 1 : 0
  name                = local.runner_registry_name
  resource_group_name = azurerm_resource_group.runners[0].name
  location            = var.location
  sku                 = "Basic"
  admin_enabled       = false
  tags                = var.tags

  # Basic has no private endpoints or network rules, so pulls use the public
  # endpoint with Entra auth only. It holds a copy of a public image.
  public_network_access_enabled = true
}

# Server-side copy from public GHCR: anonymous, and the manifest digest
# survives the import bit-identical, so the job's digest reference points at
# exactly the signed artifact. A digest or version bump changes the body,
# which recreates the action and re-runs the import; Force overwrites the
# version tag if it already exists.
resource "azapi_resource_action" "import_runner_image" {
  count       = local.runner_image_import ? 1 : 0
  type        = "Microsoft.ContainerRegistry/registries@2023-07-01"
  resource_id = azurerm_container_registry.runner[0].id
  action      = "importImage"
  method      = "POST"
  body = {
    source = {
      registryUri = local.runner_image_registry_uri
      sourceImage = "${local.runner_image_repository_path}@${var.runner_image_digest}"
    }
    targetTags = ["alz-runner:${var.runner_image_version}"]
    mode       = "Force"
  }
}
