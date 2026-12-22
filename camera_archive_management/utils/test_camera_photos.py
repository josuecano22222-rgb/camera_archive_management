"""Camera photos: identical images, folders, main image and uploads, against real File records."""

from __future__ import annotations

import io
import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from PIL import Image

from camera_archive_management.api import camera_bundle
from camera_archive_management.api import map as map_api
from camera_archive_management.camera_archive_management.report.vehicle_movement_timeline import (
	vehicle_movement_timeline,
)
from camera_archive_management.patches.v1_0 import (
	organize_camera_attachments,
	rename_camera_attachment_folders,
)
from camera_archive_management.tests.factory import (
	allow_only,
	count_queries,
	make_area,
	make_camera,
	make_event,
	make_user,
	make_vehicle,
)
from camera_archive_management.utils import camera_attachments


def picture(shade: int) -> bytes:
	buffer = io.BytesIO()
	Image.new("RGB", (24, 16), (shade % 256, 90, 160)).save(buffer, "PNG")
	return buffer.getvalue()


def upload(doctype: str, name: str, shade: int, file_name: str = "photo.png", is_private: int = 1):
	return frappe.get_doc(
		{
			"doctype": "File",
			"file_name": file_name,
			"content": picture(shade),
			"is_private": is_private,
			"attached_to_doctype": doctype,
			"attached_to_name": name,
		}
	).insert(ignore_permissions=True)


def gallery(*urls: str, main: int = 0) -> str:
	return json.dumps(
		[
			{"url": url, "caption": "", "description": "", "is_primary": index == main, "sort_order": index}
			for index, url in enumerate(urls)
		]
	)


def make_public_photo(camera: str, shade: int):
	"""A photo as versions before 2.2 stored it: public and in Frappe's own folder."""
	file = frappe.get_doc(
		{"doctype": "File", "file_name": "old.png", "content": picture(shade), "is_private": 0}
	).insert(ignore_permissions=True)
	frappe.db.set_value("File", file.name, {"attached_to_doctype": "Camera", "attached_to_name": camera})
	return file


