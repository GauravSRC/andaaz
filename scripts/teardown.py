"""Preview Andaaz resources by default. Confirmed teardown permanently deletes user data."""

import argparse

if __name__ == "__main__":
    import bootstrap  # noqa: F401

from scripts.configure_secrets import parameter_exists
from scripts.deploy import BACKEND, FOUNDATION, stack
from scripts.doctor import PARAMETER, Blocked, authenticated, run, settings

CONFIRM = "DELETE-ANDAAZ-DATA"


def empty_bucket(s3, bucket, account):
    # Never derive a target from a local receipt, a user-supplied path or a list of buckets.
    while True:
        page = s3.list_objects_v2(Bucket=bucket, ExpectedBucketOwner=account)
        keys = [{"Key": item["Key"]} for item in page.get("Contents", [])]
        if not keys:
            break
        result = s3.delete_objects(
            Bucket=bucket, ExpectedBucketOwner=account, Delete={"Objects": keys, "Quiet": True}
        )
        if result.get("Errors"):
            raise Blocked("Bucket cleanup incomplete. Check s3:DeleteObject.")


def teardown(session, confirm=None):
    cfn = session.client("cloudformation")
    account = session.client("sts").get_caller_identity()["Account"]
    print(
        f"Account ending {account[-4:]}, region {session.region_name}. Permanent deletion preview."
    )
    inventory = {}
    for name in (BACKEND, FOUNDATION):
        current = stack(cfn, name)
        if not current:
            continue
        if current["StackStatus"].endswith("_IN_PROGRESS"):
            raise Blocked("Wait for CloudFormation operations to complete")
        resources = {}
        for page in cfn.get_paginator("list_stack_resources").paginate(
            StackName=current["StackId"]
        ):
            for resource in page["StackResourceSummaries"]:
                if resource["ResourceStatus"] == "DELETE_COMPLETE":
                    continue
                logical = resource["LogicalResourceId"]
                print(name, logical, resource["ResourceType"])
                if resource.get("PhysicalResourceId"):
                    resources[logical] = resource["PhysicalResourceId"]
        inventory[name] = current["StackId"], resources

    ssm = session.client("ssm")
    parameter = parameter_exists(ssm)
    if parameter:
        print("Project SSM SecureString", PARAMETER)
    if confirm != CONFIRM:
        print("Preview only. See docs/deployment.md for permanent teardown.")
        return

    for name, (stack_id, resources) in inventory.items():
        if "Workflow" in resources:
            active = session.client("stepfunctions").list_executions(
                stateMachineArn=resources["Workflow"], statusFilter="RUNNING", maxResults=1
            )
            if active["executions"]:
                raise Blocked("Wait for ongoing jobs before teardown")
        bucket = resources.get("Media" if name == BACKEND else "Artifacts")
        if bucket:
            empty_bucket(session.client("s3"), bucket, account)
        cfn.delete_stack(StackName=stack_id)
        cfn.get_waiter("stack_delete_complete").wait(StackName=stack_id)
        print("Deleted", name)
    if parameter and parameter_exists(ssm):
        ssm.delete_parameter(Name=PARAMETER)
        print("Deleted project SecureString.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", choices=[CONFIRM])
    args = parser.parse_args()
    teardown(authenticated(settings()), args.confirm)


if __name__ == "__main__":
    run(main)
