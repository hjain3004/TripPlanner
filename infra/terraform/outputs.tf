output "instance_id" {
  description = "Target for Session Manager."
  value       = aws_instance.app.id
}

output "deploy_role_arn" {
  description = "GitHub production-environment variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.deploy.arn
}

output "guardrail_policy_arn" {
  description = "Attach to the human administrator."
  value       = aws_iam_policy.guardrail.arn
}
