"""Build and publish Andaaz through two tagged CloudFormation stacks."""

import argparse
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

if __name__ == "__main__":
    import bootstrap  # noqa: F401

import httpx
from botocore.exceptions import ClientError, WaiterError

from scripts.configure_secrets import parameter_exists
from scripts.doctor import ROOT, TAGS, Blocked, allowance, authenticated, run, settings
from scripts.scan import inspect

FOUNDATION = "andaaz-foundation"
BACKEND = "andaaz-backend"
FRONTEND = ROOT / "frontend"
IMAGE = "andaaz-worker:local"
LIMITS = {
    "WorkerMemory": "WORKER_MEMORY_MB",
    "MaxBytes": "MAX_BYTES",
    "MaxSeconds": "MAX_SECONDS",
    "UserDailyLimit": "USER_DAILY_LIMIT",
    "GlobalDailyLimit": "GLOBAL_DAILY_LIMIT",
    "MaxFrames": "MAX_FRAMES",
    "MaxModelCalls": "MAX_MODEL_CALLS",
    "MaxOutputTokens": "MAX_OUTPUT_TOKENS",
    "MatchWindow": "MATCH_WINDOW_SECONDS",
    "Processing": "PROCESSING_ENABLED",
    "Model": "GEMINI_MODEL",
}


def stack(cfn, name):
    try:
        result = cfn.describe_stacks(StackName=name)["Stacks"][0]
    except ClientError as exc:
        error = exc.response["Error"]
        if error["Code"] == "ValidationError" and "does not exist" in error["Message"]:
            return None
        raise
    if not all(tag in result.get("Tags", []) for tag in TAGS):
        raise Blocked("Stack ownership check failed for " + name)
    return result


def outputs(result):
    return {o["OutputKey"]: o["OutputValue"] for o in result["Outputs"]}


def apply_stack(cfn, name, template, params):
    args = {
        "StackName": name,
        "TemplateBody": (ROOT / "infra" / template).read_text(encoding="utf-8"),
        "Parameters": [{"ParameterKey": k, "ParameterValue": str(v)} for k, v in params.items()],
        "Tags": TAGS,
        "Capabilities": ["CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND"],
    }
    current = stack(cfn, name)
    if current and current["StackStatus"] == "ROLLBACK_COMPLETE":
        raise Blocked("Inspect failed initial stack events and retained resources for " + name)
    action = "update" if current else "create"
    print(f"CloudFormation {action} {name}")
    try:
        getattr(cfn, action + "_stack")(**args)
        cfn.get_waiter(f"stack_{action}_complete").wait(
            StackName=name, WaiterConfig={"Delay": 10, "MaxAttempts": 180}
        )
    except ClientError as exc:
        if current and "No updates are to be performed" in exc.response["Error"]["Message"]:
            return outputs(current)
        raise
    except WaiterError:
        for event in cfn.describe_stack_events(StackName=name)["StackEvents"]:
            if event["ResourceStatus"].endswith("_FAILED"):
                reason = event.get("ResourceStatusReason", "")
                denied = re.findall(r"\b[a-z0-9-]+:[A-Z][A-Za-z]+\b", reason)
                print(event["LogicalResourceId"], event["ResourceStatus"], *sorted(set(denied)))
        raise Blocked("Inspect CloudFormation Events for " + name) from None
    return outputs(stack(cfn, name))


