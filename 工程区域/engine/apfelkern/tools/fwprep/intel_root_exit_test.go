// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"github.com/blacktop/go-plist"
)

// #5-b exit condition: a new daemon is one line in the source tables and one test; the
// merged spec picks it up in the right slot without touching reconcile/sync.
func TestAddingOneDaemonIsOneLineAndOneCase(t *testing.T) {
	src := declaredIntelRootSpecSources()
	src.macDisabledDaemons = cloneBoolMap(src.macDisabledDaemons)
	src.macDisabledDaemons["com.example.newdaemon"] = true // the one line
	spec := mustIntelRootSpec(src)
	if !spec.macDaemonDisabled("com.example.newdaemon") {
		t.Fatal("the one-line daemon is not in the merged spec")
	}
	if spec.digest() == intelSpec.digest() {
		t.Fatal("spec digest does not change when a daemon is added")
	}
	orig := map[string]any{"LaunchDaemons": map[string]any{
		"/System/Library/LaunchDaemons/com.example.newdaemon.plist": map[string]any{"Label": "com.example.newdaemon"},
		"/System/Library/LaunchDaemons/com.apple.logd.plist":        map[string]any{"Label": "com.apple.logd"},
	}}
	out := reconcileIntelRoot(orig, spec, reconcileOptions{ProgramExists: func(string) bool { return true }})
	jobs := out["LaunchDaemons"].(map[string]any)
	if _, ok := jobs["/System/Library/LaunchDaemons/com.example.newdaemon.plist"]; ok {
		t.Fatal("reconcile did not apply the one-line disable")
	}
	if _, ok := jobs["/System/Library/LaunchDaemons/com.apple.logd.plist"]; !ok {
		t.Fatal("unrelated core daemon lost")
	}
}

// .orig stays on the root after sync and is still what the next reconcile rebuilds from:
// if the live cache drifts, a stale stamp makes sync restore the reconciled state exactly.
func TestOrigStaysAndRebuildsDriftedCache(t *testing.T) {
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
		_ = os.Remove(path)
		if err := os.WriteFile(path, raw, 0o644); err != nil {
			t.Fatal(err)
		}
	}
	orig := reconcileFixture()
	write(cachePath+".orig", orig)
	write(cachePath, orig)
	if err := syncIntelRoot(root); err != nil {
		t.Fatalf("first sync: %v", err)
	}
	raw, err := os.ReadFile(cachePath)
	if err != nil {
		t.Fatal(err)
	}
	var first map[string]any
	if _, err := plist.Unmarshal(raw, &first); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(cachePath + ".orig"); err != nil {
		t.Fatalf(".orig must stay after sync: %v", err)
	}
	// Drift the live cache and make the stamp stale; sync must rebuild from .orig.
	write(cachePath, map[string]any{"LaunchDaemons": map[string]any{}})
	if err := os.WriteFile(filepath.Join(root, intelSpecStamp), []byte("stale\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := syncIntelRoot(root); err != nil {
		t.Fatalf("rebuild sync: %v", err)
	}
	raw2, err := os.ReadFile(cachePath)
	if err != nil {
		t.Fatal(err)
	}
	var second map[string]any
	if _, err := plist.Unmarshal(raw2, &second); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("rebuilt cache differs from the reconciled cache")
	}
	// Idempotent: one more sync with the current stamp leaves the cache identical.
	if err := syncIntelRoot(root); err != nil {
		t.Fatal(err)
	}
	raw3, _ := os.ReadFile(cachePath)
	var third map[string]any
	if _, err := plist.Unmarshal(raw3, &third); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, third) {
		t.Fatal("idempotent sync changed the cache")
	}
}
