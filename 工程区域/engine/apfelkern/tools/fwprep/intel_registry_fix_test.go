// SPDX-License-Identifier: GPL-3.0-or-later

package main

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

// oldIntelRegistry writes the Mac registry an older fwprep made: no Intel identity
// properties on the root or the platform expert.
func oldIntelRegistry(t *testing.T, root string) string {
	t.Helper()
	dir := filepath.Join(root, registryDir)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, registryFile)
	old := serializeRegistry(nodeValue(buildMacRegistry(intelTree())))
	if err := os.WriteFile(path, old, 0o644); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestEnsureIntelRegistryRepairsOldRoot(t *testing.T) {
	root := t.TempDir()
	path := oldIntelRegistry(t, root)
	before, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if ok, err := intelRegistryComplete(path); err != nil || ok {
		t.Fatalf("the old registry is reported complete=%v, err=%v", ok, err)
	}
	if err := ensureIntelRegistry(root); err != nil {
		t.Fatalf("ensureIntelRegistry: %v", err)
	}
	if ok, err := intelRegistryComplete(path); err != nil || !ok {
		t.Fatalf("repaired registry complete=%v, err=%v", ok, err)
	}
	repaired, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Equal(before, repaired) {
		t.Fatal("the old registry was not rewritten")
	}
	// A complete registry is left byte-for-byte as it is.
	if err := ensureIntelRegistry(root); err != nil {
		t.Fatalf("second ensureIntelRegistry: %v", err)
	}
	again, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(repaired, again) {
		t.Fatal("a complete registry was rewritten")
	}
}

func TestFixIntelRootRepairsRegistry(t *testing.T) {
	root := t.TempDir()
	path := oldIntelRegistry(t, root)
	if err := fixIntelRoot(root); err != nil {
		t.Fatalf("fixIntelRoot: %v", err)
	}
	if ok, err := intelRegistryComplete(path); err != nil || !ok {
		t.Fatalf("fixIntelRoot did not repair the registry: complete=%v err=%v", ok, err)
	}
}

func TestEnsureIntelRegistrySkipsRootWithoutRegistry(t *testing.T) {
	root := t.TempDir()
	if err := ensureIntelRegistry(root); err != nil {
		t.Fatalf("ensureIntelRegistry: %v", err)
	}
	if _, err := os.Stat(filepath.Join(root, registryDir)); !os.IsNotExist(err) {
		t.Fatalf("a registry was created for a root that has none: %v", err)
	}
}