def package(directory):
    """Stable ZIP metadata keeps unchanged deployments idempotent."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise Blocked("Unexpected symlink in build output")
            if path.is_file() and "__pycache__" not in path.parts:
                info = zipfile.ZipInfo(path.relative_to(directory).as_posix())
                info.external_attr = 0o100644 << 16
                info.create_system = 3
                bundle.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    return archive.getvalue()


def build_api():
    with tempfile.TemporaryDirectory() as directory:
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--target",
                directory,
                "--python-platform",
                "x86_64-manylinux_2_34",
                "--python-version",
                "3.12",
                "--only-binary",
                ":all:",
                "--no-deps",
                "-r",
                "requirements.txt",
            ],
            cwd=ROOT,
            check=True,
        )
        for src in (ROOT / "backend").rglob("*.py"):
            rel = src.relative_to(ROOT)
            inspect(rel.as_posix(), src.read_bytes())
            dest = directory / rel
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(src, dest)
        return package(Path(directory))


def prepared_weights():
    # Never send the rest of .andaaz to BuildKit, even if the model cache is dirty.
    from backend.pipeline.weights import HASHES, digest

    folder = ROOT / ".andaaz/models/whisper-small"
    if folder.is_dir() and not folder.is_symlink() and not folder.is_junction():
        files = list(folder.iterdir())
        if {path.name for path in files} == set(HASHES) and all(
            path.is_file() and not path.is_symlink() and digest(path) == HASHES[path.name]
            for path in files
        ):
            return ["--build-context", "prepared=.andaaz/models/whisper-small"]
    return []


def build_image():
    for path in [
        ROOT / "media/Dockerfile",
        ROOT / "media-requirements.txt",
        *(ROOT / "backend").rglob("*.py"),
    ]:
        inspect(path.relative_to(ROOT).as_posix(), path.read_bytes())
    subprocess.run(
        [
            "docker",
            "buildx",
            "build",
            "--platform",
            "linux/amd64",
            "--load",
            "--provenance=false",
            "--sbom=false",
            *prepared_weights(),
            "-t",
            IMAGE,
            "-f",
            "media/Dockerfile",
            ".",
        ],
        check=True,
        cwd=ROOT,
    )
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp",
            "--entrypoint",
            "python",
            IMAGE,
            "-c",
            "import backend.worker, faster_whisper, cv2; assert backend.worker.handler",
        ],
        check=True,
        cwd=ROOT,
    )


def push_image(ecr, repository):
    registry, repo = repository.split("/", 1)
    tag = (
        subprocess.check_output(
            ["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"], text=True
        )
        .strip()
        .removeprefix("sha256:")
    )

    def digest():
        return ecr.describe_images(repositoryName=repo, imageIds=[{"imageTag": tag}])[
            "imageDetails"
        ][0]["imageDigest"]

    try:
        sha = digest()
    except ecr.exceptions.ImageNotFoundException:
        credentials = ecr.get_authorization_token()["authorizationData"][0]
        if credentials["proxyEndpoint"] != "https://" + registry:
            raise Blocked("Unexpected ECR registry")
        remote = repository + ":" + tag
        subprocess.run(["docker", "tag", IMAGE, remote], check=True)
        host = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True
        ).strip()
        # Keep the ECR login outside the checkout and the operator's Docker credential store.
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "config.json").write_text(
                json.dumps({"auths": {registry: {"auth": credentials["authorizationToken"]}}}),
                encoding="utf-8",
            )
            subprocess.run(
                ["docker", "--config", directory, "--host", host, "push", remote],
                check=True,
                capture_output=True,
            )
        sha = digest()
    return repository + "@" + sha


def runtime_config(foundation, backend, config):
    origin = foundation["Origin"]
    if not re.fullmatch(r"https://main\.d[a-z0-9]+\.amplifyapp\.com", origin) or origin != (
        f"https://main.{foundation['AppId']}.amplifyapp.com"
    ):
        raise Blocked("Unexpected Amplify domain")
    if not re.fullmatch(
        r"https://[a-z0-9]+\.execute-api\.[a-z0-9-]+\.amazonaws\.com/api", backend["ApiBase"]
    ):
        raise Blocked("Unexpected API URL")
    if not re.fullmatch(
        r"https://andaaz-d[a-z0-9]+\.auth\.[a-z0-9-]+\.amazoncognito\.com", backend["CognitoDomain"]
    ):
        raise Blocked("Unexpected Cognito URL")
    return {
        "mode": "cloud",
        "apiBase": backend["ApiBase"],
        "clientId": backend["ClientId"],
        "cognitoDomain": backend["CognitoDomain"],
        "redirectUri": origin + "/callback",
        "logoutUri": origin + "/",
        "maxBytes": int(config["MAX_BYTES"]),
        "maxSeconds": int(config["MAX_SECONDS"]),
    }


def build_frontend(public, config):
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm or any(FRONTEND.glob(".env*")):
        raise Blocked("Check npm and remove private settings from frontend/")
    safe_env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("VITE_", "GEMINI_", "GOOGLE_", "AWS_"))
    }
    for command in [["ci"], ["run", "build"]]:
        subprocess.run([npm, *command], cwd=FRONTEND, check=True, env=safe_env)
    dist = FRONTEND / "dist"
    (dist / "runtime-config.json").write_text(json.dumps(public), encoding="utf-8")
    for path in dist.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            inspect(path.relative_to(ROOT).as_posix(), data)
            key = config["GEMINI_API_KEY"].encode()
            if b"GEMINI_API_KEY" in data or (key and key in data):
                raise Blocked("Private setting in browser bundle")
    return package(dist)


def publish(amplify, app_id, bundle):
    branch = {"appId": app_id, "branchName": "main"}
    upload = amplify.create_deployment(**branch)
    if not upload["zipUploadUrl"].startswith("https://"):
        raise Blocked("Unexpected artifact destination")
    response = httpx.put(upload["zipUploadUrl"], content=bundle, timeout=180)
    if not response.is_success:
        raise Blocked(f"Amplify artifact upload HTTP {response.status_code}")
    job = dict(**branch, jobId=upload["jobId"])
    amplify.start_deployment(**job)
    for _ in range(120):
        status = amplify.get_job(**job)["job"]["summary"]["status"]
        if status == "SUCCEED":
            return
        if status in ("FAILED", "CANCELLED"):
            raise Blocked("Amplify deployment " + status)
        time.sleep(5)
    raise Blocked("Amplify deployment polling timed out")


def smoke(public):
    origin = public["logoutUri"].rstrip("/")
    with httpx.Client(timeout=30) as client:
        for route in ["/", "/sample", "/callback"]:
            response = client.get(origin + route)
            if response.status_code != 200 or "text/html" not in response.headers.get(
                "content-type", ""
            ):
                raise Blocked("Check Amplify SPA routing")
        if client.get(origin + "/runtime-config.json").json() != public:
            raise Blocked("Published runtime config mismatch")
        api = public["apiBase"]
        result = client.get(api + "/config", headers={"Origin": origin})
        if result.status_code != 200 or result.headers.get("access-control-allow-origin") != origin:
            raise Blocked("Verify API startup and CORS")
        if client.get(api + "/missing").status_code != 404:
            raise Blocked("API 404 check failed")
        if client.get(api + "/sample").status_code != 200:
            raise Blocked("Public recipe request failed")
        headers = {
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        }
        preflight = client.options(api + "/jobs", headers=headers)
        if (
            not preflight.is_success
            or preflight.headers.get("access-control-allow-origin") != origin
        ):
            raise Blocked("Authenticated request preflight failed")
        if client.get(api + "/jobs", headers={"Authorization": "Bearer local"}).status_code != 401:
            raise Blocked("Production must reject development authentication")
        login = client.get(
            public["cognitoDomain"] + "/oauth2/authorize",
            params={
                "client_id": public["clientId"],
                "redirect_uri": public["redirectUri"],
                "response_type": "code",
                "scope": "openid",
                "state": secrets.token_urlsafe(24),
                "code_challenge_method": "S256",
                "code_challenge": secrets.token_urlsafe(32),
            },
        )
        if not login.is_redirect or "/login" not in login.headers["location"]:
            raise Blocked("Inspect Cognito login and callback URLs")
        media = client.get(origin + "/sample.mp4", headers={"Range": "bytes=0-127"})
        if media.status_code not in (200, 206) or "video/" not in media.headers.get(
            "content-type", ""
        ):
            raise Blocked("Sample media check failed")
    print("Published and smoke checked", origin)


def maintenance(config, disable):
    cfn = authenticated(config).client("cloudformation")
    current = stack(cfn, BACKEND)
    if not current:
        raise Blocked("Backend stack missing")
    params = {item["ParameterKey"]: item["ParameterValue"] for item in current["Parameters"]}
    if disable:
        if params["Processing"] != "false":
            cfn.update_stack(
                StackName=current["StackId"],
                UsePreviousTemplate=True,
                Parameters=[
                    {
                        "ParameterKey": k,
                        **(
                            {"ParameterValue": "false"}
                            if k == "Processing"
                            else {"UsePreviousValue": True}
                        ),
                    }
                    for k in params
                ],
                Capabilities=["CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND"],
            )
            cfn.get_waiter("stack_update_complete").wait(StackName=current["StackId"])
        print("Processing disabled. Keep PROCESSING_ENABLED=false in .env until ready to resume.")
        return
    foundation = stack(cfn, FOUNDATION)
    if not foundation:
        raise Blocked("Hosting stack missing")
    smoke(
        runtime_config(
            outputs(foundation),
            outputs(current),
            {v: params[k] for k, v in LIMITS.items() if k in params},
        )
    )


def check_provider(session, config):
    if config["PROCESSING_ENABLED"] == "false":
        print("Publishing with upload and processing paused on both Lambdas.")
        return
    if config["GEMINI_FREE_TIER_VERIFIED"].lower() != "true":
        raise Blocked("Verify Gemini free tier before deployment")
    if not parameter_exists(session.client("ssm")):
        raise Blocked("Run python scripts/configure_secrets.py first")


def deploy(config):
    session = authenticated(config)
    allowance(session, config)
    check_provider(session, config)
    params = {k: config[v] for k, v in LIMITS.items()}
    cfn = session.client("cloudformation")
    existing = stack(cfn, BACKEND) or {}
    prior = {p["ParameterKey"]: p["ParameterValue"] for p in existing.get("Parameters", [])}
    limits = session.client("lambda").get_account_settings()["AccountLimit"]
    # Existing reservations have already been subtracted from the reported regional pool.
    reserve = (
        prior.get("ReserveWorker") == "true"
        or limits.get("UnreservedConcurrentExecutions", 0) >= 102
    )
    if not reserve:
        print("Regional reservation unavailable. Reducing job caps to two per day.")
        for key in ("UserDailyLimit", "GlobalDailyLimit"):
            params[key] = str(min(2, int(params[key])))
    api = build_api()
    build_image()
    foundation = apply_stack(cfn, FOUNDATION, "foundation.yaml", {})
    worker = push_image(session.client("ecr"), foundation["ImageRepository"])
    key = "api/" + hashlib.sha256(api).hexdigest() + ".zip"
    bucket = foundation["ArtifactsBucket"]
    session.client("s3").put_object(Bucket=bucket, Key=key, Body=api)
    backend = apply_stack(
        cfn,
        BACKEND,
        "template.yaml",
        dict(
            **params,
            Origin=foundation["Origin"],
            DomainPrefix="andaaz-" + foundation["AppId"],
            ArtifactBucket=bucket,
            ApiKeyPath=key,
            WorkerImage=worker,
            ReserveWorker=str(reserve).lower(),
        ),
    )
    public = runtime_config(foundation, backend, config)
    bundle = build_frontend(public, config)
    publish(session.client("amplify"), foundation["AppId"], bundle)
    smoke(public)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-api", action="store_true", help="Package Linux dependencies only")
    parser.add_argument("--check-image", action="store_true", help="Build and import-test locally")
    ops = parser.add_mutually_exclusive_group()
    ops.add_argument("--smoke", action="store_true", help="Check the existing deployment")
    ops.add_argument("--disable-processing", action="store_true", help="Pause processing")
    args = parser.parse_args()
    if args.check_api or args.check_image:
        if args.check_api:
            print("API archive bytes", len(build_api()))
        if args.check_image:
            build_image()
        return
    if args.smoke or args.disable_processing:
        maintenance(settings(), args.disable_processing)
    else:
        deploy(settings())


if __name__ == "__main__":
    run(main)
