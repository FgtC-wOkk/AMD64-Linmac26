// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"github.com/blacktop/go-plist"
)

func reconcileFixture() map[string]any {
	return map[string]any{
		"LaunchDaemons": map[string]any{
			"/System/Library/LaunchDaemons/com.apple.mobileassetd.plist":      map[string]any{"Label": "com.apple.mobileassetd", "RunAtLoad": true},
			"/System/Library/LaunchAgents/com.apple.AppSSOAgent.plist":        map[string]any{"Label": "com.apple.AppSSOAgent", "LaunchEvents": map[string]any{"com.apple.notifyd.matching": map[string]any{}}},
			"/System/Library/LaunchAgents/com.apple.diagnostics_agent.plist":  map[string]any{"Label": "com.apple.diagnostics_agent", "RunAtLoad": true},
			"/System/Library/LaunchDaemons/com.apple.wallpaper.export.plist":  map[string]any{"Label": "com.apple.wallpaper.export"},
			"/System/Library/LaunchAgents/com.apple.Dock.plist":               map[string]any{"Label": "com.apple.Dock", "RunAtLoad": true},
			"/System/Library/LaunchAgents/com.apple.Spotlight.plist":          map[string]any{"Label": "com.apple.Spotlight"},
			"/System/Library/LaunchAgents/com.example.agent.plist":            map[string]any{"Label": "com.example.agent", "RunAtLoad": true, "KeepAlive": true, "StartInterval": int64(60)},
			"/System/Library/LaunchDaemons/com.apple.WindowServer.plist":      map[string]any{"Label": "com.apple.WindowServer", "RunAtLoad": true},
			"/System/Library/LaunchDaemons/com.apple.syslogd.plist":           map[string]any{"Label": "com.apple.syslogd"},
			"/System/Library/LaunchDaemons/com.apple.logd.plist":              map[string]any{"Label": "com.apple.logd", "Program": "/missing/binary"},
			"/System/Library/LaunchDaemons/com.apple.mobileactivationd.plist": map[string]any{"Label": "com.apple.mobileactivationd", "Program": "/missing/activationd"},
			"/System/Library/LaunchDaemons/com.apple.loginwindow.plist":       map[string]any{"Label": "com.apple.loginwindow", "Program": "/sbin/loginwindow"},
			"/System/Library/LaunchAgents/com.apple.wifi.WiFiAgent.plist":     map[string]any{"Label": "com.apple.wifi.WiFiAgent"},
		},
		"Other": map[string]any{"keep": true},
	}
}

func reconcileActivity() map[string]any {
	return map[string]any{
		xpcActivityEvents: map[string]any{"com.apple.osanalytics.submissions.submit": map[string]any{"Interval": int64(3600)}},
	}
}