class CameraPhotoTestCase(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")

	def set_photos(self, camera, *urls: str, main: int = 0):
		camera.reload()
		camera.camera_photos_json = gallery(*urls, main=main)
		camera.save(ignore_permissions=True)
		camera.reload()
		return camera

	def map_photos(self, camera: str) -> list[dict]:
		cameras = map_api.map_payload(camera=camera)["cameras"]
		return cameras[0]["photos"]


class TestIdenticalPhotos(CameraPhotoTestCase):
	"""Frappe stores identical content once: every record gets a File row with the same URL."""

	def test_two_cameras_can_use_the_same_photo(self):
		first, second = make_camera(), make_camera()
		first_file, second_file = upload("Camera", first.name, 11), upload("Camera", second.name, 11)
		self.assertEqual(first_file.file_url, second_file.file_url, "Frappe no longer shares the content")
		self.set_photos(first, first_file.file_url)
		self.set_photos(second, second_file.file_url)
		for camera in (first, second):
			photos = self.map_photos(camera.name)
			self.assertEqual([photo["unavailable"] for photo in photos], [False], camera.name)

	def test_the_same_photo_uploaded_twice_to_one_camera(self):
		camera = make_camera()
		first, second = upload("Camera", camera.name, 12), upload("Camera", camera.name, 12)
		self.assertEqual(first.file_url, second.file_url)
		self.set_photos(camera, first.file_url)
		self.assertFalse(self.map_photos(camera.name)[0]["unavailable"])

	def test_deleting_the_photo_of_one_camera_keeps_it_for_the_other(self):
		first, second = make_camera(), make_camera()
		first_file, second_file = upload("Camera", first.name, 13), upload("Camera", second.name, 13)
		self.set_photos(first, first_file.file_url)
		self.set_photos(second, second_file.file_url)
		frappe.delete_doc("File", first_file.name, ignore_permissions=True, force=True)
		first.reload()
		self.assertEqual(json.loads(first.camera_photos_json), [])
		self.assertFalse(self.map_photos(second.name)[0]["unavailable"])

	def test_duplicating_a_camera_with_a_shared_photo(self):
		source, other = make_camera(), make_camera()
		url = upload("Camera", source.name, 14).file_url
		upload("Camera", other.name, 14)
		self.set_photos(source, url)
		copy = frappe.copy_doc(source)
		copy.camera_name = f"{source.camera_name} copy"
		copy.insert(ignore_permissions=True)
		copy.reload()
		self.assertFalse(self.map_photos(copy.name)[0]["unavailable"])
		self.assertTrue(
			frappe.db.exists("File", {"attached_to_doctype": "Camera", "attached_to_name": copy.name})
		)

	def test_a_vehicle_photo_that_is_shared_stays_in_the_timeline(self):
		vehicle, other = make_vehicle(), make_vehicle()
		url = upload("CAM Vehicle", vehicle.name, 15).file_url
		upload("CAM Vehicle", other.name, 15)
		vehicle.vehicle_image = url
		vehicle.save(ignore_permissions=True)
		make_event(make_camera().name, "2026-02-01 12:00:00", vehicle=vehicle.name)
		row = vehicle_movement_timeline.execute({"vehicle": vehicle.name})[1][0]
		self.assertIn(url, row.values())

	def test_a_bundle_that_was_uploaded_twice_can_be_imported(self):
		camera = make_camera()
		self.set_photos(camera, upload("Camera", camera.name, 16).file_url)
		content = camera_bundle.build_camera_bundle(camera.name)
		files = [
			frappe.get_doc(
				{"doctype": "File", "file_name": "bundle.zip", "content": content, "is_private": 1}
			).insert(ignore_permissions=True)
			for _ in range(2)
		]
		self.assertEqual(files[0].file_url, files[1].file_url)
		copy = camera_bundle.import_camera_bundle(files[0].file_url)["camera"]
		self.assertFalse(self.map_photos(copy)[0]["unavailable"])

	def test_a_private_photo_stays_hidden_without_any_readable_row(self):
		first, second = make_camera(), make_camera()
		url = upload("Camera", first.name, 17).file_url
		upload("Camera", second.name, 17)
		frappe.set_user(make_user("Desk User"))
		rows = map_api._load_file_map({url})
		self.assertEqual(len(rows[url]), 2)
		self.assertIsNone(map_api._clean_image_url(url, rows))

	def test_a_photo_that_belongs_to_nobody_is_refused(self):
		camera = make_camera()
		camera.camera_photos_json = gallery("/private/files/no-such-photo.png")
		with self.assertRaises(frappe.ValidationError):
			camera.save(ignore_permissions=True)

	def test_a_public_and_a_private_copy_of_one_photo_become_one_photo(self):
		"""Versions before 2.2 kept public photos, so one image could be there under two URLs."""
		camera = make_camera()
		private = upload("Camera", camera.name, 18)
		public = make_public_photo(camera.name, 18)
		self.assertNotEqual(private.file_url, public.file_url)
		self.set_photos(camera, private.file_url, public.file_url, main=1)
		photos = json.loads(camera.camera_photos_json)
		self.assertEqual([photo["url"] for photo in photos], [private.file_url])
		self.assertTrue(photos[0]["is_primary"])
		camera.save(ignore_permissions=True)


class TestMainImage(CameraPhotoTestCase):
	def test_deleting_another_photo_keeps_the_chosen_main_image(self):
		camera = make_camera()
		files = [upload("Camera", camera.name, 20 + index) for index in range(3)]
		self.set_photos(camera, *[file.file_url for file in files], main=2)
		self.assertEqual(camera.primary_image, files[2].file_url)
		frappe.delete_doc("File", files[1].name, ignore_permissions=True, force=True)
		camera.reload()
		self.assertEqual(camera.primary_image, files[2].file_url)
		photos = json.loads(camera.camera_photos_json)
		self.assertEqual([photo["url"] for photo in photos if photo["is_primary"]], [files[2].file_url])

	def test_deleting_the_main_image_promotes_the_first_photo(self):
		camera = make_camera()
		files = [upload("Camera", camera.name, 30 + index) for index in range(3)]
		self.set_photos(camera, *[file.file_url for file in files], main=2)
		frappe.delete_doc("File", files[2].name, ignore_permissions=True, force=True)
		camera.reload()
		self.assertEqual(camera.primary_image, files[0].file_url)

	def test_deleting_the_last_photo_clears_the_main_image(self):
		camera = make_camera()
		file = upload("Camera", camera.name, 40)
		self.set_photos(camera, file.file_url)
		frappe.delete_doc("File", file.name, ignore_permissions=True, force=True)
		camera.reload()
		self.assertFalse(camera.primary_image)


class TestUploads(CameraPhotoTestCase):
	def test_a_public_upload_becomes_a_private_photo(self):
		"""API clients that leave out ``is_private`` send a public file."""
		camera = make_camera()
		file = upload("Camera", camera.name, 50, is_private=0)
		self.assertEqual(file.is_private, 1)
		self.assertTrue(file.file_url.startswith("/private/files/"))
		self.assertEqual(file.get_content(), picture(50))
		self.set_photos(camera, file.file_url)
		self.assertFalse(self.map_photos(camera.name)[0]["unavailable"])


class TestCameraFolders(CameraPhotoTestCase):
	def folder_of(self, camera: str) -> str | None:
		return frappe.db.get_value(
			"File", {"attached_to_doctype": "Camera", "attached_to_name": camera}, "folder"
		)

	def test_the_folder_name_does_not_reveal_the_address_of_the_camera(self):
		camera = make_camera(ip_address="10.20.30.40", email="gate@example.com")
		upload("Camera", camera.name, 60)
		folder = self.folder_of(camera.name)
		self.assertIn(camera.name, folder)
		self.assertNotIn("10.20.30.40", folder)
		self.assertNotIn("example.com", folder)

	def test_the_folder_stays_when_the_address_changes(self):
		camera = make_camera(ip_address="10.20.30.41")
		upload("Camera", camera.name, 61)
		before = self.folder_of(camera.name)
		camera.reload()
		camera.ip_address = "10.20.30.42"
		camera.save(ignore_permissions=True)
		self.assertEqual(self.folder_of(camera.name), before)

	def test_saving_a_camera_does_not_depend_on_the_number_of_folders(self):
		camera = make_camera()
		upload("Camera", camera.name, 62)

		def save():
			camera.reload()
			camera.save(ignore_permissions=True)

		save()
		few = count_queries(save)
		for index in range(40):
			upload("Camera", make_camera().name, 63 + index)
		many = count_queries(save)
		self.assertLessEqual(many, few + 2, f"{few} queries with one folder, {many} with 41")

	def test_deleting_an_unrelated_file_does_not_visit_the_camera_folders(self):
		def delete_note():
			note = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": "note.txt",
					"content": frappe.generate_hash(),
					"is_private": 1,
				}
			).insert(ignore_permissions=True)
			return count_queries(
				lambda: frappe.delete_doc("File", note.name, ignore_permissions=True, force=True)
			)

		upload("Camera", make_camera().name, 110)
		delete_note()  # Fills the caches, so that both counts below are comparable.
		few = delete_note()
		for index in range(40):
			upload("Camera", make_camera().name, 111 + index)
		many = delete_note()
		self.assertLessEqual(many, few + 2, f"{few} queries with one folder, {many} with 41")

	def test_the_folder_disappears_with_the_last_photo_and_the_camera(self):
		camera = make_camera()
		file = upload("Camera", camera.name, 160)
		folder = self.folder_of(camera.name)
		self.assertTrue(frappe.db.exists("File", folder))
		frappe.delete_doc("File", file.name, ignore_permissions=True, force=True)
		self.assertFalse(frappe.db.exists("File", folder))

		upload("Camera", camera.name, 161)
		folder = self.folder_of(camera.name)
		frappe.delete_doc("Camera", camera.name, ignore_permissions=True, force=True)
		self.assertFalse(frappe.db.exists("File", folder))

	def test_a_new_camera_has_its_folder_before_the_first_photo(self):
		"""Otherwise photos that are uploaded at the same time all create it, and only one succeeds."""
		camera = make_camera()
		folder = camera_attachments.camera_folder_path(camera.name)
		self.assertTrue(frappe.db.exists("File", folder))
		camera.save(ignore_permissions=True)
		make_camera()
		self.assertTrue(frappe.db.exists("File", folder), "Saving a camera must not remove other folders")
		frappe.delete_doc("Camera", camera.name, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("File", folder))

	def test_photos_move_to_the_folder_of_a_renamed_camera(self):
		camera = make_camera()
		file = upload("Camera", camera.name, 150)
		self.set_photos(camera, file.file_url)
		empty = make_camera()
		for old in (camera.name, empty.name):
			new = f"RENAMED-{old}"
			frappe.rename_doc("Camera", old, new, force=True)
			self.assertFalse(frappe.db.exists("File", camera_attachments.camera_folder_path(old)))
		row = frappe.db.get_value("File", file.name, ["folder", "attached_to_name"], as_dict=True)
		self.assertEqual(row.attached_to_name, f"RENAMED-{camera.name}")
		self.assertEqual(row.folder, camera_attachments.camera_folder_path(row.attached_to_name))
		self.assertFalse(self.map_photos(row.attached_to_name)[0]["unavailable"])

	def test_the_folder_of_another_camera_stays(self):
		first, second = make_camera(), make_camera()
		file = upload("Camera", first.name, 162)
		upload("Camera", second.name, 163)
		kept = self.folder_of(second.name)
		frappe.delete_doc("File", file.name, ignore_permissions=True, force=True)
		self.assertTrue(frappe.db.exists("File", kept))


