"""Transfer one project-owned Standard SecureString. Never log parameter data."""

import argparse
import hmac

if __name__ == "__main__":
    import bootstrap  # noqa: F401

from scripts.doctor import PARAMETER, TAGS, Blocked, allowance, authenticated, run, settings


def parameter_exists(ssm):
    try:
        param = ssm.get_parameter(Name=PARAMETER, WithDecryption=False)["Parameter"]
    except ssm.exceptions.ParameterNotFound:
        return False
    tags = ssm.list_tags_for_resource(ResourceType="Parameter", ResourceId=PARAMETER)["TagList"]
    if param["Type"] != "SecureString" or not all(tag in tags for tag in TAGS):
        raise Blocked("An unrelated SSM parameter exists at the project path")
    return True


def configure(ssm, config, rotate=False):
    exists = parameter_exists(ssm)
    if exists and not rotate:
        print("Project SecureString already exists. Use --rotate to replace its value.")
        return
    key = config["GEMINI_API_KEY"]
    if not key or config["GEMINI_FREE_TIER_VERIFIED"].lower() != "true":
        raise Blocked("Configure GEMINI_API_KEY and verify its free tier in .env")
    options = {"Overwrite": True} if exists else {"Overwrite": False, "Tags": TAGS}
    ssm.put_parameter(Name=PARAMETER, Value=key, Type="SecureString", Tier="Standard", **options)
    print("Stored project SecureString.")


def verify_match(ssm, config):
    if not parameter_exists(ssm):
        raise Blocked("Missing project SecureString")
    value = ssm.get_parameter(Name=PARAMETER, WithDecryption=True)["Parameter"]["Value"]
    if not config["GEMINI_API_KEY"] or not hmac.compare_digest(value, config["GEMINI_API_KEY"]):
        raise Blocked("SecureString differs from the local key. Verify before rotation")
    print("Tagged SecureString matches the configured local key.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rotate", action="store_true")
    parser.add_argument(
        "--verify-match",
        action="store_true",
        help="Compare with .env in memory after configuration",
    )
    args = parser.parse_args()
    config = settings()
    session = authenticated(config)
    allowance(session, config)
    ssm = session.client("ssm")
    configure(ssm, config, args.rotate)
    if args.verify_match:
        verify_match(ssm, config)


if __name__ == "__main__":
    run(main)
