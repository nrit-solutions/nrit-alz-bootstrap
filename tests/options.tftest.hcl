mock_provider "azurerm" {}
mock_provider "azapi" {}
mock_provider "github" {}
mock_provider "http" {
  mock_data "http" {
    defaults = { response_body = "{\"id\": 1}" }
  }
}

variables {
  customer_name              = "contoso"
  tenant_id                  = "00000000-0000-0000-0000-000000000000"
  management_subscription_id = "00000000-0000-0000-0000-000000000000"
  github_organization        = "contoso"
  customer_repository_name   = "contoso-alz-live"
  amba_action_group_email    = "alerts@customer.example"
}

run "without_codeowners_and_approvers" {
  command = plan

  variables {
    write_codeowners = false
    apply_approvers  = []
  }

  assert {
    condition     = length(github_repository_file.codeowners) == 0
    error_message = "CODEOWNERS must not be written."
  }
}

run "self_hosted_private" {
  command = plan

  variables {
    network_posture      = "self_hosted_private"
    apply_approvers      = ["some-github-user"]
    github_runners_token = "placeholder"
  }

  assert {
    condition     = length(azapi_resource.runner_environment) == 1
    error_message = "The runners need a Container Apps environment."
  }
}
