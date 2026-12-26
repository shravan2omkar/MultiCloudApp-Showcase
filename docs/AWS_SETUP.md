# AWS Setup (EC2, least privilege)

MultiCloud Control Center never needs root credentials. Create a dedicated IAM user (or role) whose only permissions are the EC2/STS actions used by the adapter.

## 1. What the app calls

| Flow | AWS API actions |
| --- | --- |
| Credential validation | `sts:GetCallerIdentity`, `ec2:DescribeRegions` |
| Inventory sync | `ec2:DescribeInstances` (paginated), `ec2:DescribeVolumes` |
| Discovery | `ec2:DescribeInstanceTypes`, `ec2:DescribeImages`, `ec2:DescribeRegions` |
| Create instance | `ec2:DescribeImages`, `ec2:DescribeVpcs`, `ec2:DescribeSubnets`, `ec2:DescribeSecurityGroups`, `ec2:RunInstances`, `ec2:CreateTags` (tag-on-create via `TagSpecifications`) |
| Lifecycle | `ec2:StartInstances`, `ec2:StopInstances`, `ec2:RebootInstances`, `ec2:TerminateInstances`, `ec2:DescribeInstances` |

The app never creates VPCs, subnets, security groups, gateways, volumes independently, snapshots or load balancers.

## 2. Create the IAM policy

In the AWS console: **IAM → Policies → Create policy → JSON**. Replace `<aws-account-id>` only if you want to scope resources; the simplest starting point is `Resource: "*"` with only the actions above, since several EC2 describe calls do not support resource-level restrictions.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "MultiCloudIdentity",
      "Effect": "Allow",
      "Action": ["sts:GetCallerIdentity"],
      "Resource": "*"
    },
    {
      "Sid": "MultiCloudReadDiscovery",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeRegions",
        "ec2:DescribeInstances",
        "ec2:DescribeInstanceTypes",
        "ec2:DescribeImages",
        "ec2:DescribeVolumes",
        "ec2:DescribeVpcs",
        "ec2:DescribeSubnets",
        "ec2:DescribeSecurityGroups"
      ],
      "Resource": "*"
    },
    {
      "Sid": "MultiCloudInstanceLifecycle",
      "Effect": "Allow",
      "Action": [
        "ec2:RunInstances",
        "ec2:StartInstances",
        "ec2:StopInstances",
        "ec2:RebootInstances",
        "ec2:TerminateInstances",
        "ec2:CreateTags"
      ],
      "Resource": "*"
    }
  ]
}
```

Optional tightening:

- Restrict `RunInstances` with a condition on `ec2:InstanceType` to the four catalog types (`t3.micro`, `t3.small`, `t4g.micro`, `t4g.small`) and on `aws:RequestedRegion` to your `AWS_ALLOWED_REGIONS`.
- Restrict `StartInstances`/`StopInstances`/`RebootInstances`/`TerminateInstances` to instances tagged `ManagedBy=MultiCloudApp`.
- Use an IAM role with instance profiles/SSO instead of long-lived keys where your deployment allows it; this app currently accepts access key ID + secret (and optional session token).

## 3. Create the user and access key

1. **IAM → Users → Create user** (e.g. `multicloud-control-center`), no console access.
2. Attach the policy above (or add the user to a group with it).
3. Open the user → **Security credentials → Create access key → Application running outside AWS**.
4. Copy the access key ID and secret access key once. Store them only in the app's Providers form — never in git or screenshots.

## 4. Ensure networking exists

The adapter does not create networking:

- Default: it looks for the **default VPC** and a subnet in it, plus the VPC's **default security group**.
- Alternative: expand **Networking** in the creation wizard and supply an existing `subnet_id` (and optionally existing `security_group_ids`).
- If no default VPC/subnet/default security group exists and you supply none, creation fails with a clear validation message before `RunInstances` is called.

## 5. Account free-tier eligibility

- The catalog targets the credits-based **AWS Free plan** (launched 15 July 2025) instance types `t3.micro`, `t3.small`, `t4g.micro`, `t4g.small`. Legacy 12-month offers are not assumed.
- Provisioning requires `account_eligibility.status == "verified"`.
- The adapter checks eligibility with STS/account metadata and can only auto-verify accounts in specific cases; for most accounts an operator must explicitly confirm that the account is on the Free plan/credits.
- To mark accounts as verified, set `AWS_VERIFIED_ACCOUNT_IDS` in the server environment to a comma-separated list of 12-digit AWS account IDs (find yours via `aws sts get-caller-identity`). Only add accounts you have genuinely confirmed are eligible.
- Until verified, the app blocks provisioning with `requires_verification` — this is intentional fail-closed behaviour.

## 6. Region allowlist

`AWS_ALLOWED_REGIONS` defaults to `ap-south-1,us-east-1,us-west-2,eu-central-1`. Only listed regions are offered in the wizard and accepted by the policy engine. Change it in the server environment (and redeploy) if your account uses different regions.

## 7. Connect and validate

1. Open **Providers → AWS**.
2. Paste the access key ID and secret (and session token if temporary credentials), optionally add a label.
3. Click **Validate & connect AWS**. The app calls `sts:GetCallerIdentity` and `ec2:DescribeRegions`.
4. On success the credential is encrypted and stored; only sanitized metadata (account ID, ARN, user ID) is shown.
5. Use **Check account eligibility** to confirm whether provisioning is allowed (`verified`) or blocked (`requires_verification` / `ineligible`).

## 8. Cost-safety reminders

- AWS Free plan credits are consumed by EC2/EBS usage; paid billing can begin when credits run out or the plan is converted.
- Public IPv4 addresses cost about **$0.005/hour** and are **blocked by this app** for provisioning (`assign_public_ip: true`).
- EBS root volume is capped at 30 GB; larger volumes and snapshots are billable.
- Data transfer out beyond free allowances, Elastic IPs and other services are not covered by the policy engine and remain your responsibility.
- Stopping or terminating instances in the app acts on your real AWS account. Terminate requires explicit confirmation.
