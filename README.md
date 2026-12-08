# CloudKart: Highly Available E-Commerce Backend on AWS

A containerised e-commerce API running on AWS across two Availability Zones, defined entirely as code with **CloudFormation** (35 resources, one stack).
I first built every piece by hand in the console to learn each service, then converted it to a template and redeployed it from scratch to prove it is repeatable.

**Status:** deployed, tested and torn down (to avoid hourly costs). The whole environment comes back with one stack.

---

## Architecture

```mermaid
flowchart TB
    user([User / Browser]) -->|HTTP :80| alb

    subgraph vpc["VPC 10.0.0.0/16 (2 Availability Zones)"]
        subgraph pub["Public subnets"]
            alb["Application Load Balancer"]
            nat["NAT Gateway"]
        end
        subgraph priv["Private subnets"]
            ec2a["EC2 + Docker (AZ a)"]
            ec2b["EC2 + Docker (AZ b)"]
            rds[("RDS PostgreSQL<br/>encrypted, not public")]
        end
        alb -->|":8080"| ec2a
        alb -->|":8080"| ec2b
        ec2a --> rds
        ec2b --> rds
        ec2a -.->|outbound only| nat
        ec2b -.->|outbound only| nat
    end

    nat --> igw["Internet Gateway"]
    asg["Auto Scaling group<br/>min 2 / max 3, CPU target 50%"] -.-> ec2a
    asg -.-> ec2b
    ssm["SSM Parameter Store<br/>(SecureString DB password)"] -.-> ec2a
    ssm -.-> ec2b
    cw["CloudWatch alarms + dashboard"] --> sns["SNS email alerts"]
```

Traffic flow: **Internet → ALB → app servers → database.** Each hop is allowed only by a security group rule that references the previous tier, so the database can be reached only from the app servers.

## What is deployed

| Area | AWS services | Purpose |
|---|---|---|
| Network | VPC, 4 subnets (2 public, 2 private), Internet Gateway, NAT Gateway, route tables, security groups | Multi-AZ network; only the load balancer faces the internet |
| Compute | EC2 (Amazon Linux 2023), Launch Template, Auto Scaling group, Docker | API container on 2+ servers, scales on CPU |
| Load balancing | Application Load Balancer, target group with `/health` checks | Distributes traffic, removes unhealthy servers |
| Database | RDS PostgreSQL 16 (encrypted, private, not public) | Products and orders |
| Storage | S3 (private, versioned, encrypted) | Provisioned for product images |
| Security | IAM role with least-privilege policy, SSM Parameter Store (SecureString), Session Manager | No SSH keys, no stored credentials |
| Monitoring | CloudWatch alarms and dashboard, SNS email notifications | CPU and unhealthy-host alerts |
| IaC | CloudFormation | One template creates and deletes everything |

## Design decisions

- **Private subnets for servers and database.** Only the ALB has a public address; servers reach the internet through the NAT Gateway for package installs.
- **Chained security groups.** ALB accepts HTTP from anywhere; app servers accept port 8080 only from the ALB; the database accepts 5432 only from the app servers.
- **No secrets in code or the template.** The DB password lives in Parameter Store as a SecureString. CloudFormation reads it through a dynamic reference for RDS, and the servers fetch it at boot using their IAM role.
- **No SSH.** No key pairs and no port 22. I connect through SSM Session Manager.
- **IMDSv2 required** on the instances.
- **Self-healing.** The Auto Scaling group uses ELB health checks, so a failing server is replaced automatically. A 300-second grace period covers the first-boot Docker build.
- **Least privilege.** The instance role can read/write only the project's S3 bucket and read only `/cloudkart/*` parameters.

## Screenshots

> Screenshots 1, 3, 4 and 9 were taken from my first hand-built version of the same architecture. Screenshots 2, 5, 6, 7 and 8 are from the CloudFormation deployment.

**1. VPC resource map: 2 AZs, public and private subnets, Internet Gateway and NAT Gateway**
![VPC resource map](docs/images/1-vpc-resource-map.png)

**2. CloudFormation stack: CREATE_COMPLETE with outputs**
![Stack complete](docs/images/2-cloudformation-stack-complete.png)

**3. RDS PostgreSQL: Available, private (internet access gateway disabled)**
![RDS](docs/images/3-rds-postgresql-available.png)

**4. Target group: 2 of 2 targets healthy**
![Target group](docs/images/4-target-group-healthy.png)

**5. Auto Scaling group: 2 healthy instances in different Availability Zones**
![Auto Scaling](docs/images/5-auto-scaling-two-azs.png)

**6. Health check through the load balancer**
![Health](docs/images/6-alb-health-check.png)

**7. API response through the load balancer (product stored in RDS)**
![Products](docs/images/7-products-api-via-alb.png)

**8. CloudWatch dashboard: CPU, requests, healthy hosts**
![Dashboard](docs/images/8-cloudwatch-dashboard.png)

**9. S3 bucket with Block all public access enabled**
![S3](docs/images/9-s3-block-public-access.png)

## API

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check used by the load balancer |
| GET | `/products` | List products |
| POST | `/products` | Create a product |
| POST | `/orders` | Create an order |

The app is a small Flask service (`app/`) built into a Docker image on each server at boot. The infrastructure is the focus of this project.

## Deploy it yourself

**Prerequisites:** an AWS account, a public fork of this repo, and a SecureString parameter holding the database password:

```bash
aws ssm put-parameter --name /cloudkart/db_password --type SecureString --value 'CHOOSE-A-STRONG-PASSWORD'
```

**Create the stack** (console: CloudFormation → Create stack → upload `infra/cloudkart.yaml`, or CLI):

```bash
aws cloudformation create-stack \
  --stack-name cloudkart-stack \
  --template-body file://infra/cloudkart.yaml \
  --capabilities CAPABILITY_IAM \
  --parameters \
    ParameterKey=GitHubRepoUrl,ParameterValue=https://github.com/UrmilaPatil1495/cloudkart.git \
    ParameterKey=AlertEmail,ParameterValue=you@example.com
```

It takes about 15-20 minutes. Then open the `AppUrl` output and test:

```bash
curl http://<AppUrl>/health
curl http://<AppUrl>/products
```

**Delete everything:**

```bash
aws cloudformation delete-stack --stack-name cloudkart-stack
```

## Cost control

The NAT Gateway, load balancer, RDS instance and EC2 servers are billed by the hour. I set an AWS Budget alert before starting, took screenshots, and deleted the stack straight after testing. Leftover Elastic IPs are the usual surprise charge, so I checked for them after cleanup.

## What I learned

- **Console wording changes.** The NAT Gateway form offers Zonal and Regional modes; Zonal (one subnet) matches this design.
- **Aurora vs RDS.** The RDS console leads with Aurora; plain RDS PostgreSQL on `db.t3.micro` is the cheaper choice for a demo.
- **Deletion order matters.** Servers, then load balancer and target group, then database and NAT, then the VPC. CloudFormation handles this ordering automatically, which is a strong argument for IaC.
- **First-boot timing.** Servers build the Docker image on boot, so health checks need a grace period.
- **Debugging.** Reading the first `CREATE_FAILED` event and the cloud-init log is the fastest way to find the cause.

## Roadmap (not built yet)

- Cognito login and API Gateway in front of the API
- Static frontend on S3 + CloudFront, custom domain with Route 53 and HTTPS with ACM
- Order workflow with SNS, SQS, Lambda and SES
- CI/CD pipeline to build and deploy the container automatically
- AWS WAF on the entry point