class TestUpgradePatches(CameraPhotoTestCase):
	"""The patches that run once when a site moves from an earlier version."""

	def setUp(self):
		super().setUp()
		frappe.flags.in_patch = True
		self.addCleanup(frappe.flags.pop, "in_patch", None)

	def put_in_old_folder(self, file, identifier: str) -> str:
		label = f"{identifier}--{camera_attachments.camera_folder_label(file.attached_to_name)}"
		folder = camera_attachments._ensure_folder(f"{camera_attachments.ROOT_FOLDER}/{label}")
		frappe.db.set_value("File", file.name, "folder", folder)
		return folder

	def test_folders_lose_the_address_and_keep_their_photos(self):
		cameras = [make_camera(ip_address="10.1.2.3"), make_camera(email="gate--1@example.com")]
		files = [upload("Camera", camera.name, 170 + index) for index, camera in enumerate(cameras)]
		for camera, file in zip(cameras, files, strict=True):
			self.set_photos(camera, file.file_url)
		old = [
			self.put_in_old_folder(files[0], "10.1.2.3"),
			self.put_in_old_folder(files[1], "gate--1@example.com"),
		]
		rename_camera_attachment_folders.execute()
		for camera, file, folder in zip(cameras, files, old, strict=True):
			self.assertFalse(frappe.db.exists("File", folder))
			row = frappe.db.get_value("File", file.name, ["folder", "file_url", "is_private"], as_dict=True)
			self.assertEqual(row.folder, camera_attachments.camera_folder_path(camera.name))
			self.assertEqual((row.file_url, row.is_private), (file.file_url, 1))
			self.assertEqual(frappe.db.get_value("File", row.folder, ["is_folder", "folder"])[0], 1)
			self.assertFalse(self.map_photos(camera.name)[0]["unavailable"])
		names = frappe.get_all("File", {"is_folder": 1}, pluck="name", limit=0)
		self.assertFalse([name for name in names if "10.1.2.3" in name or "example.com" in name])

	def test_the_folder_patch_can_run_again(self):
		camera = make_camera(ip_address="10.1.2.4")
		self.put_in_old_folder(upload("Camera", camera.name, 172), "10.1.2.4")
		rename_camera_attachment_folders.execute()
		rows = frappe.get_all("File", fields=["name", "folder", "file_name"], order_by="name", limit=0)
		self.assertEqual(camera_attachments.rename_camera_folders(), 0)
		self.assertEqual(
			frappe.get_all("File", fields=["name", "folder", "file_name"], order_by="name", limit=0), rows
		)

	def test_a_camera_that_already_has_its_new_folder(self):
		camera = make_camera(ip_address="10.1.2.5")
		first, second = upload("Camera", camera.name, 173), upload("Camera", camera.name, 174)
		old = self.put_in_old_folder(first, "10.1.2.5")
		rename_camera_attachment_folders.execute()
		self.assertFalse(frappe.db.exists("File", old))
		for file in (first, second):
			self.assertEqual(
				frappe.db.get_value("File", file.name, "folder"),
				camera_attachments.camera_folder_path(camera.name),
			)

	def test_empty_folders_go_and_other_files_stay(self):
		camera = make_camera()
		root = camera_attachments.ROOT_FOLDER
		label = camera_attachments.camera_folder_label(camera.name)
		empty = camera_attachments._ensure_folder(f"{root}/10.1.2.6--{label}")
		used = camera_attachments._ensure_folder(f"{root}/10.1.2.7--{label}")
		note = frappe.get_doc(
			{"doctype": "File", "file_name": "note.txt", "content": frappe.generate_hash(), "folder": used}
		).insert(ignore_permissions=True)
		rename_camera_attachment_folders.execute()
		self.assertFalse(frappe.db.exists("File", empty))
		self.assertEqual(
			frappe.db.get_value("File", note.name, "folder"),
			camera_attachments.camera_folder_path(camera.name),
		)
		self.assertTrue(frappe.db.exists("File", camera_attachments.camera_folder_path(camera.name)))

	def test_a_photo_without_file_does_not_stop_the_upgrade(self):
		"""Before 2.2 the gallery kept its reference when a user deleted the File of a photo."""
		broken, healthy = make_camera(), make_camera()
		lost, public = upload("Camera", broken.name, 175), make_public_photo(healthy.name, 176)
		frappe.db.set_value("Camera", broken.name, "camera_photos_json", gallery(lost.file_url))
		frappe.db.set_value("Camera", healthy.name, "camera_photos_json", gallery(public.file_url))
		frappe.db.delete("File", {"name": lost.name})

		organize_camera_attachments.execute()

		self.assertEqual(
			json.loads(frappe.db.get_value("Camera", broken.name, "camera_photos_json"))[0]["url"],
			lost.file_url,
		)
		self.assertTrue(self.map_photos(broken.name)[0]["unavailable"])
		self.assertTrue(
			frappe.db.exists("Error Log", {"reference_doctype": "Camera", "reference_name": broken.name})
		)
		photo = self.map_photos(healthy.name)[0]
		self.assertFalse(photo["unavailable"])
		self.assertTrue(photo["url"].startswith("/private/files/"))

	def test_outside_an_upgrade_a_photo_without_file_is_still_an_error(self):
		frappe.flags.in_patch = False
		camera = make_camera()
		frappe.db.set_value("Camera", camera.name, "camera_photos_json", gallery("/private/files/gone.png"))
		camera.reload()
		with self.assertRaises(frappe.ValidationError):
			camera_attachments.sync_camera_attachments(camera)