func TestReconcileIntelRootPureAndIdempotent(t *testing.T) {
	orig := reconcileFixture()
	origJobs := orig["LaunchDaemons"].(map[string]any)
	origJobs["/System/Library/LaunchAgents/com.apple.diagnostics_agent.plist"] = map[string]any{
		"Label": "com.apple.diagnostics_agent", "LaunchEvents": reconcileActivity()}
	opts := reconcileOptions{
		ProgramExists:  func(p string) bool { return p != "/missing/binary" && p != "/missing/activationd" },
		SessionProgram: true,
		DesktopHelper:  true,
	}
	out := reconcileIntelRoot(orig, intelSpec, opts)
	jobs := out["LaunchDaemons"].(map[string]any)

	if _, ok := jobs["/System/Library/LaunchDaemons/com.apple.logd.plist"]; ok {
		t.Error("job with a missing program stayed")
	}
	if job, ok := jobs["/System/Library/LaunchDaemons/com.apple.mobileactivationd.plist"]; !ok || job.(map[string]any)["Program"] != "/missing/activationd" {
		t.Error("mobileactivationd was not kept verbatim")
	}
	if _, ok := jobs["/System/Library/LaunchDaemons/com.apple.wallpaper.export.plist"]; ok {
		t.Error("wallpaper.export stayed")
	}
	if _, ok := jobs["/System/Library/LaunchDaemons/com.apple.mobileassetd.plist"]; !ok {
		t.Error("mobileassetd lost")
	}
	if _, ok := jobs["/System/Library/LaunchAgents/com.apple.wifi.WiFiAgent.plist"]; ok {
		t.Error("disabled intel agent stayed")
	}
	if ev := jobs["/System/Library/LaunchAgents/com.apple.diagnostics_agent.plist"].(map[string]any)["LaunchEvents"].(map[string]any); ev[xpcActivityEvents] == nil {
		t.Error("diagnostics_agent activity not restored")
	}
	if job := jobs["/System/Library/LaunchAgents/com.example.agent.plist"].(map[string]any); job["RunAtLoad"] != nil || job["KeepAlive"] != nil || job["StartInterval"] != nil {
		t.Errorf("non-core agent was not stripped: %v", job)
	}
	if job := jobs["/System/Library/LaunchAgents/com.apple.Spotlight.plist"].(map[string]any); job["RunAtLoad"] != true || job["KeepAlive"] != true {
		t.Error("Spotlight core agent was not kept eager")
	}
	if env := jobs["/System/Library/LaunchDaemons/com.apple.WindowServer.plist"].(map[string]any)["EnvironmentVariables"].(map[string]any); env["CA_DISABLE_SCL_CURSOR"] != "1" {
		t.Error("WindowServer env missing")
	}
	le := jobs["/System/Library/LaunchDaemons/com.apple.syslogd.plist"].(map[string]any)["LaunchEvents"].(map[string]any)
	if le["com.apple.notifyd.matching"] == nil {
		t.Error("syslogd launch event missing")
	}
	lg := jobs["/System/Library/LaunchDaemons/com.apple.loginwindow.plist"].(map[string]any)
	if lg["Program"] != intelSessionProgram {
		t.Error("loginwindow session binding missing")
	}
	if _, ok := jobs[idroidDesktopJob]; ok {
		t.Error("desktop helper stayed with a session program")
	}

	// Pure and idempotent: applying it to its own output changes nothing.
	if again := reconcileIntelRoot(out, intelSpec, opts); !reflect.DeepEqual(out, again) {
		t.Errorf("reconcile is not idempotent:\nfirst %#v\nsecond %#v", out, again)
	}
	// The input was not mutated.
	if _, ok := orig["LaunchDaemons"].(map[string]any)["/System/Library/LaunchAgents/com.example.agent.plist"].(map[string]any)["RunAtLoad"]; !ok {
		t.Error("input document was mutated")
	}
}

func TestSyncMatchesLegacyPruneAndKeep(t *testing.T) {
	mk := func(t *testing.T, dir string) string {
		t.Helper()
		root := filepath.Join(dir, "root")
		cachePath := filepath.Join(root, "System/Library/xpc/launchd.plist")
		write := func(path string, doc map[string]any) {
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
		orig := reconcileFixture()
		write(cachePath+".orig", orig)
		write(cachePath, orig)
		for key, job := range orig["LaunchDaemons"].(map[string]any) {
			write(filepath.Join(root, key), job.(map[string]any))
		}
		if err := backupJobDir(root, "System/Library/LaunchDaemons"); err != nil {
			t.Fatal(err)
		}
		if err := backupJobDir(root, "System/Library/LaunchAgents"); err != nil {
			t.Fatal(err)
		}
		return root
	}
	base := t.TempDir()
	r1, r2 := mk(t, filepath.Join(base, "a")), mk(t, filepath.Join(base, "b"))
	if err := pruneMacLaunchd(r1); err != nil {
		t.Fatal(err)
	}
	if err := keepIntelJobs(r1); err != nil {
		t.Fatal(err)
	}
	if err := syncIntelRoot(r2); err != nil {
		t.Fatal(err)
	}
	readDoc := func(root string) map[string]any {
		raw, err := os.ReadFile(filepath.Join(root, "System/Library/xpc/launchd.plist"))
		if err != nil {
			t.Fatal(err)
		}
		var doc map[string]any
		if _, err := plist.Unmarshal(raw, &doc); err != nil {
			t.Fatal(err)
		}
		return doc
	}
	if !reflect.DeepEqual(readDoc(r1), readDoc(r2)) {
		a, _ := plist.Marshal(readDoc(r1), plist.BinaryFormat)
		b, _ := plist.Marshal(readDoc(r2), plist.BinaryFormat)
		t.Fatalf("legacy and sync cache differ:\n%x\n%x", a, b)
	}
	// Both produce the same LaunchDaemons and LaunchAgents file names.
	for _, sub := range []string{"System/Library/LaunchDaemons", "System/Library/LaunchAgents"} {
		names := func(root string) []string {
			entries, _ := os.ReadDir(filepath.Join(root, sub))
			var out []string
			for _, e := range entries {
				out = append(out, e.Name())
			}
			return out
		}
		if !reflect.DeepEqual(names(r1), names(r2)) {
			t.Errorf("%s differs: legacy %v sync %v", sub, names(r1), names(r2))
		}
	}
}
