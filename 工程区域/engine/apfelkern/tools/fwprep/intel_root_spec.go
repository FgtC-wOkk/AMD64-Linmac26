// SPDX-License-Identifier: GPL-3.0-or-later

// Apfelkern: intelRootSpec, the single table of launchd jobs of a prepared root.
//
// The classification was spread over nine lists: macCoreDaemons, macDisabledDaemons,
// macCoreAgents, macDisabledAgents, intelKeptDaemons, intelDisabledAgents,
// intelActivityJobs, launchdDisabledLabels and launchdCoreKeepLabels. This file merges
// them into one rule per label, refuses conflicting rules at construction, and is the
// only lookup the prune and keep code uses.
//
// The four states are the ones of the C1 root-state contract (根因收口与契约化方案 §4.1):
// keep (leave the definition as the firmware has it), disable (remove the job from the
// cache and its file), core-strip (keep the job, strip its eager keys so it starts on
// demand; the default for a label no list mentions) and activity-restore (give the
// com.apple.xpc.activity LaunchEvents back from .orig). Session binding is not a label
// state: applyIntelSessionJob points the loginwindow job at the session program.
package main

import (
	"fmt"
	"sort"
	"strings"
)

// rootJobState is the state of a job label in one slot of the root spec.
type rootJobState uint8

const (
	// jobStrip (core-strip) keeps the job but strips its eager keys so it starts on demand.
	// It is the zero value: a label no list mentions is stripped.
	jobStrip rootJobState = iota
	// jobKeep leaves the definition of the job as the firmware has it.
	jobKeep
	// jobDisable removes the job from the cache and from its file.
	jobDisable
	// jobRestore keeps the job and restores its com.apple.xpc.activity LaunchEvents from
	// launchd.plist.orig (intelActivityJobs).
	jobRestore
)

func (s rootJobState) String() string {
	switch s {
	case jobStrip:
		return "strip"
	case jobKeep:
		return "keep"
	case jobDisable:
		return "disable"
	case jobRestore:
		return "restore"
	}
	return fmt.Sprintf("state(%d)", uint8(s))
}

// rootJobSlot is the root kind and job list a state belongs to.
type rootJobSlot uint8

const (
	slotMacDaemon rootJobSlot = iota // macOS Intel root: LaunchDaemons and the cache's daemon entries
	slotMacAgent                     // macOS Intel root: LaunchAgents and the cache's agent entries
	slotPhone                        // phone root: pruneLaunchdCache / launchdDisabledLabels
)

func (s rootJobSlot) String() string {
	switch s {
	case slotMacDaemon:
		return "macDaemon"
	case slotMacAgent:
		return "macAgent"
	case slotPhone:
		return "phone"
	}
	return fmt.Sprintf("slot(%d)", uint8(s))
}

// rootJobRule is one row of the spec: the state of a label in every slot and the job paths
// of the intel tables (the key of the job in launchd.plist, which is also its file path).
type rootJobRule struct {
	macDaemon rootJobState
	macAgent  rootJobState
	phone     rootJobState

	// keptKey is the path from intelKeptDaemons: keep the job present in the cache and on disk.
	keptKey string
	// disabledKey is the path from intelDisabledAgents.
	disabledKey string
	// activityKey is the path from intelActivityJobs.
	activityKey string
}

// intelRootSpec is the single classification table. The prune and keep code asks it
// instead of reading a list of its own.
type intelRootSpec struct {
	rules              map[string]*rootJobRule
	phoneDisabledOrder []string
}

// intelRootSpecSources are the nine tables the spec is merged from. They remain the one
// place where a label is written down; the spec is the merged, validated view.
type intelRootSpecSources struct {
	macCoreDaemons        map[string]bool
	macDisabledDaemons    map[string]bool
	macCoreAgents         map[string]bool
	macDisabledAgents     map[string]bool
	intelKeptDaemons      map[string]string
	intelDisabledAgents   map[string]string
	intelActivityJobs     map[string]string
	launchdDisabledLabels []string
	launchdCoreKeepLabels map[string]bool
}

func declaredIntelRootSpecSources() intelRootSpecSources {
	return intelRootSpecSources{
		macCoreDaemons:        macCoreDaemons,
		macDisabledDaemons:    macDisabledDaemons,
		macCoreAgents:         macCoreAgents,
		macDisabledAgents:     macDisabledAgents,
		intelKeptDaemons:      intelKeptDaemons,
		intelDisabledAgents:   intelDisabledAgents,
		intelActivityJobs:     intelActivityJobs,
		launchdDisabledLabels: launchdDisabledLabels,
		launchdCoreKeepLabels: launchdCoreKeepLabels,
	}
}

// intelRootConflict is one disagreement between two tables about the same slot and label.
type intelRootConflict struct {
	slot     rootJobSlot
	label    string
	states   []rootJobState
	resolved rootJobState
}

type rootJobKey struct {
	slot  rootJobSlot
	label string
}

