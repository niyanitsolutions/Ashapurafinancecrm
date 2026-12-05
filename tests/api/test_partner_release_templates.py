"""Local structural checks; these do not certify AWS IAM or container execution."""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "deployment/partner-release"


class TemplateLoader(yaml.SafeLoader):
    pass


def intrinsic(loader, suffix, node):
    return {suffix: loader.construct_scalar(node)}


TemplateLoader.add_multi_constructor("!", intrinsic)


def test_storage_template_is_private_encrypted_versioned_and_retained():
    template = yaml.load((RELEASE / "partner-storage.yaml").read_text(), Loader=TemplateLoader)
    bucket = template["Resources"]["PartnerDocuments"]
    assert bucket["DeletionPolicy"] == bucket["UpdateReplacePolicy"] == "Retain"
    properties = bucket["Properties"]
    assert all(properties["PublicAccessBlockConfiguration"].values())
    assert properties["OwnershipControls"]["Rules"][0]["ObjectOwnership"] == "BucketOwnerEnforced"
    assert properties["VersioningConfiguration"]["Status"] == "Enabled"
    assert properties["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"
    assert properties["CorsConfiguration"]["CorsRules"][0]["AllowedOrigins"] == [{"Ref": "FrontendOrigin"}]
    statements = template["Resources"]["TransportPolicy"]["Properties"]["PolicyDocument"]["Statement"]
    assert all(statement["Effect"] == "Deny" for statement in statements)
    assert statements[0]["Condition"]["Bool"]["aws:SecureTransport"] == "false"


def test_partner_iam_example_grants_only_private_prefix_actions():
    policy = json.loads((RELEASE / "partner-iam.example.json").read_text())
    for statement in policy["Statement"]:
        assert statement["Effect"] == "Allow"
        assert "Principal" not in statement
        assert set(statement["Action"]) == {"s3:PutObject", "s3:GetObject", "s3:GetObjectVersion", "s3:DeleteObject", "s3:DeleteObjectVersion"}
        assert all(resource.endswith("/partner-private/*") and "__REQUIRED_PRIVATE_BUCKET__" in resource for resource in statement["Resource"])


def test_staging_runtime_has_no_public_database_or_cache_and_requires_explicit_env():
    template = yaml.safe_load((RELEASE / "compose.staging.yml").read_text())
    services = template["services"]
    assert set(services) == {"backend", "worker", "web"}
    for name in ["backend", "worker"]:
        assert "ports" not in services[name]
        assert "AFS_STAGING_ENV_FILE:?" in services[name]["env_file"][0]
        assert services[name]["init"] is True
        assert services[name]["logging"]["options"]["max-size"] == "10m"
    assert services["web"]["ports"] == ["127.0.0.1:18080:80"]
    assert "arq" in services["worker"]["command"]
    assert "--no-access-log" in services["backend"]["command"]
    assert "['data']['status']=='ok'" in services["backend"]["healthcheck"]["test"][-1]


def test_release_examples_and_build_context_do_not_embed_production_credentials():
    backend = (RELEASE / "backend.env.example").read_text()
    assert "DEBUG=false" in backend and "OTP_MODE=production" in backend
    assert "JWT_SECRET_KEY=__REQUIRED_SECRET__" in backend
    assert "ENCRYPTION_KEY=__REQUIRED_PERSISTENT_SECRET__" in backend
    assert "TRUSTED_PROXY_IPS=__REQUIRED_EXACT_PROXY_ADDRESSES__" in backend
    dockerignore = (ROOT / ".dockerignore").read_text()
    for excluded in [".git", "**/.aws", "**/.codex", "**/.agents", "**/.env.production", "**/.env.staging", "**/node_modules", "**/.venv", "backups"]:
        assert excluded in dockerignore
    dockerfile = (RELEASE / "Dockerfile.web").read_text()
    assert "package-lock.json" in dockerfile and "npm ci" in dockerfile
