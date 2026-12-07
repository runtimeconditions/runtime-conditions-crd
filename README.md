# runtime-conditions-crd
Kubernetes CRDs for Runtime Conditions, in the `runtimeconditions.io/v1alpha1` group:

| Kind | What it holds | Who writes it |
| --- | --- | --- |
| `RuntimeConditionsProfile` (`rcp`) | A Runtime Conditions Profile: what one workload needs at runtime. | Whoever deploys the workload, e.g. a CI pipeline. |
| `RuntimeConditionsFulfillment` (`rcf`) | A report of which resources fulfill one Condition of a profile in one environment. | Platform adapters, next to the resources they create. |

Requires Kubernetes 1.33 or later.

## RuntimeConditionsFulfillment

An adapter that creates resources for a Condition, such as a database, a
Secret or a network policy, also creates a `RuntimeConditionsFulfillment` that
lists them:

```yaml
apiVersion: runtimeconditions.io/v1alpha1
kind: RuntimeConditionsFulfillment
metadata:
  name: request-coordinator-available-stock-capability-dev
spec:
  profileName: request-coordinator
  condition: available-stock-capability
  environment: dev
  resources:
    - kind: CiliumNetworkPolicy
      provider: kubernetes
      reference: applications/request-coordinator-egress
      automation:
        tool: kratix
        reference: cnp-promise
```

- A RuntimeConditionsFulfillment refers to the profile named `profileName` in
  `profileNamespace` (default: its own namespace) in the same cluster.
- `condition` is the Condition's name, copied exactly. Only named Conditions can
  be reported; never use a generated or position-based name.
- `environment` is a free-form label the adapter chooses, e.g. `dev` or
  `production`. Readers compare it as an exact string.
- Several adapters can report on the same Condition, each with its own
  `RuntimeConditionsFulfillment`. Give each one a unique name, e.g.
  `<profile>-<condition>-<environment>-<adapter>`, shortened if it is too long.
- Readers can filter on the server with field selectors on `spec.profileName`,
  `spec.condition` and `spec.environment`, e.g.
  `kubectl get rcf --field-selector spec.profileName=request-coordinator`.
- A RuntimeConditionsFulfillment in another namespace than its profile is a
  claim the profile's owners did not make. Limit who can create
  RuntimeConditionsFulfillments with RBAC (see [Permissions](#permissions)).
- An adapter can set an owner reference on the `RuntimeConditionsFulfillment`
  to the resource it created, so Kubernetes deletes the report together with
  the resource. The owner must be in the same namespace or be cluster-scoped.
- `reference` points at a resource. Never put secret values in a
  `RuntimeConditionsFulfillment`.
- Readers, such as the Backstage plugin, only read RuntimeConditionsFulfillments.
  A Condition with no `RuntimeConditionsFulfillment` is shown as not fulfilled;
  fulfillment is never inferred.

See `config/samples/` for a profile and a matching `RuntimeConditionsFulfillment`.

### Permissions

The chart installs ClusterRoles for each kind (set `rbac.create: false` to skip
them). They give no access until you bind them.

- Adapters need the `runtimeconditionsfulfillment-editor-role`. It allows `get`,
  `list`, `watch`, `create`, `patch`, `update` and `delete`, which covers what an
  adapter uses. Bind it
  with a RoleBinding in each namespace the adapter may report in. This limits
  the namespaces where the adapter can create RuntimeConditionsFulfillments.
- Readers that list across all namespaces, such as Backstage, need the
  `runtimeconditionsfulfillment-viewer-role`, and the
  `runtimeconditionsprofile-viewer-role` to read profiles. Bind them with a
  ClusterRoleBinding. A RoleBinding is not enough, because it only gives access
  inside one namespace, and a list across all namespaces needs access to all of
  them.

## Install

```sh
helm install runtime-conditions-crd oci://ghcr.io/runtimeconditions/charts/runtime-conditions-crd
```

Helm installs the CRDs in `crds/` only when a release is first installed
(`helm install`, or `helm upgrade --install` of a new release). It never installs
or updates them on an upgrade, so after upgrading the chart, apply the CRDs
yourself:

```sh
helm show crds oci://ghcr.io/runtimeconditions/charts/runtime-conditions-crd --version <version> \
  | kubectl apply --server-side --force-conflicts -f -
```

### Upgrading from 0.2.0

Chart `0.3.0` renames the `Fulfillment` kind to `RuntimeConditionsFulfillment`.
Kubernetes sees this as a new CRD, so existing objects do not move over by
themselves. Both CRDs use the same short names (`rcf`), so the new one is not
served while the old one is installed. If you use `0.2.0`:

1. Save the old objects as the new kind, without the fields the API server sets:

   ```sh
   kubectl get fulfillments.runtimeconditions.io -A -o json \
     | jq '.items |= map(.kind = "RuntimeConditionsFulfillment"
         | del(.metadata.resourceVersion, .metadata.uid, .metadata.creationTimestamp,
               .metadata.generation, .metadata.managedFields))' \
     > fulfillments.json
   ```

2. Remove the old CRD. This also deletes all the old `Fulfillment` objects:

   ```sh
   kubectl delete crd fulfillments.runtimeconditions.io
   ```

3. Upgrade the chart, apply the new CRDs as shown above, and wait until the new
   CRD is served:

   ```sh
   kubectl wait --for=condition=Established crd/runtimeconditionsfulfillments.runtimeconditions.io
   ```

4. Create the objects again: `kubectl create -f fulfillments.json`.
5. Update adapters to write the new kind.

The chart's roles are renamed too, from `runtimeconditions-fulfillment-*-role`
to `runtimeconditionsfulfillment-*-role`, and the upgrade removes the old ones.
A binding cannot be changed to point at another role, so delete each binding to
an old role and create it again with the new name. Creating the new bindings
before the upgrade avoids a gap in access.

## Profile limits

The profile CRD retains URI-scheme validation,
uniqueness checks, optional condition names, and default atomic list behavior.
Condition-name uniqueness uses a single-pass CEL map check to stay within the
runtime validation budget at the supported size limit. The following limits
also bound the estimated cost of the CEL validation rules:

| Field | Maximum |
| --- | ---: |
| Extensions per profile | 64 |
| Characters per extension URI | 2,048 |
| Conditions per profile | 256 |
| Characters per condition name | 128 |

## Development

After editing the Go schema, regenerate with `make manifests generate`.

Run `make helm-chart` before `helm lint charts/runtime-conditions-crd` or
`helm package charts/runtime-conditions-crd`. Chart version `0.1.1` includes
the bounded CRD schema; `0.2.0` adds the `Fulfillment` CRD; `0.3.0` renames
`Fulfillment` to `RuntimeConditionsFulfillment`.

Run `make test-admission` with `KUBECONFIG` selecting a test or management cluster,
or run `python3 tests/test_crd_admission.py --context <context>` explicitly.
For each CRD, the test first dry-runs it under its real name, then installs a uniquely named test CRD,
checks positive and negative profile and RuntimeConditionsFulfillment fixtures, including every size boundary,
using server-side dry runs, and deletes the test CRD. It also creates two
RuntimeConditionsFulfillments in the temporary CRD to check the field selectors; they are deleted
with it. The selected identity needs CRD create/delete permissions and
permission to create objects of the temporary CRD.
