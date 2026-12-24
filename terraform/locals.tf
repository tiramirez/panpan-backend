data "aws_caller_identity" "current" {}

locals {
  env    = terraform.workspace
  prefix = "panpan-${local.env}"

  # SecureString parameters, created by hand (README "Secrets"); Terraform only knows their names
  ssm_gmail_username  = "/panpan/${local.env}/gmail-username"
  ssm_gmail_password  = "/panpan/${local.env}/gmail-password"
  ssm_appscript_url   = "/panpan/${local.env}/appscript-url"
  ssm_appscript_token = "/panpan/${local.env}/appscript-token"
  ssm_parameter_arn   = "arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.current.account_id}:parameter"
}