class TestPhotosOnTheMap(CameraPhotoTestCase):
	"""People other than the Administrator need a permission check for each private photo."""

	def add_photos(self, camera: str, count: int, first_shade: int) -> None:
		urls = [upload("Camera", camera, first_shade + number).file_url for number in range(count)]
		frappe.db.set_value("Camera", camera, "camera_photos_json", gallery(*urls))

	def test_more_photos_do_not_need_more_queries(self):
		few, many = make_camera().name, make_camera().name
		for camera, count, shade in ((few, 1, 180), (many, 12, 190)):
			self.add_photos(camera, count, shade)
			for number in range(count):
				vehicle = make_vehicle()
				vehicle.vehicle_image = upload("CAM Vehicle", vehicle.name, shade + 30 + number).file_url
				vehicle.save(ignore_permissions=True)
				make_event(camera, "2026-02-01 12:00:00", vehicle=vehicle.name)
		frappe.set_user(make_user("CAM Viewer"))

		def pictures(payload: dict) -> int:
			photos = [photo["url"] for camera in payload["cameras"] for photo in camera["photos"]]
			return len(
				[url for url in photos + [row["vehicle_image"] for row in payload["movements"]] if url]
			)

		views = {
			"map": lambda camera: map_api.map_payload(camera=camera),
			"list map": lambda camera: map_api.get_custom_map_coords("Camera", filters={"name": camera}),
			"timeline": lambda camera: vehicle_movement_timeline.execute({"camera": camera}),
		}
		self.assertEqual((pictures(views["map"](few)), pictures(views["map"](many))), (2, 24))
		for name, view in views.items():
			with self.subTest(view=name):
				view(few)
				needed = count_queries(lambda view=view: view(few))
				self.assertLessEqual(count_queries(lambda view=view: view(many)), needed + 1)

	def test_a_photo_that_belongs_to_a_camera_out_of_reach_stays_hidden(self):
		mine, other = make_camera(area=make_area()), make_camera(area=make_area())
		own_photo, other_photo = upload("Camera", mine.name, 250), upload("Camera", other.name, 251)
		urls = (own_photo.file_url, other_photo.file_url)
		frappe.db.set_value("Camera", mine.name, "camera_photos_json", gallery(*urls))
		user = make_user("CAM Viewer")
		allow_only(user, "Camera Area", mine.area)
		frappe.set_user(user)
		photos = map_api.map_payload(camera=mine.name)["cameras"][0]["photos"]
		self.assertEqual([photo["url"] for photo in photos], [own_photo.file_url, None])
