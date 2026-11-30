# Monitoring: metrics-server (HPA, kubectl top) + kube-prometheus-stack (Prometheus,
# Alertmanager, Grafana). Values in k8s/monitoring/. Chart versions pinned.

resource "random_password" "grafana_admin" {
  length  = 32
  special = false
}

resource "helm_release" "metrics_server" {
  name       = "metrics-server"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  version    = "3.14.0"
  namespace  = "kube-system"
  wait       = true

  values = [file("${local.repo_root}/k8s/monitoring/metrics-server.yaml")]

  depends_on = [kind_cluster.this]
}

resource "helm_release" "kube_prometheus_stack" {
  name             = "kube-prometheus-stack"
  repository       = "https://prometheus-community.github.io/helm-charts"
  chart            = "kube-prometheus-stack"
  version          = "94.2.2"
  namespace        = "monitoring"
  create_namespace = true
  wait             = true
  timeout          = 900

  values = [file("${local.repo_root}/k8s/monitoring/kube-prometheus-stack.yaml")]

  set_sensitive = [
    { name = "grafana.adminPassword", value = random_password.grafana_admin.result },
  ]

  depends_on = [kind_cluster.this]
}
