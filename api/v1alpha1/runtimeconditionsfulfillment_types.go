/*
Copyright 2026 Runtime Conditions Contributors.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/

package v1alpha1

import (
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
)

// FulfillingAutomation is the tool that created or manages a resource.
type FulfillingAutomation struct {
	// tool is the automation tool, e.g. "kratix", "crossplane" or "terraform".
	// Free-form: the set of tools is not fixed.
	// +required
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=253
	Tool string `json:"tool"`

	// reference identifies what in the tool did the work, e.g. a Promise
	// or Composition name.
	// +optional
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=2048
	Reference string `json:"reference,omitempty"`
}

// FulfillingResource is one concrete resource that helps fulfill a
// Condition, such as a database, a network policy or a Secret.
type FulfillingResource struct {
	// kind is the kind of resource, e.g. "CiliumNetworkPolicy" or "database".
	// +required
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=253
	Kind string `json:"kind"`

	// provider is where the resource lives, e.g. "kubernetes" or "aws".
	// Free-form: the set of providers is not fixed.
	// +required
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=253
	Provider string `json:"provider"`

	// reference uniquely identifies the resource in its environment, e.g.
	// namespace/name for Kubernetes or an ARN for AWS. Never put secret
	// values here, only a reference to where they are kept.
	// +required
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=2048
	Reference string `json:"reference"`

	// componentRef is the Backstage entity of the resource, e.g.
	// "component:default/inventory-service", when it has one.
	// +optional
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=2048
	ComponentRef string `json:"componentRef,omitempty"`

	// automation is the tool that created or manages this resource.
	// +optional
	Automation *FulfillingAutomation `json:"automation,omitempty"`
}

// RuntimeConditionsFulfillmentSpec reports which resources fulfill one
// Condition of one profile in one environment.
//
// A RuntimeConditionsFulfillment refers to the RuntimeConditionsProfile
// named profileName in namespace profileNamespace (default: the
// RuntimeConditionsFulfillment's own namespace) in the same cluster, and to
// the Condition in it named condition. A RuntimeConditionsFulfillment in
// another namespace than its profile is a claim the profile's owners did
// not make; limit who can create RuntimeConditionsFulfillments with RBAC.
type RuntimeConditionsFulfillmentSpec struct {
	// profileName is the metadata.name of the RuntimeConditionsProfile.
	// +required
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=253
	ProfileName string `json:"profileName"`

	// profileNamespace is the namespace of the RuntimeConditionsProfile.
	// Defaults to the namespace of this RuntimeConditionsFulfillment.
	// +optional
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=63
	// +kubebuilder:validation:Pattern=`^[a-z0-9]([-a-z0-9]*[a-z0-9])?$`
	ProfileNamespace string `json:"profileNamespace,omitempty"`

	// condition is the name of the Condition in the profile, copied
	// exactly. Only a named Condition can be reported: never use a
	// generated or position-based name.
	// +required
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=128
	Condition string `json:"condition"`

	// environment is a free-form label, chosen by the adapter, for where
	// the Condition is fulfilled, e.g. "dev" or "production". It is not
	// derived from where the RuntimeConditionsFulfillment lives, and readers
	// compare it as an exact string.
	// +required
	// +kubebuilder:validation:MinLength=1
	// +kubebuilder:validation:MaxLength=63
	Environment string `json:"environment"`

	// resources are the resources that fulfill the Condition. One Condition
	// is often fulfilled by several, e.g. a database, a Secret and a network
	// policy.
	// +required
	// +kubebuilder:validation:MinItems=1
	// +kubebuilder:validation:MaxItems=64
	Resources []FulfillingResource `json:"resources"`
}

// +kubebuilder:object:root=true
// +kubebuilder:resource:shortName=rcf;rcfulfillment;rcfulfillments
// +kubebuilder:printcolumn:name="Profile",type=string,JSONPath=`.spec.profileName`
// +kubebuilder:printcolumn:name="Condition",type=string,JSONPath=`.spec.condition`
// +kubebuilder:printcolumn:name="Environment",type=string,JSONPath=`.spec.environment`
// +kubebuilder:printcolumn:name="Age",type=date,JSONPath=`.metadata.creationTimestamp`
// +kubebuilder:selectablefield:JSONPath=`.spec.profileName`
// +kubebuilder:selectablefield:JSONPath=`.spec.condition`
// +kubebuilder:selectablefield:JSONPath=`.spec.environment`

// RuntimeConditionsFulfillment is a report, written by a platform adapter,
// of which resources fulfill one Condition of a RuntimeConditionsProfile in
// one environment.
//
// Adapters create a RuntimeConditionsFulfillment next to the resources they
// create, and can set an owner reference to the resource that did the work,
// so the RuntimeConditionsFulfillment is deleted with it. The owner must be
// in the same namespace or be cluster-scoped. Several adapters can report on
// the same Condition, each with its own RuntimeConditionsFulfillment.
// Readers such as Backstage only read RuntimeConditionsFulfillments;
// fulfillment is never inferred.
//
// Unlike the profile, which mirrors the Runtime Conditions Profile document
// field for field, a RuntimeConditionsFulfillment has no external document
// to mirror, so it uses a regular spec.
type RuntimeConditionsFulfillment struct {
	metav1.TypeMeta `json:",inline"`

	// metadata is a standard object metadata
	// +required
	metav1.ObjectMeta `json:"metadata,omitzero"`

	// spec is the report.
	// +required
	Spec RuntimeConditionsFulfillmentSpec `json:"spec"`
}

// +kubebuilder:object:root=true

// RuntimeConditionsFulfillmentList contains a list of RuntimeConditionsFulfillment
type RuntimeConditionsFulfillmentList struct {
	metav1.TypeMeta `json:",inline"`
	metav1.ListMeta `json:"metadata,omitzero"`
	Items           []RuntimeConditionsFulfillment `json:"items"`
}

func init() {
	SchemeBuilder.Register(func(s *runtime.Scheme) error {
		s.AddKnownTypes(SchemeGroupVersion, &RuntimeConditionsFulfillment{}, &RuntimeConditionsFulfillmentList{})
		return nil
	})
}
