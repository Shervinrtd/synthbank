#!/usr/bin/env bash
# Read-only check: lists AWS resources that keep billing while idle, and everything
# tagged project=synthbank. Changes nothing. Run at the end of every AWS session.
#   usage: scripts/check_billing_resources.sh [profile] [region]
set -euo pipefail
PROFILE="${1:-synthbank}"
REGION="${2:-eu-south-1}"
aws() { command aws --profile "$PROFILE" --region "$REGION" --output table "$@"; }

echo "== RDS instances";            aws rds describe-db-instances --query 'DBInstances[].[DBInstanceIdentifier,DBInstanceStatus,DBInstanceClass]'
echo "== SageMaker endpoints";      aws sagemaker list-endpoints --query 'Endpoints[].[EndpointName,EndpointStatus]'
echo "== SageMaker notebooks";      aws sagemaker list-notebook-instances --query 'NotebookInstances[].[NotebookInstanceName,NotebookInstanceStatus]'
echo "== SageMaker training jobs in progress"
aws sagemaker list-training-jobs --status-equals InProgress --query 'TrainingJobSummaries[].[TrainingJobName,TrainingJobStatus]'
echo "== Glue job runs in progress"
for job in $(command aws --profile "$PROFILE" --region "$REGION" glue list-jobs --query 'JobNames[]' --output text); do
  aws glue get-job-runs --job-name "$job" --query "JobRuns[?JobRunState=='RUNNING'].[JobName,Id]"
done
echo "== NAT gateways";             aws ec2 describe-nat-gateways --filter Name=state,Values=available --query 'NatGateways[].[NatGatewayId,VpcId]'
echo "== Running EC2 instances";    aws ec2 describe-instances --filters Name=instance-state-name,Values=running --query 'Reservations[].Instances[].[InstanceId,InstanceType]'
echo "== Everything tagged project=synthbank"
aws resourcegroupstaggingapi get-resources --tag-filters Key=project,Values=synthbank --query 'ResourceTagMappingList[].ResourceARN'
echo "Done. Empty tables above (except S3/IAM in the tag list) mean nothing is billing by the hour."
