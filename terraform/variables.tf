variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "lambda_runtime" {
  description = "Lambda runtime"
  type        = string
  default     = "python3.12"
}

variable "panpan_from_email" {
  description = "From address for confirmation emails"
  type        = string
  default     = "pandemicpantrywest@gmail.com"
}

variable "panpan_gmail_password" {
  description = "Gmail app password for SMTP"
  type        = string
  sensitive   = true
  default     = ""
}

variable "panpan_appscript_url" {
  description = "Google Apps Script web app URL that serves the product catalog"
  type        = string
  sensitive   = true
  default     = ""
}

variable "panpan_appscript_token" {
  description = "Token the Apps Script web app expects in the ?token= query param"
  type        = string
  sensitive   = true
  default     = ""
}
