# Platform: PostgreSQL + MLflow (basic-auth) + ResourceQuota, chart in k8s/platform.
# All passwords are generated here, stored only in the (git-ignored) Terraform state
# and in Kubernetes Secrets. Alphanumeric only, because they end up inside DB URIs.

locals {
  mlflow_image = "captionguard/mlflow:v3.18.0-auth1"
  repo_root    = abspath("${path.module}/..")
  # The helm provider does not see edits to a local chart's templates (only values / chart version).
  # Passing a hash of all chart files as a value makes any edit in k8s/platform an upgrade.
  platform_chart_hash = sha1(join(",", [for f in sort(fileset("${local.repo_root}/k8s/platform", "**")) : filesha1("${local.repo_root}/k8s/platform/${f}")]))
}

resource "random_password" "postgres" {
  length  = 32
  special = false
}

resource "random_password" "app_db" {
  length  = 32
  special = false
}

resource "random_password" "mlflow_admin" {
  length  = 32
  special = false
}

resource "random_password" "mlflow_ci" {
  length  = 32
  special = false
}

resource "random_password" "mlflow_user" {
  for_each = toset(var.mlflow_users)
  length   = 32
  special  = false
}

resource "random_password" "flask_secret" {
  length  = 64
  special = false
}

# MLflow server image: built locally and copied into the kind node (no registry needed).
# Rebuilt when the Dockerfile changes, re-loaded when the cluster is recreated.
resource "terraform_data" "mlflow_image" {
  triggers_replace = [local.mlflow_image, filesha256("${local.repo_root}/docker/Dockerfile.mlflow")]

  provisioner "local-exec" {
    working_dir = local.repo_root
    command     = "docker build -q -f docker/Dockerfile.mlflow -t ${local.mlflow_image} docker && kind load docker-image ${local.mlflow_image} --name ${kind_cluster.this.name}"
  }

  lifecycle {
    replace_triggered_by = [kind_cluster.this]
  }
}

resource "helm_release" "platform" {
  name             = "platform"
  chart            = "${local.repo_root}/k8s/platform"
  namespace        = "captionguard"
  create_namespace = true
  wait             = true
  timeout          = 600

  set = [
    { name = "mlflow.image", value = local.mlflow_image },
    { name = "chartHash", value = local.platform_chart_hash },
  ]

  set_list = [
    { name = "mlflow.extraAllowedHosts", value = var.mlflow_extra_allowed_hosts },
    { name = "mlflow.extraCorsOrigins", value = var.mlflow_extra_cors_origins },
  ]

  set_sensitive = concat([
    { name = "postgres.password", value = random_password.postgres.result },
    { name = "postgres.appPassword", value = random_password.app_db.result },
    { name = "mlflow.adminPassword", value = random_password.mlflow_admin.result },
    { name = "mlflow.ciPassword", value = random_password.mlflow_ci.result },
    { name = "mlflow.flaskSecretKey", value = random_password.flask_secret.result },
    ], [
    for u, p in random_password.mlflow_user : { name = "mlflow.users.${u}", value = p.result }
  ])

  depends_on = [terraform_data.mlflow_image]
}
