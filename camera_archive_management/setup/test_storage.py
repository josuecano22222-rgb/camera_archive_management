"""The private directories for datasets and tile packs, in a temporary directory."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from camera_archive_management.setup import storage

CONTENT = b"tiles"


class TestPrivateStorage(unittest.TestCase):
	def setUp(self):
		directory = tempfile.TemporaryDirectory()
		self.addCleanup(directory.cleanup)
		self.private = Path(directory.name).resolve() / "private"
		self.private.mkdir()
		for name, value in {
			"_site_private_root": lambda: self.private,
			"_allowed_ids": lambda key: {"nl-2026"} if key == "camera_archive_dataset_ids" else {"pack-1"},
		}.items():
			patcher = patch.object(storage, name, value)
			patcher.start()
			self.addCleanup(patcher.stop)

	def manifest(self, **changes) -> dict:
		file = {
			"path": "part/a.bin",
			"size_bytes": len(CONTENT),
			"sha256": hashlib.sha256(CONTENT).hexdigest(),
		}
		return {
			"manifest_version": 1,
			"kind": "dataset",
			"id": "nl-2026",
			"version": "1",
			"source": "Test",
			"license": "Test",
			"attribution": "Test",
			"files": [{**file, **changes.pop("file", {})}],
			**changes,
		}

	def write_file(self) -> Path:
		path = storage.dataset_path("nl-2026", "part", create=True) / "a.bin"
		path.write_bytes(CONTENT)
		return path

	def test_the_layout_can_be_created_again(self):
		for _run in range(2):
			paths = storage.ensure_private_storage()
			self.assertEqual(set(paths), {"root", "datasets", "tiles", "manifests"})
			for path in paths.values():
				self.assertTrue(Path(path).is_dir())
				self.assertEqual(Path(path).stat().st_mode & 0o007, 0, "Closed to other system users")
		self.assertTrue(storage.storage_health_check()["ok"])

	def test_only_listed_ids_have_a_directory(self):
		storage.ensure_private_storage()
		self.assertEqual(storage.dataset_path("nl-2026").name, "nl-2026")
		self.assertEqual(storage.tile_pack_path("pack-1").name, "pack-1")
		for wrong in ("be-2026", "pack-1", "../nl-2026", "NL-2026", "", None, "nl-2026/"):
			with self.subTest(id=wrong), self.assertRaises(storage.StorageError):
				storage.dataset_path(wrong)

	def test_a_path_cannot_leave_the_directory(self):
		for part in ("..", ".", "", "/etc", "a/b", "a/../../b"):
			with self.subTest(part=part), self.assertRaises(storage.StorageError):
				storage.dataset_path("nl-2026", part, create=True)

	def test_symbolic_links_are_refused(self):
		outside = self.private.parent / "outside"
		outside.mkdir()
		datasets = Path(storage.ensure_private_storage()["datasets"])
		(datasets / "nl-2026").symlink_to(outside)
		with self.assertRaises(storage.StorageError):
			storage.dataset_path("nl-2026")
		with self.assertRaises(storage.StorageError):
			storage.dataset_path("nl-2026", "part", create=True)
		self.assertEqual(list(outside.iterdir()), [])

	def test_a_manifest_is_written_and_checked(self):
		self.write_file()
		target = storage.write_manifest(self.manifest(), verify_files=True)
		self.assertEqual(target.name, "dataset-nl-2026.json")
		self.assertEqual(json.loads(target.read_text(encoding="utf-8")), self.manifest())
		self.assertEqual(os.listdir(target.parent), [target.name], "No temporary file is left")

	def test_a_wrong_manifest_does_not_replace_the_old_one(self):
		path = self.write_file()
		target = storage.write_manifest(self.manifest(), verify_files=True)
		path.write_bytes(b"other")
		for wrong in (
			self.manifest(),
			self.manifest(file={"size_bytes": 4}),
			self.manifest(file={"path": "part/missing.bin"}),
			self.manifest(file={"path": "../a.bin"}),
			self.manifest(file={"path": "/etc/passwd"}),
			self.manifest(files=self.manifest()["files"] * 2),
			self.manifest(manifest_version=2),
			self.manifest(kind="photo"),
			self.manifest(license=" "),
			self.manifest(bounds={"west": 4, "south": 53, "east": 5, "north": 52}),
			self.manifest(bounds={"west": 4, "south": 52, "east": 500, "north": 53}),
		):
			with self.subTest(wrong=wrong), self.assertRaises(storage.StorageError):
				storage.write_manifest(wrong, verify_files=True)
		self.assertEqual(json.loads(target.read_text(encoding="utf-8")), self.manifest())
		self.assertEqual(os.listdir(target.parent), [target.name])

	def test_the_health_check_names_what_is_wrong(self):
		manifests = Path(storage.ensure_private_storage()["manifests"])
		(manifests / "dataset-nl-2026.json").write_text("{", encoding="utf-8")
		os.rmdir(Path(storage.ensure_private_storage()["tiles"]))
		result = storage.storage_health_check()
		self.assertFalse(result["ok"])
		self.assertFalse(result["directories"]["tiles"]["exists"])
		self.assertEqual([row["file"] for row in result["manifest_errors"]], ["dataset-nl-2026.json"])


if __name__ == "__main__":
	unittest.main()