// intelRootSpecResolutions holds the disagreements that were settled by decision. Any
// other disagreement between two tables of the same slot is a construction error.
var intelRootSpecResolutions = map[rootJobKey]rootJobState{
	// com.apple.mobileassetd is in macDisabledDaemons (disable) and intelKeptDaemons
	// (keep). On an Intel root it stays: Xcode downloads simulator runtimes through it,
	// and a fresh install got the job back from .orig after prune removed it. The phone
	// root keeps its own disabled label (slotPhone), which is another root kind.
	{slotMacDaemon, "com.apple.mobileassetd"}: jobKeep,
}

var intelSpec = mustIntelRootSpec(declaredIntelRootSpecSources())

func mustIntelRootSpec(src intelRootSpecSources) *intelRootSpec {
	spec, _, err := mergeIntelRootSpec(src)
	if err != nil {
		panic("intelRootSpec: " + err.Error())
	}
	return spec
}

// mergeIntelRootSpec merges the nine tables into one rule per label. Two different states
// for the same slot and label are a conflict: it is recorded, and the state named in
// intelRootSpecResolutions wins. A conflict with no resolution is an error, as is a
// resolution entry that no conflict used (so the resolution table cannot go stale).
//
// A job of intelKeptDaemons is kept present through keptJobKeys; when the Mac tables give
// it a disable state that is the conflict resolved above. When the Mac tables do not
// mention it at all its prune state stays strip: the job is present, starts on demand, and
// the keep pass puts it back from .orig if prune took it out.
func mergeIntelRootSpec(src intelRootSpecSources) (*intelRootSpec, []intelRootConflict, error) {
	spec := &intelRootSpec{rules: map[string]*rootJobRule{}}
	rule := func(label string) *rootJobRule {
		r, ok := spec.rules[label]
		if !ok {
			r = &rootJobRule{}
			spec.rules[label] = r
		}
		return r
	}
	slotState := func(r *rootJobRule, slot rootJobSlot) *rootJobState {
		switch slot {
		case slotMacDaemon:
			return &r.macDaemon
		case slotMacAgent:
			return &r.macAgent
		default:
			return &r.phone
		}
	}
	conflicts := map[rootJobKey][]rootJobState{}
	var conflictOrder []rootJobKey
	addState := func(list []rootJobState, state rootJobState) []rootJobState {
		for _, s := range list {
			if s == state {
				return list
			}
		}
		return append(list, state)
	}
	record := func(slot rootJobSlot, label string, cur, state rootJobState) {
		key := rootJobKey{slot, label}
		if _, ok := conflicts[key]; !ok {
			conflictOrder = append(conflictOrder, key)
		}
		conflicts[key] = addState(addState(conflicts[key], cur), state)
	}
	assign := func(slot rootJobSlot, label string, state rootJobState) {
		r := rule(label)
		p := slotState(r, slot)
		cur := *p
		if cur == state {
			return
		}
		if cur == jobStrip {
			*p = state
			return
		}
		record(slot, label, cur, state)
		*p = state // provisional; the resolution pass sets the final state
	}
	slotForJobPath := func(path string) (rootJobSlot, error) {
		switch {
		case strings.HasPrefix(path, "/System/Library/LaunchDaemons/"):
			return slotMacDaemon, nil
		case strings.HasPrefix(path, "/System/Library/LaunchAgents/"):
			return slotMacAgent, nil
		}
		return 0, fmt.Errorf("job path %q is neither a LaunchDaemon nor a LaunchAgent", path)
	}

	// 1-4: the four Mac tables (macos.go).
	for label := range src.macCoreDaemons {
		assign(slotMacDaemon, label, jobKeep)
	}
	for label := range src.macDisabledDaemons {
		assign(slotMacDaemon, label, jobDisable)
	}
	for label := range src.macCoreAgents {
		assign(slotMacAgent, label, jobKeep)
	}
	for label := range src.macDisabledAgents {
		assign(slotMacAgent, label, jobDisable)
	}
	// 5-7: the intel tables (intel_jobs.go), keyed by the job path.
	for label, path := range src.intelDisabledAgents {
		slot, err := slotForJobPath(path)
		if err != nil {
			return nil, nil, fmt.Errorf("intelDisabledAgents[%s]: %w", label, err)
		}
		rule(label).disabledKey = path
		assign(slot, label, jobDisable)
	}
	for label, path := range src.intelActivityJobs {
		slot, err := slotForJobPath(path)
		if err != nil {
			return nil, nil, fmt.Errorf("intelActivityJobs[%s]: %w", label, err)
		}
		rule(label).activityKey = path
		assign(slot, label, jobRestore)
	}
	for label, path := range src.intelKeptDaemons {
		slot, err := slotForJobPath(path)
		if err != nil {
			return nil, nil, fmt.Errorf("intelKeptDaemons[%s]: %w", label, err)
		}
		r := rule(label)
		r.keptKey = path
		cur := *slotState(r, slot)
		if cur != jobStrip && cur != jobKeep {
			record(slot, label, cur, jobKeep)
		}
	}
	// 8-9: the phone prune tables (launchd.go).
	seen := map[string]bool{}
	for _, label := range src.launchdDisabledLabels {
		if label == "" || seen[label] {
			return nil, nil, fmt.Errorf("launchdDisabledLabels has an empty or duplicate label %q", label)
		}
		seen[label] = true
		spec.phoneDisabledOrder = append(spec.phoneDisabledOrder, label)
		assign(slotPhone, label, jobDisable)
	}
	for label := range src.launchdCoreKeepLabels {
		assign(slotPhone, label, jobKeep)
	}

	// Settle conflicts.
	var out []intelRootConflict
	used := map[rootJobKey]bool{}
	var errs []string
	for _, key := range conflictOrder {
		states := conflicts[key]
		resolved, ok := intelRootSpecResolutions[key]
		if !ok {
			names := make([]string, len(states))
			for i, s := range states {
				names[i] = s.String()
			}
			errs = append(errs, fmt.Sprintf("%s/%s: tables disagree (%s)", key.slot, key.label, strings.Join(names, ", ")))
			continue
		}
		if !containsState(states, resolved) {
			errs = append(errs, fmt.Sprintf("%s/%s: resolution %s is not one of the conflicting states", key.slot, key.label, resolved))
			continue
		}
		*slotState(rule(key.label), key.slot) = resolved
		used[key] = true
		out = append(out, intelRootConflict{slot: key.slot, label: key.label, states: states, resolved: resolved})
	}
	for key, resolved := range intelRootSpecResolutions {
		if !used[key] {
			errs = append(errs, fmt.Sprintf("resolution %s/%s -> %s was not needed", key.slot, key.label, resolved))
		}
	}
	if len(errs) > 0 {
		sort.Strings(errs)
		return nil, out, fmt.Errorf("%s", strings.Join(errs, "; "))
	}
	return spec, out, nil
}

