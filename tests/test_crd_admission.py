"""Exercise Kubernetes schema cost estimation and bounded validation of each CRD."""

import argparse
import contextlib
import copy
import json
from pathlib import Path
import subprocess
import uuid

BASES = Path(__file__).resolve().parents[1] / "config/crd/bases"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", help="kubectl context; otherwise use KUBECONFIG/current context")
    parser.add_argument("--namespace", default="default", help="existing namespace for dry-run objects")
    args = parser.parse_args()
    command = ["kubectl"] + (["--context", args.context] if args.context else [])

    def kubectl(*arguments, document=None, check=True):
        result = subprocess.run(
            command + list(arguments),
            input=json.dumps(document) if document is not None else None,
            capture_output=True,
            text=True,
        )
        if check and result.returncode:
            raise RuntimeError(result.stderr or result.stdout)
        return result

    @contextlib.contextmanager
    def temporary_crd(file_name):
        """Dry-run the real CRD, then install a uniquely named copy and yield its object template."""
        crd_path = BASES / file_name
        # Ignore existing ownership only for this non-persistent schema admission check.
        kubectl("apply", "--server-side", "--dry-run=server", "--force-conflicts", "-f", str(crd_path))
        print("PASS " + file_name + " admission and estimated validation cost")
        crd = json.loads(kubectl("create", "--dry-run=client", "--validate=false", "-f", str(crd_path), "-o", "json").stdout)
        group = "validation-" + uuid.uuid4().hex[:12] + ".runtimeconditions.io"
        test_crd = copy.deepcopy(crd)
        test_crd["metadata"] = {"name": crd["spec"]["names"]["plural"] + "." + group}
        test_crd["spec"]["group"] = group
        test_crd["spec"]["names"].pop("shortNames", None)
        version = next(v["name"] for v in crd["spec"]["versions"] if v["storage"])
        template = {
            "apiVersion": group + "/" + version,
            "kind": crd["spec"]["names"]["kind"],
            "metadata": {"name": "schema-fixture", "namespace": args.namespace},
        }
        created = False
        name = test_crd["metadata"]["name"]
        try:
            kubectl("create", "-f", "-", document=test_crd)
            created = True
            kubectl("wait", "--for=condition=Established", "--timeout=30s", "crd/" + name)
            yield template
        finally:
            if created:
                kubectl("delete", "crd", name, "--wait=true", "--timeout=30s", "--ignore-not-found=true")
                print("Deleted temporary validation CRD " + name)

    def check(name, document, accepted=True):
        result = kubectl("create", "--dry-run=server", "-f", "-", "-o", "json", document=document, check=False)
        if accepted and result.returncode:
            raise AssertionError(name + ": " + result.stderr)
        if not accepted and (result.returncode == 0 or "invalid" not in result.stderr.lower()):
            raise AssertionError(name + ": expected schema rejection, got " + result.stdout + result.stderr)
        print("PASS " + name)
        return json.loads(result.stdout) if accepted else None

    with temporary_crd("runtimeconditions.io_runtimeconditionsprofiles.yaml") as template:
        check_profiles(template, check)
    with temporary_crd("runtimeconditions.io_runtimeconditionsfulfillments.yaml") as template:
        check_runtime_conditions_fulfillments(template, check)
        check_field_selectors(template, kubectl)


def check_profiles(template, check):
    profile = dict(copy.deepcopy(template), workload={"uri": "https://example.test/repository"}, extensions=[], conditions=[])

    def condition(name=None):
        value = {"kind": "datastore", "interface": {"type": "relational", "engine": "postgres"}}
        if name is not None:
            value["name"] = name
        return value

    extension = "https://runtimeconditions.io/extensions/rc/common-integrations:v1alpha2"

    def fixture(name, conditions, extensions, accepted=True):
        value = copy.deepcopy(profile)
        value.update(conditions=conditions, extensions=extensions)
        return check(name, value, accepted)

    fixture("empty lists", [], [])
    fixture("distinct names and extension URIs", [condition("db"), condition("other")], [extension, "urn:example:other"])
    fixture("unnamed conditions", [condition(), condition(), condition("db")], [])
    fixture("duplicate condition names", [condition("db"), condition("db")], [], accepted=False)
    fixture("empty condition name", [condition("")], [], accepted=False)
    fixture("duplicate extensions", [], [extension, extension], accepted=False)
    fixture("missing extension scheme", [], ["missing-scheme"], accepted=False)
    conditions_at_limit = [condition("n" * 125 + f"{i:03d}") for i in range(256)]
    uri_prefix = "https://example.test/extensions/"
    uri_padding = "x" * (2048 - len(uri_prefix) - 2)
    extensions_at_limit = [uri_prefix + uri_padding + f"{i:02d}" for i in range(64)]
    fixture("extension size limits", [], extensions_at_limit)
    fixture("condition size limits", conditions_at_limit, [])
    fixture("all approved size limits", conditions_at_limit, extensions_at_limit)
    fixture(
        "extension count above 64", [],
        extensions_at_limit + ["urn:example:extra"], accepted=False,
    )
    fixture(
        "extension URI above 2048 characters", [],
        [extensions_at_limit[0] + "x"], accepted=False,
    )
    fixture(
        "condition count above 256", conditions_at_limit + [condition("extra")],
        [], accepted=False,
    )
    fixture("condition name above 128 characters", [condition("n" * 129)], [], accepted=False)
    extra = condition("db")
    extra["configuration"] = {"host": {"env": "DATABASE_HOST"}}
    extra["interface"]["operations"] = ["read", "write"]
    result = fixture("extension-defined fields", [extra], [extension])
    assert result["conditions"][0]["configuration"] == extra["configuration"]
    assert result["conditions"][0]["interface"]["operations"] == ["read", "write"]


