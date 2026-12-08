variable "region" {
  type    = string
  default = "ap-southeast-2"
}

variable "name" {
  description = "Prefix for resource names."
  type        = string
  default     = "pulseops"
}

variable "waf_mode" {
  description = "block = rules reject requests. count = rules only COUNT matches (safe way to watch what would be blocked)."
  type        = string
  default     = "block"

  validation {
    condition     = contains(["block", "count"], var.waf_mode)
    error_message = "waf_mode must be \"block\" or \"count\"."
  }
}

variable "general_rate_limit" {
  description = "Max requests per client IP per 5 minutes across the whole API. WAF minimum is 10."
  type        = number
  default     = 300

  validation {
    condition     = var.general_rate_limit >= 10
    error_message = "WAF rate-based rules need a limit of at least 10."
  }
}

variable "actions_rate_limit" {
  description = "Max requests per client IP per 5 minutes to /actions/* (approve and reject). WAF minimum is 10."
  type        = number
  default     = 20

  validation {
    condition     = var.actions_rate_limit >= 10
    error_message = "WAF rate-based rules need a limit of at least 10."
  }
}
