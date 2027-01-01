// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"slices"
	"strings"
	"testing"
)

func TestIntelRootSpecMergesNineTables(t *testing.T) {
	spec, conflicts, err := mergeIntelRootSpec(declaredIntelRootSpecSources())
	if err != nil {
		t.Fatalf("merge: %v", err)
	}
	// Exactly one disagreement is known: mobileassetd disabled by macDisabledDaemons and
	// kept by intelKeptDaemons; it was settled to keep.
	if len(conflicts) != 1 {
		t.Fatalf("conflicts: %+v", conflicts)
	}
	c := conflicts[0]
	if c.slot != slotMacDaemon || c.label != "com.apple.mobileassetd" || c.resolved != jobKeep ||
		!containsState(c.states, jobDisable) || !containsState(c.states, jobKeep) {
		t.Fatalf("conflict %+v", c)
	}
	if !spec.macDaemonKeep("com.apple.mobileassetd") || spec.macDaemonDisabled("com.apple.mobileassetd") {
		t.Fatal("mobileassetd is not kept on the Mac root")
	}
	// The phone root has its own disabled list; the resolution belongs to the Mac root.
	if !spec.phoneDisabled("com.apple.mobileassetd") {
		t.Fatal("the phone root lost mobileassetd's disable state")
	}

	cases := []struct {
		label string
		slot  rootJobSlot
		want  rootJobState
	}{
		{"com.apple.logd", slotMacDaemon, jobKeep},
		{"com.apple.wallpaper.export", slotMacDaemon, jobDisable},
		{"com.apple.Dock", slotMacAgent, jobKeep},
		{"com.apple.Siri", slotMacAgent, jobDisable},
		{"com.apple.wifi.WiFiAgent", slotMacAgent, jobDisable},
		{"com.apple.BTServer.cloudpairing", slotMacAgent, jobDisable},
		{"com.apple.diagnostics_agent", slotMacAgent, jobRestore},
		// A kept job that the Mac tables do not disable stays on demand; keptJobKeys
		// still puts it back if prune took it out.
		{"com.apple.AppSSOAgent", slotMacAgent, jobStrip},
		{"com.example.not-listed", slotMacDaemon, jobStrip},
		{"com.apple.sharingd", slotPhone, jobStrip},
	}
	for _, tc := range cases {
		if got := spec.state(tc.label, tc.slot); got != tc.want {
			t.Errorf("%s/%s: %s, want %s", tc.slot, tc.label, got, tc.want)
		}
	}

	kept := spec.keptJobKeys()
	wantKept := []string{
		"/System/Library/LaunchDaemons/com.apple.mobileassetd.plist",
		"/System/Library/LaunchAgents/com.apple.AppSSOAgent.plist",
	}
	for _, k := range wantKept {
		if !slices.Contains(kept, k) {
			t.Errorf("keptJobKeys %v lacks %s", kept, k)
		}
	}
	if len(kept) != len(wantKept) {
		t.Errorf("keptJobKeys: %v", kept)
	}
	disabled := spec.disabledJobKeys()
	if len(disabled) != 2 ||
		!slices.Contains(disabled, "/System/Library/LaunchAgents/com.apple.wifi.WiFiAgent.plist") ||
		!slices.Contains(disabled, "/System/Library/LaunchAgents/com.apple.cloudpaird.plist") {
		t.Errorf("disabledJobKeys: %v", disabled)
	}
	restore := spec.restoreJobKeys()
	if len(restore) != 1 || restore[0] != "/System/Library/LaunchAgents/com.apple.diagnostics_agent.plist" {
		t.Errorf("restoreJobKeys: %v", restore)
	}
	if !slices.Equal(spec.phoneDisabledLabels(), launchdDisabledLabels) {
		t.Error("phoneDisabledLabels changed order or content")
	}
}

func cloneBoolMap(m map[string]bool) map[string]bool {
	out := make(map[string]bool, len(m))
	for k, v := range m {
		out[k] = v
	}
	return out
}

func TestIntelRootSpecRejectsUnresolvedConflict(t *testing.T) {
	src := declaredIntelRootSpecSources()
	src.macCoreDaemons = cloneBoolMap(src.macCoreDaemons)
	src.macDisabledDaemons = cloneBoolMap(src.macDisabledDaemons)
	src.macCoreDaemons["com.example.conflict"] = true
	src.macDisabledDaemons["com.example.conflict"] = true
	_, _, err := mergeIntelRootSpec(src)
	if err == nil {
		t.Fatal("an unresolved conflict was accepted")
	}
	if !strings.Contains(err.Error(), "com.example.conflict") {
		t.Fatalf("conflict not named in the error: %v", err)
	}
}

func TestIntelRootSpecRejectsStaleResolution(t *testing.T) {
	src := declaredIntelRootSpecSources()
	src.macDisabledDaemons = cloneBoolMap(src.macDisabledDaemons)
	delete(src.macDisabledDaemons, "com.apple.mobileassetd")
	if _, _, err := mergeIntelRootSpec(src); err == nil {
		t.Fatal("a resolution that no conflict needed was accepted")
	}
}

func TestIntelRootSpecRejectsDuplicatePhoneLabel(t *testing.T) {
	src := declaredIntelRootSpecSources()
	src.launchdDisabledLabels = append(append([]string(nil), src.launchdDisabledLabels...), src.launchdDisabledLabels[0])
	if _, _, err := mergeIntelRootSpec(src); err == nil {
		t.Fatal("a duplicate phone label was accepted")
	}
}

func TestIntelRootSpecRejectsBadJobPath(t *testing.T) {
	src := declaredIntelRootSpecSources()
	src.intelKeptDaemons = map[string]string{"com.example.job": "/tmp/com.example.job.plist"}
	if _, _, err := mergeIntelRootSpec(src); err == nil {
		t.Fatal("a job path outside LaunchDaemons/LaunchAgents was accepted")
	}
}
