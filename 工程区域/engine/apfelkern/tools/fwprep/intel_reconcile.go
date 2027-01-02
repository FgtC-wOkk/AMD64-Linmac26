// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"path/filepath"
	"strings"
)

// reconcileOptions are the few facts about the root the pure reconcile needs.
type reconcileOptions struct {
	ProgramExists  func(prog string) bool
	SessionProgram bool // the session program is installed in the root
	DesktopHelper  bool // Library/Application Support/iDroid/desktop-init.rb exists
}

func clonePlistValue(v any) any {
	switch x := v.(type) {
	case map[string]any:
		out := make(map[string]any, len(x))
		for k, e := range x {
			out[k] = clonePlistValue(e)
		}
		return out
	case []any:
		out := make([]any, len(x))
		for i, e := range x {
			out[i] = clonePlistValue(e)
		}
		return out
	default:
		return v
	}
}

func stripEagerKeys(job map[string]any) {
	delete(job, "RunAtLoad")
	delete(job, "KeepAlive")
	delete(job, "LaunchEvents")
	delete(job, "StartInterval")
	delete(job, "StartCalendarInterval")
}

// reconcileIntelRoot is the single pure function of the Intel root's launchd state (C1
// #5-b): given the firmware's original job cache and the spec, it returns the final cache
// document with prune, kept jobs, restored activities, the desktop helper and the session
// binding already in their final order. It does not touch the filesystem and is idempotent:
// reconcileIntelRoot(reconcileIntelRoot(orig)) == reconcileIntelRoot(orig).
func reconcileIntelRoot(orig map[string]any, spec *intelRootSpec, opts reconcileOptions) map[string]any {
	doc := map[string]any{}
	for k, v := range orig {
		doc[k] = clonePlistValue(v)
	}
	origJobs, _ := orig["LaunchDaemons"].(map[string]any)
	lds, _ := doc["LaunchDaemons"].(map[string]any)
	if lds == nil {
		lds = map[string]any{}
		doc["LaunchDaemons"] = lds
	}

	// 1. Prune: disable, missing program, core keep / strip, special cases.
	for key, rawJob := range lds {
		job, ok := rawJob.(map[string]any)
		if !ok {
			continue
		}
		label, _ := job["Label"].(string)
		baseLabel := strings.TrimSuffix(filepath.Base(key), ".plist")
		isAgent := strings.HasPrefix(key, "/System/Library/LaunchAgents/")
		if label == "com.apple.mobileactivationd" {
			continue
		}
		if isAgent {
			if spec.macAgentDisabled(label) || spec.macAgentDisabled(baseLabel) {
				delete(lds, key)
				continue
			}
		} else if spec.macDaemonDisabled(label) {
			delete(lds, key)
			continue
		}
		if prog := macJobProgram(job); prog != "" && opts.ProgramExists != nil && !opts.ProgramExists(prog) {
			delete(lds, key)
			continue
		}
		if label == "com.apple.WindowServer" {
			env, _ := job["EnvironmentVariables"].(map[string]any)
			if env == nil {
				env = map[string]any{}
				job["EnvironmentVariables"] = env
			}
			env["CA_DISABLE_SCL_CURSOR"] = "1"
		}
		if isAgent {
			if spec.macAgentKeep(label) || spec.macAgentKeep(baseLabel) {
				if label == "com.apple.Spotlight" {
					job["RunAtLoad"] = true
					job["KeepAlive"] = true
				}
			} else {
				stripEagerKeys(job)
			}
		} else if spec.macDaemonKeep(label) {
			if label == "com.apple.syslogd" {
				le, _ := job["LaunchEvents"].(map[string]any)
				if le == nil {
					le = map[string]any{}
					job["LaunchEvents"] = le
				}
				if _, exists := le["com.apple.notifyd.matching"]; !exists {
					le["com.apple.notifyd.matching"] = map[string]any{
						"dev.idroid.notifyd.keep": map[string]any{"Notification": "dev.idroid.notifyd.keep"},
					}
				}
			}
		} else {
			stripEagerKeys(job)
		}
	}

	// Desktop backdrop helper: pruneMacLaunchd adds it, applyIntelSessionJob takes it out
	// when the session program is installed.
	if opts.DesktopHelper && !opts.SessionProgram {
		lds["/System/Library/LaunchAgents/dev.idroid.macos.desktop.plist"] = macDesktopAgentSpec()
	}

	// 2. Keep stage (keepIntelJobs): restore kept jobs from orig, remove disabled agents,
	// give activity jobs their xpc activity events back.
	for _, key := range spec.keptJobKeys() {
		if origJob, ok := origJobs[key]; ok {
			if _, have := lds[key]; !have {
				lds[key] = clonePlistValue(origJob)
			}
		}
	}
	for _, key := range spec.disabledJobKeys() {
		delete(lds, key)
	}
	for _, key := range spec.restoreJobKeys() {
		origJob, _ := origJobs[key].(map[string]any)
		job, _ := lds[key].(map[string]any)
		if origJob != nil && job != nil {
			withActivities(job, origJob)
		}
	}

	// 3. Session binding: loginwindow points at the installed session program.
	if opts.SessionProgram {
		if lg, _ := lds[loginwindowJob].(map[string]any); lg != nil {
			sessionJob(lg)
		}
		for _, kind := range []string{"LaunchDaemons", "LaunchAgents"} {
			if jobs, _ := doc[kind].(map[string]any); jobs != nil {
				delete(jobs, idroidDesktopJob)
			}
		}
	}
	return doc
}

// reconcileJobFiles returns the XML job files derived from the reconciled cache: base name
// -> bytes for /System/Library/LaunchDaemons and /System/Library/LaunchAgents.
func reconcileJobFiles(root string, cache map[string]any) (map[string][]byte, map[string][]byte, error) {
	lds, _ := cache["LaunchDaemons"].(map[string]any)
	daemons := map[string][]byte{}
	agents := map[string][]byte{}
	for key, rawJob := range lds {
		base := filepath.Base(key)
		var b []byte
		if key == "/System/Library/LaunchDaemons/com.apple.mobileactivationd.plist" {
			if raw, err := readOrigJobFile(root, key); err == nil {
				daemons[base] = raw
				continue
			}
		}
		raw, err := marshalJobXML(rawJob)
		if err != nil {
			return nil, nil, err
		}
		b = raw
		switch {
		case strings.HasPrefix(key, "/System/Library/LaunchDaemons/"):
			daemons[base] = b
		case strings.HasPrefix(key, "/System/Library/LaunchAgents/"):
			agents[base] = b
		}
	}
	return daemons, agents, nil
}
