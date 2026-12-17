"""Offline contract tests for the operator boundary. No AWS credentials or API calls."""

import io
import json
import zipfile
from unittest.mock import MagicMock

import httpx
import pytest
import yaml

from backend.store import STAGES
from scripts import configure_secrets, deploy, doctor, teardown

FOUNDATION = {"Origin": "https://main.d123.amplifyapp.com", "AppId": "d123"}
BACKEND = {
    "ApiBase": "https://sample.execute-api.eu-west-2.amazonaws.com/api",
    "ClientId": "public-client",
    "CognitoDomain": "https://andaaz-d123.auth.eu-west-2.amazoncognito.com",
}
CONFIG = {
    "MAX_BYTES": "2048",
    "MAX_SECONDS": "8",
    "GEMINI_API_KEY": "dummy-private-value",
    "GEMINI_FREE_TIER_VERIFIED": "true",
}


def test_cloud_contracts():
    template = yaml.load((doctor.ROOT / "infra/template.yaml").read_text(), Loader=yaml.BaseLoader)
    resources = {k: r["Properties"] for k, r in template["Resources"].items()}
    assert resources["Api"]["Handler"] == "backend.api.handler"
    assert {e["Properties"]["Method"] for e in resources["Api"]["Events"].values()} == {
        "GET",
        "POST",
        "PUT",
        "DELETE",
    }
    assert resources["Worker"]["PackageType"] == "Image"
    assert resources["Worker"]["MemorySize"] == "WorkerMemory"
    assert template["Parameters"]["WorkerMemory"]["Default"] == "3008"
    assert resources["Client"]["GenerateSecret"] == "false"
    assert resources["Client"]["AllowedOAuthFlows"] == ["code"]
    assert resources["Pool"]["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] == "true"
    assert set(resources["Media"]["PublicAccessBlockConfiguration"].values()) == {"true"}
    assert resources["Jobs"]["TimeToLiveSpecification"]["AttributeName"] == "expires"
    assert resources["Jobs"]["GlobalSecondaryIndexes"][0]["IndexName"] == "owner-index"
    assert "ssm:" not in json.dumps(resources["ApiRole"])
    assert "ssm:GetParameter" in json.dumps(resources["WorkerRole"])
    assert "GEMINI_API_KEY" not in json.dumps(template)
    workflow = resources["Workflow"]
    assert workflow["StateMachineType"] == "STANDARD"
    definition = workflow["Definition"]
    states = definition["States"]
    node = states[definition["StartAt"]]
    for i, stage in enumerate(STAGES):
        assert node["Parameters"] == {
            "job_id.$": "$.job_id",
            "attempt.$": "$.attempt",
            "stage": stage,
        }
        assert "ResultPath" not in node
        assert node["Catch"][0]["ResultPath"] == "$.failure"
        assert 0 < int(node["Retry"][0]["MaxAttempts"]) <= 5
        assert int(resources["Worker"]["Timeout"]) < int(node["TimeoutSeconds"]) <= 900
        recovery = states[node["Catch"][0]["Next"]]
        assert recovery["Parameters"]["stage"] == "failed"
        assert states[recovery["Next"]]["Type"] == "Fail"
        if i < len(STAGES) - 1:
            node = states[node["Next"]]
        else:
            assert node["End"] == "true"


def test_worker_build_context_only_includes_exact_verified_manifest(tmp_path, monkeypatch):
    import hashlib

    from backend.pipeline import weights

    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    assert deploy.prepared_weights() == []
    folder = tmp_path / ".andaaz/models/whisper-small"
    folder.mkdir(parents=True)
    hashes = {name: hashlib.sha256(name.encode()).hexdigest() for name in weights.HASHES}
    monkeypatch.setattr(weights, "HASHES", hashes)
    for name in hashes:
        (folder / name).write_bytes(name.encode())
    assert deploy.prepared_weights() == ["--build-context", "prepared=.andaaz/models/whisper-small"]
    (folder / ".env").touch()
    assert deploy.prepared_weights() == []
    (folder / ".env").unlink()
    (folder / "model.bin").write_bytes(b"unexpected")
    assert deploy.prepared_weights() == []


def test_disable_processing_preserves_previous_parameters(monkeypatch):
    session = MagicMock()
    cfn = session.client.return_value
    cfn.describe_stacks.return_value = {
        "Stacks": [
            {
                "Tags": doctor.TAGS,
                "StackId": "our-stack",
                "Parameters": [
                    {"ParameterKey": "Processing", "ParameterValue": "true"},
                    {"ParameterKey": "WorkerImage", "ParameterValue": "existing-image"},
                ],
            }
        ]
    }
    monkeypatch.setattr(deploy, "authenticated", lambda config: session)
    deploy.maintenance({}, True)
    kwargs = cfn.update_stack.call_args.kwargs
    assert kwargs["UsePreviousTemplate"] is True
    assert kwargs["Parameters"] == [
        {"ParameterKey": "Processing", "ParameterValue": "false"},
        {"ParameterKey": "WorkerImage", "UsePreviousValue": True},
    ]
    cfn.get_waiter.return_value.wait.assert_called_once_with(StackName="our-stack")


def test_public_output_allowlist_and_zip(tmp_path):
    public = deploy.runtime_config(FOUNDATION, {**BACKEND, "Parameter": "hidden"}, CONFIG)
    assert public["redirectUri"] == FOUNDATION["Origin"] + "/callback"
    assert public["maxSeconds"] == 8 and public["maxBytes"] == 2048
    assert CONFIG["GEMINI_API_KEY"] not in json.dumps(public)
    assert "hidden" not in json.dumps(public)
    with pytest.raises(doctor.Blocked):
        deploy.runtime_config(FOUNDATION, {**BACKEND, "ApiBase": "https://example.org/api"}, CONFIG)
    (tmp_path / "index.html").write_text("site")
    (tmp_path / "runtime-config.json").write_text(json.dumps(public))
    payload = deploy.package(tmp_path)
    assert deploy.package(tmp_path) == payload
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert set(archive.namelist()) == {"index.html", "runtime-config.json"}


def test_amplify_single_upload_and_failure(monkeypatch, capsys):
    client = MagicMock()
    client.create_deployment.return_value = {
        "zipUploadUrl": "https://example.org/private",
        "jobId": "8",
    }
    client.get_job.return_value = {"job": {"summary": {"status": "SUCCEED"}}}
    put = MagicMock(return_value=httpx.Response(200))
    monkeypatch.setattr(deploy.httpx, "put", put)
    deploy.publish(client, "d123", b"zip")
    put.assert_called_once_with("https://example.org/private", content=b"zip", timeout=180)
    client.start_deployment.assert_called_once_with(appId="d123", branchName="main", jobId="8")
    client.start_deployment.reset_mock()
    put.return_value = httpx.Response(403)
    with pytest.raises(doctor.Blocked, match="403"):
        deploy.publish(client, "d123", b"zip")
    client.start_deployment.assert_not_called()
    assert "/private" not in capsys.readouterr().out


def test_parameter_ownership_rotation_and_redaction(capsys):
    ssm = MagicMock()
    ssm.get_parameter.return_value = {"Parameter": {"Type": "SecureString"}}
    ssm.list_tags_for_resource.return_value = {"TagList": []}
    with pytest.raises(doctor.Blocked, match="unrelated"):
        configure_secrets.configure(ssm, CONFIG, rotate=True)
    ssm.list_tags_for_resource.return_value = {"TagList": doctor.TAGS}
    configure_secrets.configure(ssm, CONFIG)
    ssm.put_parameter.assert_not_called()
    configure_secrets.configure(ssm, CONFIG, rotate=True)
    assert ssm.put_parameter.call_args.kwargs == {
        "Name": doctor.PARAMETER,
        "Value": CONFIG["GEMINI_API_KEY"],
        "Type": "SecureString",
        "Tier": "Standard",
        "Overwrite": True,
    }
    assert CONFIG["GEMINI_API_KEY"] not in capsys.readouterr().out
    ssm.get_parameter.return_value["Parameter"]["Value"] = CONFIG["GEMINI_API_KEY"]
    configure_secrets.verify_match(ssm, CONFIG)
    with pytest.raises(doctor.Blocked, match="differs"):
        configure_secrets.verify_match(ssm, {**CONFIG, "GEMINI_API_KEY": "different"})
    assert CONFIG["GEMINI_API_KEY"] not in capsys.readouterr().out


def test_no_credit_or_unverified_provider():
    session = MagicMock()
    session.client.return_value.get_account_plan_state.return_value = {
        "accountPlanType": "PAID",
        "accountPlanStatus": "ACTIVE",
        "accountPlanRemainingCredits": {"amount": 0},
    }
    with pytest.raises(doctor.Blocked, match="allowances"):
        doctor.allowance(session, {"AWS_ALLOWANCE_VERIFIED": "false"})
    with pytest.raises(doctor.Blocked, match="free tier"):
        doctor.probe_gemini({"GEMINI_FREE_TIER_VERIFIED": "false"})
    for enabled in ["true", "", "off"]:
        with pytest.raises(doctor.Blocked, match="free tier"):
            deploy.check_provider(
                session, {"PROCESSING_ENABLED": enabled, "GEMINI_FREE_TIER_VERIFIED": "false"}
            )
    deploy.check_provider(session, {"PROCESSING_ENABLED": "false"})


def test_strict_readiness_fails_without_session(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda _: None)
    monkeypatch.setattr(doctor, "authenticated", MagicMock(side_effect=doctor.Blocked("login")))
    monkeypatch.setattr(doctor.sys, "argv", ["doctor.py", "--strict"])
    with pytest.raises(doctor.Blocked, match="login"):
        doctor.main()


def test_failed_initial_stack_requires_inspection():
    cfn = MagicMock()
    cfn.describe_stacks.return_value = {
        "Stacks": [{"Tags": doctor.TAGS, "StackStatus": "ROLLBACK_COMPLETE"}]
    }
    with pytest.raises(doctor.Blocked, match="Inspect failed"):
        deploy.apply_stack(cfn, "andaaz-backend", "template.yaml", {})
    cfn.delete_stack.assert_not_called()
    cfn.update_stack.assert_not_called()


def test_teardown_preview_refuses_unrelated_stacks_and_running_jobs(monkeypatch):
    session = MagicMock()
    aws = session.client.return_value
    aws.describe_stacks.return_value = {"Stacks": [{"Tags": []}]}
    with pytest.raises(doctor.Blocked, match="ownership"):
        teardown.teardown(session, teardown.CONFIRM)
    aws.describe_stacks.return_value = {
        "Stacks": [{"Tags": doctor.TAGS, "StackId": "stack", "StackStatus": "CREATE_COMPLETE"}]
    }
    aws.get_paginator.return_value.paginate.return_value = [
        {
            "StackResourceSummaries": [
                {
                    "ResourceStatus": "CREATE_COMPLETE",
                    "LogicalResourceId": "Workflow",
                    "PhysicalResourceId": "workflow",
                    "ResourceType": "AWS::StepFunctions::StateMachine",
                }
            ]
        }
    ]
    monkeypatch.setattr(teardown, "parameter_exists", lambda ssm: True)
    teardown.teardown(session)
    aws.list_executions.assert_not_called()
    aws.list_executions.return_value = {"executions": [{"status": "RUNNING"}]}
    with pytest.raises(doctor.Blocked, match="ongoing"):
        teardown.teardown(session, teardown.CONFIRM)
    aws.delete_parameter.assert_not_called()
    aws.delete_stack.assert_not_called()
    aws.delete_objects.assert_not_called()
