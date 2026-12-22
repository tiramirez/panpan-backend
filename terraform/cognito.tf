# ─── Cognito: admin user pool ────────────────────────────────────────────────
# Admin-only pool. Self sign-up is disabled, so any valid token from this pool
# belongs to an admin. Users are created manually:
#   aws cognito-idp admin-create-user --user-pool-id <id> --username <email> \
#     --user-attributes Name=email,Value=<email> Name=email_verified,Value=true

resource "aws_cognito_user_pool" "admin" {
  name                = "${local.prefix}-admin"
  username_attributes = ["email"]
  deletion_protection = local.env == "prod" ? "ACTIVE" : "INACTIVE"
  mfa_configuration   = "OPTIONAL"

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  software_token_mfa_configuration {
    enabled = true
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = false
    temporary_password_validity_days = 7
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  tags = {
    environment = local.env
    project     = "panpan"
  }
}

resource "aws_cognito_user_pool_client" "frontend" {
  name         = "${local.prefix}-frontend"
  user_pool_id = aws_cognito_user_pool.admin.id

  generate_secret               = false
  explicit_auth_flows           = ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  access_token_validity  = 1
  id_token_validity      = 1
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }
}
