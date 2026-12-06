variable "cluster_name" {
  type    = string
  default = "captionguard"
}

variable "node_image" {
  description = "Pinned kind node image (Kubernetes v1.37.0)."
  type        = string
  default     = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"
}

# Service NodePort -> host port (127.0.0.1). Names/ports follow docs/contracts (PLAN.md §3.1).
variable "port_mappings" {
  type = map(object({
    node_port = number
    host_port = number
  }))
  default = {
    api     = { node_port = 30800, host_port = 8000 }
    mlflow  = { node_port = 30500, host_port = 5000 }
    grafana = { node_port = 30300, host_port = 3000 }
  }
}

variable "mlflow_extra_allowed_hosts" {
  description = "Extra Host headers MLflow accepts, e.g. the prod tailnet name for `tailscale serve`."
  type        = list(string)
  default     = []
}

variable "mlflow_extra_cors_origins" {
  description = "Extra browser origins MLflow accepts POSTs from, e.g. https://<prod>.ts.net for `tailscale serve`."
  type        = list(string)
  default     = []
}

variable "mlflow_users" {
  description = "Extra MLflow logins (one per dev machine/person); passwords are generated. Prod only, set in terraform.tfvars."
  type        = list(string)
  default     = []
  validation {
    condition     = alltrue([for u in var.mlflow_users : can(regex("^[a-z][a-z0-9-]{1,30}$", u)) && u != "admin" && u != "mlops-ci"])
    error_message = "User names: lowercase letters, digits, '-'; not admin or mlops-ci."
  }
}