func containsState(list []rootJobState, state rootJobState) bool {
	for _, s := range list {
		if s == state {
			return true
		}
	}
	return false
}

func (s *intelRootSpec) state(label string, slot rootJobSlot) rootJobState {
	r := s.rules[label]
	if r == nil {
		return jobStrip
	}
	switch slot {
	case slotMacDaemon:
		return r.macDaemon
	case slotMacAgent:
		return r.macAgent
	default:
		return r.phone
	}
}

func (s *intelRootSpec) macDaemonKeep(label string) bool {
	return s.state(label, slotMacDaemon) == jobKeep
}

func (s *intelRootSpec) macDaemonDisabled(label string) bool {
	return s.state(label, slotMacDaemon) == jobDisable
}

func (s *intelRootSpec) macAgentKeep(label string) bool {
	return s.state(label, slotMacAgent) == jobKeep
}

func (s *intelRootSpec) macAgentDisabled(label string) bool {
	return s.state(label, slotMacAgent) == jobDisable
}

// macDisabled reports whether a Mac root removes a job of this label, as daemon or agent.
func (s *intelRootSpec) macDisabled(label string) bool {
	return s.macDaemonDisabled(label) || s.macAgentDisabled(label)
}

func (s *intelRootSpec) phoneDisabled(label string) bool {
	return s.state(label, slotPhone) == jobDisable
}

func (s *intelRootSpec) phoneKeep(label string) bool {
	return s.state(label, slotPhone) == jobKeep
}

// phoneDisabledLabels are the labels the phone prune disables, in declaration order.
func (s *intelRootSpec) phoneDisabledLabels() []string {
	return append([]string(nil), s.phoneDisabledOrder...)
}

func (s *intelRootSpec) sortedLabels() []string {
	labels := make([]string, 0, len(s.rules))
	for label := range s.rules {
		labels = append(labels, label)
	}
	sort.Strings(labels)
	return labels
}

// keptJobKeys are the cache keys (job file paths) of intelKeptDaemons.
func (s *intelRootSpec) keptJobKeys() []string {
	var keys []string
	for _, label := range s.sortedLabels() {
		if k := s.rules[label].keptKey; k != "" {
			keys = append(keys, k)
		}
	}
	return keys
}

// disabledJobKeys are the cache keys of intelDisabledAgents.
func (s *intelRootSpec) disabledJobKeys() []string {
	var keys []string
	for _, label := range s.sortedLabels() {
		if k := s.rules[label].disabledKey; k != "" {
			keys = append(keys, k)
		}
	}
	return keys
}

// restoreJobKeys are the cache keys of intelActivityJobs.
func (s *intelRootSpec) restoreJobKeys() []string {
	var keys []string
	for _, label := range s.sortedLabels() {
		if k := s.rules[label].activityKey; k != "" {
			keys = append(keys, k)
		}
	}
	return keys
}
