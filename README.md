# tfstack

Generate an AWS Terraform stack from a small spec file, then keep editing it by hand.

tfstack asks which AWS services you need, writes them to `infra.yaml`, and generates
the Terraform code from that file. Later you can `add` or `remove` services, and
your own code is never overwritten.

Services today: **VPC**, **Lambda**, **API Gateway** (HTTP API) and **S3**.

## Install

```bash
pip install .            # from a checkout; needs Python 3.9+
```

Applying the result needs Terraform 1.5 or newer.

## Quick start

Interactive:

```bash
tfstack init
cd <project>
terraform init
terraform plan
```

Non-interactive:

```bash
tfstack init --project shop-api --services vpc,lambda,apigw --defaults
tfstack add s3
tfstack remove s3
tfstack generate        # after editing infra.yaml by hand
tfstack check           # terraform fmt -check, init and validate
```

Use `-C DIR` to work on a project in another directory.

## Who owns which file

| File | Owner | Behaviour |
|---|---|---|
| `infra.yaml` | You (tfstack edits it on `add` and `remove`) | The source of truth |
| `tfstack_*.tf`, `tfstack.auto.tfvars` | tfstack | Rewritten on every run. Do not edit. |
| `custom.tf`, `backend.tf`, `.gitignore`, `src/lambda/*` | You | Created once, never overwritten |

Put your own resources in `custom.tf` or in new `.tf` files, and refer to generated
values such as `module.vpc.vpc_id` or `aws_s3_bucket.main.id`.

## The spec

```yaml
version: 1
project: shop-api
env: dev
region: eu-central-1
services:
  vpc:
    cidr: 10.0.0.0/16
    az_count: 2
    nat: false
  lambda:
    runtime: python3.12
    in_vpc: true
  apigw:
    auth: jwt            # none (default), jwt or iam
    jwt_issuer: https://cognito-idp.eu-central-1.amazonaws.com/eu-central-1_example
    jwt_audience: my-client-id   # comma-separated for several
    throttle_rate: 100   # requests per second
    throttle_burst: 50
  s3:
    versioning: true
```

Dependencies are checked when the spec is loaded:

- `apigw` needs `lambda`, because the API forwards requests to the function.
- `lambda` with `in_vpc: true` needs `vpc`.

`tfstack add` pulls in missing dependencies and asks their questions too.
`tfstack remove` refuses to remove a service that something else depends on.

## Safety

- The S3 bucket gets `prevent_destroy` when `env` is `prod`.
- With `nat: true`, every env except `prod` shares one NAT Gateway to keep costs down. `prod` gets one per AZ, so losing an AZ does not cut egress for the others.
- The HTTP API is always throttled. Set `auth` to `jwt` or `iam` for anything that is not public.
- tfstack never runs `terraform apply`. Read the plan first.
- Use the remote backend in `backend.tf` for anything shared, and never commit state.
- Commit `.terraform.lock.hcl`, which pins provider versions.

## Development

```bash
pip install -e ".[test]"
python3 -m unittest discover -s tests -v
```

## Roadmap

- `moved` blocks when a generated resource name changes, so renames do not destroy resources
- Import existing AWS resources into `infra.yaml`
- Generate a CI workflow with plan on pull requests and apply on merge
- More services and options

## License

MIT