def check_runtime_conditions_fulfillments(template, check):
    def resource(**changes):
        value = {
            "kind": "CiliumNetworkPolicy",
            "provider": "kubernetes",
            "reference": "rc-cilium/applications/request-coordinator-egress",
            "componentRef": "component:default/inventory-service",
            "automation": {"tool": "kratix", "reference": "cnp-promise"},
        }
        value.update(changes)
        return {key: item for key, item in value.items() if item is not None}

    def fixture(name, accepted=True, **changes):
        spec = {
            "profileName": "request-coordinator",
            "condition": "available-stock-capability",
            "environment": "dev",
            "resources": [resource()],
        }
        spec.update(changes)
        value = dict(copy.deepcopy(template), spec={key: item for key, item in spec.items() if item is not None})
        return check("RuntimeConditionsFulfillment: " + name, value, accepted)

    result = fixture("full report")
    assert result["spec"]["resources"][0]["automation"] == {"tool": "kratix", "reference": "cnp-promise"}
    fixture("minimal resource", resources=[resource(componentRef=None, automation=None)])
    fixture("several resources", resources=[resource(), resource(kind="Secret", reference="rc-cilium/applications/db")])
    fixture("automation without reference", resources=[resource(automation={"tool": "crossplane"})])
    fixture("profile in another namespace", profileNamespace="applications")
    fixture("condition name at 128 characters", condition="n" * 128)
    fixture("missing profile name", profileName=None, accepted=False)
    fixture("missing condition", condition=None, accepted=False)
    fixture("missing environment", environment=None, accepted=False)
    fixture("missing resources", resources=None, accepted=False)
    fixture("empty resources", resources=[], accepted=False)
    fixture("empty condition", condition="", accepted=False)
    fixture("condition name above 128 characters", condition="n" * 129, accepted=False)
    fixture("resource without reference", resources=[resource(reference=None)], accepted=False)
    fixture("resource with empty kind", resources=[resource(kind="")], accepted=False)
    fixture("resource with empty provider", resources=[resource(provider="")], accepted=False)
    fixture("resource with empty componentRef", resources=[resource(componentRef="")], accepted=False)
    fixture("automation without tool", resources=[resource(automation={"reference": "cnp-promise"})], accepted=False)
    fixture("profile name at 253 characters", profileName="p" * 253)
    fixture("profile name above 253 characters", profileName="p" * 254, accepted=False)
    fixture("profile namespace at 63 characters", profileNamespace="n" * 63)
    fixture("profile namespace above 63 characters", profileNamespace="n" * 64, accepted=False)
    fixture("profile namespace that is not a DNS label", profileNamespace="Applications_1", accepted=False)
    fixture("environment at 63 characters", environment="e" * 63)
    fixture("environment above 63 characters", environment="e" * 64, accepted=False)
    fixture("reference at 2048 characters", resources=[resource(reference="r" * 2048)])
    fixture("reference above 2048 characters", resources=[resource(reference="r" * 2049)], accepted=False)
    fixture("64 resources", resources=[resource(reference=f"applications/policy-{i}") for i in range(64)])
    fixture("more than 64 resources", resources=[resource(reference=f"applications/policy-{i}") for i in range(65)], accepted=False)


def check_field_selectors(template, kubectl):
    """Create two RuntimeConditionsFulfillments in the temporary CRD and select one by spec.profileName.

    They are deleted together with the temporary CRD.
    """
    resource = template["apiVersion"].split("/")[0]
    plural = "runtimeconditionsfulfillments." + resource
    for profile in ("request-coordinator", "inventory-service"):
        value = dict(copy.deepcopy(template), spec={
            "profileName": profile,
            "condition": "available-stock-capability",
            "environment": "dev",
            "resources": [{"kind": "Secret", "provider": "kubernetes", "reference": "applications/db"}],
        })
        value["metadata"]["name"] = profile + "-available-stock-capability-dev"
        kubectl("create", "-f", "-", document=value)
    namespace = template["metadata"]["namespace"]
    selected = json.loads(kubectl(
        "get", plural, "-n", namespace, "-o", "json",
        "--field-selector", "spec.profileName=request-coordinator,spec.environment=dev",
    ).stdout)
    names = [item["metadata"]["name"] for item in selected["items"]]
    assert names == ["request-coordinator-available-stock-capability-dev"], names
    print("PASS RuntimeConditionsFulfillment: field selectors on spec.profileName and spec.environment")


if __name__ == "__main__":
    main()
