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
  description = "Store mailbox: sender of confirmation emails and contact address shown to customers (set in environments/<env>.tfvars)"
  type        = string
}

variable "panpan_appscript_url" {
  description = "Google Apps Script web app URL that serves the product catalog; useless without the token in SSM (set in environments/<env>.tfvars)"
  type        = string
}
