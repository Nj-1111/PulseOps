variable "region" {
  description = "Must match the region of the network stack."
  type        = string
  default     = "ap-southeast-2"
}

variable "cluster_name" {
  description = "Must match cluster_name of the network stack (the subnets are tagged with it)."
  type        = string
  default     = "pulseops-eks"
}

variable "kubernetes_version" {
  description = "null = the newest version EKS offers today (always in standard support). Set e.g. \"1.34\" to pin."
  type        = string
  default     = null
}

variable "node_instance_types" {
  description = "Worker node size. t3.large = 2 vCPU, 8 GiB. The whole PulseOps stack needs about 5-6 GiB."
  type        = list(string)
  default     = ["t3.large"]
}

variable "node_count" {
  description = "How many worker nodes."
  type        = number
  default     = 2
}

variable "api_allowed_cidrs" {
  description = "Who may reach the Kubernetes API from the internet. Tighten to [\"<your-ip>/32\"] when you can."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
