// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/blacktop/go-plist"
)

func TestIntelSpecDigest(t *testing.T) {
	a := intelSpec.digest()
	b := mustIntelRootSpec(declaredIntelRootSpecSources()).digest()
	if a != b {
		t.Fatalf("digest not deterministic: %s vs %s", a, b)
	}
	src := declaredIntelRootSpecSources()
	src.macDisabledAgents = cloneBoolMap(src.macDisabledAgents)
	src.macDisabledAgents["com.example.new-daemon"] = true
	c := mustIntelRootSpec(src).digest()
	if c == a {
		t.Fatal("digest did not change with a new rule")
	}
}

func TestSyncIntelRootWritesStampAndSkipsUnchanged(t *testing.T) {
	root := t.TempDir()
	cachePath := filepath.Join(root, "System/Library/xpc/launchd.plist")
	write := func(path string, doc map[string]any) {
		t.Helper()
		raw, err := plist.Marshal(doc, plist.BinaryFormat)
		if err != nil {
			t.Fatal(err)
		}
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, raw, 0o644); err != nil {
			t.Fatal(err)
		}
	}
	keptKey := intelSpec.rules["com.apple.mobileassetd"].keptKey
	diagKey := intelSpec.rules["com.apple.diagnostics_agent"].activityKey
	diagOrig := map[string]any{"Label": "com.apple.diagnostics_agent", "LaunchEvents": map[string]any{
		xpcActivityEvents: map[string]any{"com.apple.osanalytics.submissions.submit": map[string]any{"Interval": int64(3600)}}}}
	orig := map[string]any{"LaunchDaemons": map[string]any{
		keptKey: map[string]any{"Label": "com.apple.mobileassetd", "RunAtLoad": true},
		diagKey: diagOrig,
	}}
	write(cachePath+".orig", orig)
	write(cachePath, orig)

	if err := syncIntelRoot(root); err != nil {
		t.Fatalf("first sync: %v", err)
	}
	stamp, err := os.ReadFile(filepath.Join(root, intelSpecStamp))
	if err != nil {
		t.Fatalf("stamp: %v", err)
	}
	if strings.TrimSpace(string(stamp)) != intelSpec.digest() {
		t.Fatalf("stamp %q, want digest", stamp)
	}
	raw, err := os.ReadFile(cachePath)
	if err != nil {
		t.Fatal(err)
	}
	var doc map[string]any
	if _, err := plist.Unmarshal(raw, &doc); err != nil {
		t.Fatal(err)
	}
	jobs, _ := doc["LaunchDaemons"].(map[string]any)
	if _, ok := jobs[keptKey]; !ok {
		t.Error("sync did not keep mobileassetd in the cache")
	}
	if job, _ := jobs[diagKey].(map[string]any); job == nil {
		t.Error("diagnostics_agent missing from cache")
	} else if ev, _ := job["LaunchEvents"].(map[string]any); ev[xpcActivityEvents] == nil {
		t.Errorf("diagnostics_agent activity not restored: %v", job["LaunchEvents"])
	}

	// Unchanged spec: the stamp matches, the reconcile (which needs .orig) is skipped.
	if err := os.Remove(cachePath + ".orig"); err != nil {
		t.Fatal(err)
	}
	if err := syncIntelRoot(root); err != nil {
		t.Fatalf("second sync with matching stamp should skip reconcile: %v", err)
	}
	// A stale stamp makes the next sync reconcile again.
	if err := os.WriteFile(filepath.Join(root, intelSpecStamp), []byte("stale\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	write(cachePath+".orig", orig)
	if err := syncIntelRoot(root); err != nil {
		t.Fatalf("third sync: %v", err)
	}
	stamp2, _ := os.ReadFile(filepath.Join(root, intelSpecStamp))
	if strings.TrimSpace(string(stamp2)) != intelSpec.digest() {
		t.Fatalf("stamp after reconcile %q", stamp2)
	}
}
