# Deploying Andaaz

[Open the verified site](https://main.d1ylxt9kkqzrh3.amplifyapp.com). The Sydney pilot uses two project-tagged stacks and a manual Amplify deployment. The hosted configuration uses Gemini 3.5 Flash-Lite and a 3,008 MiB worker. The regional concurrency pool of 10 triggered the two-job daily cap. [Acceptance results](evaluation.md) include a real Cognito login, browser upload and Standard execution.

## Accounts and prerequisites

Run PowerShell in the repository root. Use Python 3.12, uv 0.8.12, Node 22.14.0 with npm 10, [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with Linux containers and Buildx, and [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). Keep several GB free for CPU packages, FFmpeg and Whisper weights. The operator scripts use the CloudFormation [SAM transform](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_CreateStack.html) through boto3. The SAM CLI is optional.

```powershell
python -m pip install uv==0.8.12
uv sync --locked --extra media
npm.cmd ci --prefix frontend
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python scripts/doctor.py
```

1. Check the [AWS account](https://console.aws.amazon.com/), [plan and credits](https://console.aws.amazon.com/billing/home#/credits) and [service availability](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html). Use the region assigned to the project. The deployment assumes standard commercial AWS endpoints with classic Amplify Hosting and all services in both templates available in that region. A missing permission or plan restriction may block deployment. Keep the current account plan.
2. Select a non-root project deployment identity. Use [temporary console login](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html) with `aws login --profile andaaz` or [IAM Identity Center](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html) with `aws configure sso --profile andaaz` followed by `aws sso login --profile andaaz`. An existing configured profile also works. The locked development group includes [boto3 with CRT](https://docs.aws.amazon.com/sdkref/latest/guide/feature-login-credentials.html). Set `AWS_PROFILE` and `AWS_REGION` in the root `.env`. Verify the selected account privately with `aws sts get-caller-identity --profile andaaz` if using that profile.
3. In [Google AI Studio](https://aistudio.google.com/api-keys), choose a free-tier project, verify its model access, quotas and [pricing](https://aistudio.google.com/docs/pricing#gemini-4-hydrogen), then put its API key in the root `.env`. The repository default is `gemini-4-hydrogen`. During release it timed out and returned a service unavailable error. We explicitly selected [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) after checking [free tier availability](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) and probing the tagged SSM key. Set `GEMINI_FREE_TIER_VERIFIED=true` only after verifying that specific project and model. A successful request cannot establish billing tier. Recheck before changing models. No automatic provider fallback. Google can use free-tier inputs and outputs to improve products. Review [Google's terms](https://aistudio.google.com/docs/terms) before sending transcripts and selected frames. Only use consented, non-sensitive material.

## Settings

Shell environment values take precedence over the ignored root `.env`. Keep credentials out of `frontend/`, command arguments, logs, build inputs and screenshots.

| Name | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Secret used for local processing and initial transfer. The worker reads the [Standard SecureString](https://docs.aws.amazon.com/systems-manager/latest/userguide/secure-string-parameter-kms-encryption.html) at `/andaaz/gemini`, encrypted using the AWS managed SSM key. |
| `GEMINI_MODEL`, `GEMINI_FREE_TIER_VERIFIED` | Server model and local operator verification. |
| `AWS_PROFILE`, `AWS_REGION` | Local deployment session and region. Lambda gets its region and temporary credentials from AWS. |
| `AWS_ALLOWANCE_VERIFIED` | Defaults to false. The script checks [GetAccountPlanState](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_freetier_GetAccountPlanState.html) for an active free plan or positive active credits. Set true only after independently verifying adequate eligible allowances or credits if the API cannot establish them. |
| `APP_MODE`, `WHISPER_MODEL` | Local development mode and Whisper variant. The deployment fixes these to `cloud` and multilingual `small`. |
| `MAX_SECONDS`, `MAX_BYTES` | 180 and 104857600 by default, also the deployment maxima. |
| `USER_DAILY_LIMIT`, `GLOBAL_DAILY_LIMIT` | 3 and 10 new jobs per UTC day by default, including abandoned uploads. |
| `MAX_FRAMES`, `MAX_MODEL_CALLS`, `MAX_OUTPUT_TOKENS`, `MATCH_WINDOW_SECONDS` | 16 selected frames, 6 calls per job including repairs, 4096 output tokens per request and a 12-second search window. Keep enough requests for speech and batches of eight frames. |
| `PROCESSING_ENABLED` | Set false to disable new uploads and stage work. |
| Generated Lambda settings | `TABLE`, `BUCKET`, `STATE_MACHINE_ARN`, `USER_POOL_ID`, `CLIENT_ID`, `FRONTEND_ORIGIN`, `GEMINI_PARAMETER` are wired by the stack where required. |
| Generated public settings | `frontend/dist/runtime-config.json` holds `mode`, `apiBase`, `clientId`, `cognitoDomain`, `redirectUri`, `logoutUri`, `maxBytes` and `maxSeconds`. |

## IAM scope and costs

Review [foundation.yaml](../infra/foundation.yaml) and [template.yaml](../infra/template.yaml). The deployer must be able to manage these stacks, their project resources and tags, including create, read, update, rollback and delete. It needs CloudFormation stack and event access, S3 artifact writes, bucket listing and cleanup, ECR authorization, layer push, image read and repository policy management, Lambda account settings, Amplify deployment and job APIs, SSM parameter and tag access, and Step Functions execution listing. Permit management of the project's API Gateway HTTP API, Lambda functions, DynamoDB table, Cognito pool/domain/client, CloudWatch log groups, state machine and generated IAM roles with inline policies. Scope `iam:PassRole` to those roles and their Lambda or Step Functions services. `CAPABILITY_IAM` and `CAPABILITY_AUTO_EXPAND` acknowledge stack behavior without granting permissions. Diagnostic list calls may fail under narrowly scoped policies. Never grant general administrator access to fix a denied operation.

Charges depend on the account and actual use, including idle storage for tagged ECR images, S3 artifacts, media, table data, log retention and hosting traffic. Check [AWS Budgets](https://console.aws.amazon.com/billing/home#/budgets) and credit eligibility. Alerts are notifications and cannot guarantee a spending cap. The API throttles traffic and DynamoDB transactions enforce daily job limits. Where the regional concurrency quota allows, the worker has two reserved slots. On smaller accounts both daily limits are lowered to at most two in lieu of a reservation. This limits new jobs and allows bursts around the UTC boundary. The worker uses `WORKER_MEMORY_MB` (2,048–4,096 MiB, default 3,008), 2048 MiB temporary space and an 840-second invocation limit. Measure real pilot latency before increasing use. Retries are bounded and can repeat a provider request.

## Publish or redeploy

```powershell
# Values for the existing Sydney pilot. Use a verified profile and project.
$env:AWS_PROFILE = 'andaaz'
$env:AWS_REGION = 'ap-southeast-2'
$env:GEMINI_MODEL = 'gemini-3.5-flash-lite'
python scripts/doctor.py --strict --probe-gemini
uvx --from cfn-lint==1.63.0 cfn-lint infra/foundation.yaml infra/template.yaml
python scripts/check.py
python scripts/configure_secrets.py --verify-match
python scripts/deploy.py
```

Stop on any failed command. Strict mode fails on missing AWS readiness. List permissions remain diagnostic. The probe checks one synthetic color swatch. The optional `--verify-match` compares the local key and decrypted, tagged parameter in memory. Only the worker role can retrieve the secret among the runtime roles. A deployment with `PROCESSING_ENABLED=false` pauses uploads and worker processing and can publish the public sample before provider setup. Enabled deployment requires the verified tier and project parameter. The SSM helper leaves existing project values intact and refuses unrelated parameters. For a verified replacement key, run `python scripts/configure_secrets.py --rotate`. The key can be removed from local settings after transfer if local inference is no longer needed.

Run `python scripts/deploy.py` again for subsequent releases. To isolate packaging issues without publishing, use `python scripts/deploy.py --check-api` and `python scripts/deploy.py --check-image`. They download dependencies and model artifacts as needed. The full release does the following.

1. Builds a Linux x86-64 API ZIP and a single-architecture media image locally. Imports the container entry point with networking disabled.
2. Creates or updates `andaaz-foundation` with a classic Amplify WEB app, manual `main` branch, private ECR repository and artifact bucket. Derives the frontend origin without publishing a build.
3. Pushes the worker image by content identity and references its digest. Uploads the API archive by SHA-256. Creates or updates `andaaz-backend` with that origin, exact CORS, private storage, auth, roles and workflow.
4. Verifies public stack outputs, builds Vite and packages the contents of `dist` including the public runtime config. Calls Amplify [CreateDeployment](https://docs.aws.amazon.com/amplify/hosting/APIReference/API_CreateDeployment.html), uploads to the private URL, calls [StartDeployment](https://docs.aws.amazon.com/amplify/hosting/APIReference/API_StartDeployment.html) and polls for success. This is a [manual static deployment](https://docs.aws.amazon.com/amplify/hosting/userguide/manual-deploys.html). SPA rewrites cover named frontend routes only.
5. Checks root and deep links, public configuration and sample, media response, API CORS, 404 behavior, rejection of development authentication and the [Cognito code flow](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html) redirect. Repeat with `python scripts/deploy.py --smoke` if DNS propagation delays the first run.

## Verify the pilot

For another installation use `andaaz-backend` output `UserPoolId` in the [Cognito console](https://console.aws.amazon.com/cognito/) to create two authorized pilot identities. Registration is restricted to admin-created users. Avoid sending invitations without consent. In separate browser profiles, sign in through the hosted UI, check the callback and sign-out, and let a session expire to confirm reauthentication. Upload one short consented Hindi/Hinglish clip. Check S3 upload progress, job stages, actual playback, correction, saved revision and deletion. The other identity must receive a 404 for the first identity's job, recipe and media requests. On a two-job account reserve the second grant for a disposable failure case and deletion. Never delete counters to retry. Inspect the source hash, original revision, status and state history without publishing identifiers. Inspect execution status in [Step Functions](https://console.aws.amazon.com/states/) and duration, errors, throttles and log groups `/aws/lambda/andaaz-api` and `/aws/lambda/andaaz-worker` in [CloudWatch](https://console.aws.amazon.com/cloudwatch/). Keep tokens, signed URLs, personal data, screenshots of private footage and provider payloads private. Request Step Functions history with `includeExecutionData=False` and retain only state names and times in public reports. The release used reserved-domain pilot addresses with suppressed invitations. The handoff login is outside Git.

## Recovery and cleanup

- For expired credentials, repeat login. For a failed stack inspect [CloudFormation Events](https://console.aws.amazon.com/cloudformation/), identify the denied action or quota, resolve the specific permission or eligibility issue and retry. An initial `ROLLBACK_COMPLETE` stack must be removed before recreation. Check the individual failed stack for retained resources before removing it. Avoid deleting a working installation to repair a failed update.
- Run `python scripts/deploy.py --disable-processing` for an existing stack and set `PROCESSING_ENABLED=false` for future releases. Configuration rollout takes time. In-flight external work may complete. To resume, restore true and redeploy. Quota errors require a reset or smaller workload.
- Lifecycle rules expire pending uploads after one day and job objects after 30 days. DynamoDB TTL cleanup is asynchronous. Lambda logs expire after 14 days. Keep active and rollback image digests and API ZIPs available. Tagged images and ZIPs remain until manually retired or the project is removed.
- Preview with `python scripts/teardown.py`. Verify the account suffix, region and resource list. Pause processing and wait for jobs and outstanding upload permissions to finish. Export any recipes you need. **Permanent deletion removes stored recordings, recipes, pilot accounts, deployment artifacts, hosting and the project secret.** Only then run `python scripts/teardown.py --confirm DELETE-ANDAAZ-DATA`. It checks stack and parameter ownership, empties project buckets, waits for backend and foundation deletion and removes the tagged SSM parameter. Review any retained replacements separately. Remove the local key and revoke unused API keys at Google AI Studio.
