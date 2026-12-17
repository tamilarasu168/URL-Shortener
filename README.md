[README (1).md](https://github.com/user-attachments/files/36479408/README.1.md)
# AWS URL Shortener (Serverless)

A production-ready serverless URL shortener built with **AWS Lambda + API Gateway + DynamoDB**, deployed as Infrastructure-as-Code via the **AWS Serverless Application Model (SAM)**.

## Architecture

```
                 POST /shorten                        GET /{short_code}
  Client ──────────────────────► API Gateway ──► CreateShortUrl (Lambda)
                                     │                    │
                                     │                    ▼
                                     │             DynamoDB (UrlMappings)
                                     │             short_code → long_url
                                     │                    │
  Client ◄──── 301 Redirect ◄── API Gateway ◄── RedirectUrl (Lambda)
```

- **POST /shorten** - body `{"long_url": "https://..."}` → returns a short URL
- **GET /{short_code}** - 301 redirect to the original URL + click counter increment

## Features

- Unique 6-character base62 short codes with collision retry (5 attempts)
- Collision-safe writes via DynamoDB `ConditionExpression`
- Click analytics (atomic `ADD clicks` counter per short URL)
- CORS enabled for browser clients
- Least-privilege IAM: each Lambda can only touch the DynamoDB table it needs
- Input validation (http/https only)
- 10 local unit tests with mocked DynamoDB (no AWS account needed to run tests)

## Project Structure

```
url-shortener-aws/
├── template.yaml           # SAM template (API, Lambdas, DynamoDB, IAM)
├── src/
│   ├── create_url/app.py   # POST /shorten handler
│   └── redirect/app.py     # GET /{short_code} handler
├── tests/
│   ├── test_local.py       # Unit tests (mocked DynamoDB)
│   └── test_api.sh         # End-to-end tests against deployed API
├── requirements-dev.txt    # Test dependencies
├── samconfig.toml.example  # Example SAM deployment config
└── README.md
```

## Prerequisites

1. **AWS CLI** configured (`aws configure`) with an account that can create Lambda/API Gateway/DynamoDB/IAM resources
2. **SAM CLI** - install via [aws-sam-cli](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
3. **Python 3.12** (matches the Lambda runtime)

## Deploy

```bash
# 1. Build
sam build

# 2. First-time deploy (guided - creates a saved config)
sam deploy --guided

# Subsequent deploys
sam deploy
```

During `--guided`, accept the defaults; SAM creates the stack `url-shortener` and prints the API base URL in the outputs.

## Test After Deployment

```bash
# Set your API base URL from the deploy output
API=https://<api-id>.execute-api.<region>.amazonaws.com/Prod

# Create a short URL
curl -s -X POST "$API/shorten" \
  -H "Content-Type: application/json" \
  -d '{"long_url": "https://github.com/tamilarasu168"}'

# Response: {"short_url": ".../abc123", "short_code": "abc123", ...}

# Follow the redirect
curl -s -o /dev/null -w "%{http_code} -> %{redirect_url}\n" "$API/abc123"

# Or run the full end-to-end script
API="$API" bash tests/test_api.sh
```

## Run Local Unit Tests

```bash
pip install -r requirements-dev.txt   # boto3 + botocore (for ClientError)
python3 tests/test_local.py
```

## Cleanup (avoid charges)

```bash
sam delete   # removes the stack, API Gateway, Lambdas and DynamoDB table
```

## Cost

- Lambda: 1M free requests/month
- API Gateway: 1M free calls/month (first 12 months)
- DynamoDB: 25 GB free tier (always free)
- Typical hobby usage: **$0/month**

## Concepts Demonstrated

- Serverless architecture (Lambda + API Gateway + DynamoDB)
- SAM Infrastructure-as-Code
- Least-privilege IAM policies scoped to table ARN
- Conditional writes for collision safety
- Atomic counter updates (`ADD clicks`)
- API Gateway Lambda Proxy Integration + CORS
- Unit testing Lambda handlers with mocked boto3
