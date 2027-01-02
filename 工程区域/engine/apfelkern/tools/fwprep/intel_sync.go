// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/blacktop/go-plist"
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

func marshalJobXML(job any) ([]byte, error) {
	return plist.Marshal(job, plist.XMLFormat)
}

// readOrigJobFile reads a job file from LaunchDaemons.orig (the raw bytes kept by prune for
// mobileactivationd); it falls back to the live dir when no backup exists yet.
func readOrigJobFile(root, key string) ([]byte, error) {
	base := filepath.Base(key)
	if b, err := os.ReadFile(filepath.Join(root, "System/Library/LaunchDaemons.orig", base)); err == nil {
		return b, nil
	}
	return os.ReadFile(filepath.Join(root, key))
}

// backupJobDir renames a job directory to <dir>.orig when the backup does not exist yet
// (LaunchAgents also re-absorbs a .disabled directory, as pruneMacLaunchd does).
func backupJobDir(root, rel string) error {
	dir := filepath.Join(root, rel)
	orig := dir + ".orig"
	if _, err := os.Stat(orig); err == nil {
		return nil
	} else if !os.IsNotExist(err) {
		return err
	}
	if info, err := os.Stat(dir); err == nil && info.IsDir() {
		if rel == "System/Library/LaunchAgents" {
			if entries, derr := os.ReadDir(dir + ".disabled"); derr == nil {
				for _, e := range entries {
					_ = os.Rename(filepath.Join(dir+".disabled", e.Name()), filepath.Join(dir, e.Name()))
				}
				_ = os.RemoveAll(dir + ".disabled")
			}
		}
		return os.Rename(dir, orig)
	}
	return nil
}

func writeJobDir(dir string, files map[string][]byte) error {
	if err := os.RemoveAll(dir); err != nil {
		return err
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	for base, b := range files {
		if err := os.WriteFile(filepath.Join(dir, base), b, 0o444); err != nil {
			return err
		}
	}
	return nil
}

// syncIntelRoot is `fwprep intel -sync`: the single host startup call (C1 #5-b). On a root
// whose spec stamp differs (or is absent, an old root) it runs reconcileIntelRoot once from
// launchd.plist.orig and materialises the cache, the job directories and the session job,
// then writes the stamp. A root with the current stamp only runs the idempotent data fixes,
// registry check and dock check.
func syncIntelRoot(root string) error {
	if err := ensureMacOSDataFixes(root); err != nil {
		return err
	}
	if err := ensureIntelRegistry(root); err != nil {
		return err
	}
	cachePath := filepath.Join(root, "System/Library/xpc/launchd.plist")
	if _, err := os.Stat(cachePath); err != nil {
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
	origPath := cachePath + ".orig"
	if _, err := os.Stat(origPath); os.IsNotExist(err) {
		raw, err := os.ReadFile(cachePath)
		if err != nil {
			return err
		}
		if err := writeFileAtomic(origPath, raw); err != nil {
			return err
		}
	} else if err != nil {
		return err
	}
	if err := backupJobDir(root, "System/Library/LaunchDaemons"); err != nil {
		return err
	}
	if err := backupJobDir(root, "System/Library/LaunchAgents"); err != nil {
		return err
	}
	raw, err := os.ReadFile(origPath)
	if err != nil {
		return err
	}
	var orig map[string]any
	if _, err := plist.Unmarshal(raw, &orig); err != nil {
		return fmt.Errorf("unmarshal launchd.plist.orig: %w", err)
	}
	_, sessionErr := os.Stat(filepath.Join(root, intelSessionProgram))
	_, desktopErr := os.Stat(filepath.Join(root, "Library/Application Support/iDroid/desktop-init.rb"))
	opts := reconcileOptions{
		ProgramExists: func(prog string) bool {
			_, err := os.Stat(filepath.Join(root, strings.TrimPrefix(prog, "/")))
			return err == nil
		},
		SessionProgram: sessionErr == nil,
		DesktopHelper:  desktopErr == nil,
	}
	cache := reconcileIntelRoot(orig, intelSpec, opts)
	daemons, agents, err := reconcileJobFiles(root, cache)
	if err != nil {
		return err
	}
	out, err := plist.Marshal(cache, plist.BinaryFormat)
	if err != nil {
		return err
	}
	if err := writeFileAtomic(cachePath, out); err != nil {
		return err
	}
	if err := os.Chmod(cachePath, 0o444); err != nil {
		return err
	}
	if err := writeJobDir(filepath.Join(root, "System/Library/LaunchDaemons"), daemons); err != nil {
		return err
	}
	if err := writeJobDir(filepath.Join(root, "System/Library/LaunchAgents"), agents); err != nil {
		return err
	}
	// applyIntelSessionJob's cleanup of the old iDroid desktop helper files.
	if opts.SessionProgram {
		for _, name := range []string{
			idroidDesktopJob,
			"/Library/LaunchAgents/dev.idroid.macos.desktop.plist",
			idroidDesktopFolder + "/desktop-init.rb",
			idroidDesktopFolder + "/wallpaper.jpg",
		} {
			if err := os.Remove(filepath.Join(root, name)); err != nil && !os.IsNotExist(err) {
				return err
			}
		}
		_ = os.Remove(filepath.Join(root, idroidDesktopFolder))
	}
	if err := addDefaultDockTiles(root); err != nil {
		return err
	}
	return writeFileAtomic(stampPath, []byte(want+"\n"))
}
