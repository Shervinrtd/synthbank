# AWS setup and cost safety

Do these steps **before creating any AWS resource**. Phases 0–3 run locally and cost
nothing; AWS is first used in phase 4.

## 0. Create the account

1. Sign up at aws.amazon.com with an email you keep only for this account.
2. New accounts (since July 2025) start on the **Free plan**: $100 in credits at
   sign-up, up to $100 more for completing onboarding activities. Credits expire 6
   months after account creation.
3. The Free plan ends after 6 months or when the credits run out, whichever comes
   first. AWS then **suspends the account** and deletes it after 90 days unless you
   upgrade. The plan covers only some services, so if Glue or SageMaker are blocked
   in phase 4/5, upgrade to the **Paid plan**. Remaining credits still apply, but you
   cannot go back to Free, so the budget alarm below matters even more.
4. Check the current terms on the [AWS Free Tier FAQs](https://aws.amazon.com/free/faqs/)
   before signing up; they change.

## 1. Lock down the root user

1. Sign in as root, open **IAM → Security credentials**, and turn on MFA.
2. Check that the root user has **no access keys**. Delete any that exist.
3. Use root only for billing settings from now on.

## 2. Create your working identity

1. Open **IAM Identity Center** and enable it in your home region.
2. Create a user for yourself and give it the `AdministratorAccess` permission set for
   now. Later phases replace this with least-privilege roles defined in code.
3. Install AWS CLI v2 and run `aws configure sso`, so no long-lived keys are on disk.
4. Check it works: `aws sts get-caller-identity --profile synthbank`.

## 3. Budget alarm (the one resource created by hand)

**Billing and Cost Management → Budgets → Create budget**

- Budget type: *Customize*, *Cost budget*, period *Monthly*, recurring, fixed amount
  **€20** (or your limit).
- Alerts, all emailed to you:
  - Actual cost > 50%
  - Actual cost > 80%
  - Actual cost > 100%
  - Forecasted cost > 100%

Also in **Billing preferences**, turn on *Free Tier usage alerts*. Free-tier terms changed
in 2025 and depend on account age, so check the current free-tier page for your account.

## 4. One region

Use **eu-south-1 (Milan)** for everything (or eu-west-1 if a service is missing there).
Set it as the default in your CLI profile.

## 5. Teardown habit

Every AWS working session ends with a teardown, and you check Cost Explorer the next day.

- From phase 6, `make destroy` removes the whole stack (CDK/Terraform).
- Until then, `scripts/check_billing_resources.sh` lists anything that bills by the hour
  (RDS, SageMaker, Glue, NAT gateways) and everything tagged `project=synthbank`. It
  only reads; it changes nothing. Run it before you close the laptop.

| Service | Risk | Rule |
|---|---|---|
| RDS | bills every hour it exists | develop on local Postgres; create RDS only for cloud runs, then destroy |
| SageMaker | instances/endpoints left running | training jobs only, managed spot, `max_run` set; no endpoints or notebook instances |
| Glue | bills per worker-minute | minimum workers, job timeout, small test data |
| NAT gateway | expensive, easy to add by accident | no VPC with NAT for this project |
| CloudWatch | log volume | 14-day retention |
| S3 | grows slowly | lifecycle rule deletes old runs after 30 days |
