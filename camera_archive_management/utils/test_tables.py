from __future__ import annotations

import unittest
from datetime import datetime

from camera_archive_management.geo import movement
from camera_archive_management.utils import tables


class TestTables(unittest.TestCase):
	def test_reads_what_spreadsheets_write(self):
		header, rows = tables.read_table('\ufeffName;Note\r\n"Gate; 1";"two\nlines"\r\n;\r\nGate 2;x\r\n')
		self.assertEqual(header, ["Name", "Note"])
		self.assertEqual(rows[0][1], {"Name": "Gate; 1", "Note": "two\nlines"})
		self.assertEqual(len(rows), 2)

	def test_refuses_files_it_cannot_read_safely(self):
		for text in ("", "Name\n", "a,A\n1,2\n", "a\n" + "x\n" * (tables.MAX_ROWS + 1)):
			with self.subTest(text[:10]), self.assertRaises(ValueError):
				tables.read_table(text)

	def test_a_text_never_becomes_a_formula_and_survives_the_round_trip(self):
		cells = ["=1+1", "@x", "-70.1", "+3", "plain", "-cmd"]
		content = tables.write_table(["a", "b", "c", "d", "e", "f"], [cells]).decode("utf-8")
		self.assertIn("'=1+1", content)
		self.assertIn(",-70.1,", content)
		self.assertIn("'-cmd", content)
		self.assertEqual(list(tables.read_table(content)[1][0][1].values()), cells)

	def test_the_order_of_day_and_month_is_never_guessed(self):
		self.assertEqual(tables.read_datetime("2026-02-03T04:05:06"), datetime(2026, 2, 3, 4, 5, 6))
		self.assertEqual(tables.read_datetime("03/02/2026 4:05 PM", "DMY"), datetime(2026, 2, 3, 16, 5))
		self.assertEqual(tables.read_datetime("03/02/2026", "MDY"), datetime(2026, 3, 2))
		self.assertEqual(tables.read_datetime("٢٠٢٦-٠٢-٠٣"), datetime(2026, 2, 3))
		for text in ("03/02/2026", "2026-02-30", "2026-02-03 25:00", "yesterday", "3/2/26"):
			with self.subTest(text), self.assertRaises(ValueError):
				tables.read_datetime(text)

	def test_columns_are_matched_by_name_and_only_once(self):
		fields = {"lat": ["Latitude"], "name": ["Camera Name"]}
		self.assertEqual(
			tables.suggest_mapping(["LATITUDE", "lat", "camera_name", "x"], fields),
			{"LATITUDE": "lat", "camera_name": "name"},
		)


class TestMovement(unittest.TestCase):
	origin = (31.95, 35.91)

	def score(self, **values):
		options = {"kind": "vehicle", "radius": 2000, **values.pop("options", {})}
		return movement.score_candidate(self.origin, {"lat": 31.955, "lon": 35.91, **values}, **options)

	def test_direction_view_link_and_time_each_change_the_score(self):
		plain = self.score()
		self.assertGreater(
			self.score(options={"direction": 0})["score"], self.score(options={"direction": 180})["score"]
		)
		# The camera lies to the north, so one that looks south sees what comes from the south.
		self.assertGreater(
			self.score(shape="Wedge", bearing=180)["score"], self.score(shape="Wedge", bearing=0)["score"]
		)
		self.assertGreater(self.score(linked=True)["score"], plain["score"])
		self.assertGreater(
			self.score(options={"gap_seconds": 60})["score"], self.score(options={"gap_seconds": 5})["score"]
		)

	def test_the_score_is_the_sum_of_its_reasons_and_at_most_100(self):
		best = movement.score_candidate(
			self.origin,
			{"lat": 31.95, "lon": 35.91, "shape": "Wedge", "bearing": 0, "linked": True},
			kind="person",
			radius=500,
			direction=0,
			gap_seconds=0,
		)
		self.assertAlmostEqual(best["score"], sum(r["points"] for r in best["reasons"]), places=1)
		self.assertLessEqual(best["score"], 100)
		self.assertIsNone(self.score(options={"radius": 100}))

	def test_heading_skips_repeated_places(self):
		self.assertIsNone(movement.heading([self.origin]))
		self.assertAlmostEqual(movement.heading([(31.94, 35.91), self.origin, self.origin]), 0, delta=0.1)
