"""Safe operator diagnostics. No mutations, no provider requests unless requested."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    import bootstrap  # noqa: F401

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
TAGS = [{"Key": "Project", "Value": "GauravSRC/andaaz"}]
PARAMETER = "/andaaz/gemini"


class Blocked(Exception):
    """Safe to print. Do not include service payloads, credentials or account IDs."""


def settings():
    defaults = dotenv_values(ROOT / ".env.example", interpolate=False)
    local = dotenv_values(ROOT / ".env", interpolate=False)
    return {k: os.getenv(k, local.get(k, v)) or "" for k, v in defaults.items()}


def brief(error):
    if isinstance(error, Blocked):
        return str(error)
    if isinstance(error, ClientError):
        message = error.response["Error"]
        actions = set(re.findall(r"\b[a-z0-9-]+:[A-Z][A-Za-z]+\b", message.get("Message", "")))
        return f"{error.operation_name} {message['Code']} {' '.join(sorted(actions))}".strip()
    return type(error).__name__


def run(main):
    try:
        main()
    except Exception as error:  # noqa: BLE001 - never print service payloads
        raise SystemExit("Stopped. " + brief(error) + ". See docs/deployment.md.") from None


def authenticated(config):
    session = boto3.Session(
        profile_name=config["AWS_PROFILE"] or None, region_name=config["AWS_REGION"] or None
    )
    if not session.region_name:
        raise Blocked("Select the assigned region in AWS_REGION or your AWS profile")
    creds = session.get_credentials()
    if not creds or not creds.get_frozen_credentials().token:
        raise Blocked("Use aws login or aws sso login with a temporary session")
    identity = session.client("sts").get_caller_identity()
    if identity["Arn"].endswith(":root"):
        raise Blocked("Use a project deployment role")
    print(f"AWS session verified ({creds.method}, {session.region_name})")
    return session


def allowance(session, config):
    try:
        plan = session.client("freetier").get_account_plan_state()
        status = plan["accountPlanStatus"]
        kind = plan["accountPlanType"]
        credits = plan.get("accountPlanRemainingCredits", {})
        print(
            f"AWS plan {kind} {status}, credits {credits.get('amount', 'unknown')} "
            f"{credits.get('unit', '')}"
        )
        if status == "ACTIVE" and (kind == "FREE" or float(credits.get("amount", 0)) > 0):
            return
    except (ClientError, BotoCoreError) as error:
        print("Plan unavailable.", brief(error))
    if config["AWS_ALLOWANCE_VERIFIED"].lower() != "true":
        raise Blocked("Verify AWS allowances or credits before creating resources")
    print("Using operator verification of allowances.")


def probe_gemini(config):
    if config["GEMINI_FREE_TIER_VERIFIED"].lower() != "true":
        raise Blocked("Verify the selected model and project's Gemini free tier first")
    if not config["GEMINI_API_KEY"]:
        raise Blocked("Set GEMINI_API_KEY in the ignored .env")
    model = config["GEMINI_MODEL"]
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
        raise Blocked("Check GEMINI_MODEL")
    import io

    from google import genai
    from google.genai import types
    from PIL import Image

    image = io.BytesIO()
    Image.new("RGB", (64, 64), "yellow").save(image, "PNG")
    try:
        with genai.Client(
            api_key=config["GEMINI_API_KEY"],
            vertexai=False,
            http_options=types.HttpOptions(
                timeout=90000, retry_options=types.HttpRetryOptions(attempts=1)
            ),
        ) as client:
            response = client.models.generate_content(
                model=model,
                contents=[
                    "Name this color in one word.",
                    types.Part.from_bytes(data=image.getvalue(), mime_type="image/png"),
                ],
                config=types.GenerateContentConfig(
                    max_output_tokens=256,
                    thinking_config=types.ThinkingConfig(thinking_level="LOW")
                    if model == "gemini-4-hydrogen"
                    else None,
                ),
            )
            if "yellow" not in (response.text or "").lower():
                raise Blocked("Unexpected Gemini color response")
    except genai.errors.APIError as error:
        raise Blocked(f"Gemini request failed with status {error.code}") from None
    print("Multimodal Gemini probe succeeded for", model)


def services(session):
    # Read probes are diagnostic only. Narrow policies can legitimately deny list calls.
    checks = [
        ("cloudformation", "list_stacks", {}),
        ("amplify", "list_apps", {"maxResults": 1}),
        ("ecr", "describe_repositories", {"maxResults": 1}),
        ("lambda", "get_account_settings", {}),
        ("apigatewayv2", "get_apis", {"MaxResults": "1"}),
        ("dynamodb", "list_tables", {"Limit": 1}),
        ("s3", "list_buckets", {"MaxBuckets": 1}),
        ("ssm", "describe_parameters", {"MaxResults": 1}),
        ("cognito-idp", "list_user_pools", {"MaxResults": 1}),
        ("stepfunctions", "list_state_machines", {"maxResults": 1}),
        ("logs", "describe_log_groups", {"limit": 1}),
    ]
    for service, operation, args in checks:
        try:
            getattr(session.client(service), operation)(**args)
            print(service, "read OK")
        except (ClientError, BotoCoreError) as error:
            print(service, brief(error))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="Fail if AWS readiness is pending")
    parser.add_argument(
        "--probe-gemini",
        action="store_true",
        help="Submit one synthetic color swatch to the verified free-tier model",
    )
    args = parser.parse_args()
    print("Python", sys.version.split()[0])
    for name in ["uv", "node", "npm", "ffmpeg", "ffprobe", "docker", "aws", "sam"]:
        print(name, "found" if shutil.which(name) else "unavailable")
    if shutil.which("docker"):
        print(
            "Docker engine",
            "ready"
            if subprocess.run(
                ["docker", "info"], check=False, capture_output=True, timeout=20
            ).returncode
            == 0
            else "unavailable",
        )
    config = settings()
    print("Gemini key", "configured" if config["GEMINI_API_KEY"] else "missing")
    if args.probe_gemini:
        probe_gemini(config)
    try:
        session = authenticated(config)
        services(session)
        allowance(session, config)
    except (Blocked, ClientError, BotoCoreError) as error:
        if args.strict:
            raise
        print("AWS pending.", brief(error))


if __name__ == "__main__":
    run(main)
