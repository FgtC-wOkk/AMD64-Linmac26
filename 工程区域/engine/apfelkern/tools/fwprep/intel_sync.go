// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// intelSpecStamp is the file under System/Library/xpc that records which intelRootSpec built
// the root's launchd state. It is the content hash of the merged spec table (C1 #5-b).
const intelSpecStamp = "System/Library/xpc/.intel.spec"

// digest is the content hash of the merged spec: every label's state per slot, the intel
// job paths and the phone disabled order.
func (s *intelRootSpec) digest() string {
	h := sha256.New()
	for _, label := range s.sortedLabels() {
		r := s.rules[label]
		fmt.Fprintf(h, "%s|d%d|a%d|p%d|k%s|x%s|r%s\n", label, r.macDaemon, r.macAgent, r.phone,
			r.keptKey, r.disabledKey, r.activityKey)
	}
	h.Write([]byte("phone-disabled:"))
	for _, l := range s.phoneDisabledOrder {
		fmt.Fprintf(h, "%s,", l)
	}
	return hex.EncodeToString(h.Sum(nil))
}

// syncIntelRoot is `fwprep intel -sync`: the single host startup call (C1 #5-b). It applies
// the data fixes and the registry check, and reconciles the launchd root state from
// launchd.plist.orig in one pass: pruneMacLaunchd (which applies the session job), then
// keepIntelJobs (kept daemons and agents, disabled agents, restored activities), then the
// default Dock tiles. The spec hash is written to the stamp only after the pass completes;
// a root whose stamp matches the current spec skips the reconcile and only runs the cheap
// idempotent steps.
func syncIntelRoot(root string) error {
	if err := ensureMacOSDataFixes(root); err != nil {
		return err
	}
	if err := ensureIntelRegistry(root); err != nil {
		return err
	}
	if _, err := os.Stat(filepath.Join(root, "System/Library/xpc/launchd.plist")); err != nil {
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	want := intelSpec.digest()
	stampPath := filepath.Join(root, intelSpecStamp)
	if b, err := os.ReadFile(stampPath); err == nil && strings.TrimSpace(string(b)) == want {
		return addDefaultDockTiles(root)
	}
	if err := pruneMacLaunchd(root); err != nil {
		return err
	}
	if err := keepIntelJobs(root); err != nil {
		return err
	}
	if err := addDefaultDockTiles(root); err != nil {
		return err
	}
	return writeFileAtomic(stampPath, []byte(want+"\n"))
}
