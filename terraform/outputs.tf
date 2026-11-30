output "kube_context" {
  value = "kind-${kind_cluster.this.name}"
}

output "endpoints" {
  value = { for k, v in var.port_mappings : k => "http://localhost:${v.host_port}" }
}

output "mlflow_admin_password" {
  value     = random_password.mlflow_admin.result
  sensitive = true
}
