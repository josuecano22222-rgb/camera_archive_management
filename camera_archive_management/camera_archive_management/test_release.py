"""Release consistency checks (stdlib only, run offline and on the bench).

A release bumps `__version__`. These checks make sure the rest of the release travels
with it: the in-desk "What's new" note Frappe shows after an update
(`<app>/change_log/v<major>/v<x>_<y>_<z>.md`, read by `frappe.utils.change_log`), the
`CHANGELOG.md` entry, the README title, and documentation whose relative links all resolve.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
REPO = PACKAGE.parent
VERSION = re.search(
	r'^__version__ = "([^"]+)"', (PACKAGE / "__init__.py").read_text(encoding="utf-8"), re.M
).group(1)

LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _markdown_files() -> list[Path]:
	files = [REPO / "README.md", REPO / "CHANGELOG.md", REPO / "SECURITY.md"]
	files += sorted((REPO / "docs").rglob("*.md"))
	files += sorted((PACKAGE / "docs").rglob("*.md"))
	return [path for path in files if path.exists()]


def _strip_fenced_code(text: str) -> str:
	return re.sub(r"```.*?```", "", text, flags=re.S)


def _github_anchors(path: Path) -> set[str]:
	"""Heading anchors and explicit HTML IDs supported by GitHub Markdown."""
	text = _strip_fenced_code(path.read_text(encoding="utf-8"))
	anchors = set(re.findall(r"""<a\s+[^>]*\bid=["']([^"']+)["']""", text, re.IGNORECASE))
	seen: dict[str, int] = {}
	for line in text.splitlines():
		match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
		if not match:
			continue
		slug = re.sub(r"[^\w\- ]", "", match.group(1).strip().lower()).replace(" ", "-")
		count = seen.get(slug, 0)
		seen[slug] = count + 1
		anchors.add(slug if count == 0 else f"{slug}-{count}")
	return anchors


class ReleaseConsistencyTests(unittest.TestCase):
	def test_version_is_semantic(self):
		self.assertRegex(VERSION, r"^\d+\.\d+\.\d+$")

	def test_desk_change_log_note_exists_for_this_version(self):
		major = VERSION.split(".")[0]
		note = PACKAGE / "change_log" / f"v{major}" / f"v{VERSION.replace('.', '_')}.md"
		self.assertTrue(note.is_file(), f"missing {note.relative_to(REPO)}")
		self.assertTrue(note.read_text(encoding="utf-8").strip())

	def test_changelog_and_readme_name_this_version(self):
		changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
		self.assertIn(f"## [{VERSION}]", changelog)
		title = (REPO / "README.md").read_text(encoding="utf-8").splitlines()[0]
		self.assertIn(VERSION, title)

	def test_relative_markdown_links_resolve(self):
		broken = []
		for path in _markdown_files():
			text = path.read_text(encoding="utf-8")
			# Links inside fenced code blocks are examples, not navigation.
			text = _strip_fenced_code(text)
			for target in LINK.findall(text):
				if re.match(r"^(https?:|mailto:|#)", target):
					continue
				file_part = target.split("#", 1)[0]
				if not (path.parent / file_part).exists():
					broken.append(f"{path.relative_to(REPO)} -> {target}")
		self.assertEqual(broken, [])

	def test_markdown_anchors_resolve(self):
		"""`file.md#section` and `#section` links must name a heading that exists."""
		broken = []
		for path in _markdown_files():
			for target in LINK.findall(_strip_fenced_code(path.read_text(encoding="utf-8"))):
				if re.match(r"^(https?:|mailto:)", target) or "#" not in target:
					continue
				file_part, anchor = target.split("#", 1)
				doc = (path.parent / file_part) if file_part else path
				if doc.suffix != ".md" or not doc.is_file():
					continue
				if anchor not in _github_anchors(doc):
					broken.append(f"{path.relative_to(REPO)} -> {target}")
		self.assertEqual(broken, [])

	def test_onboarding_documentation_url_points_into_this_repository(self):
		onboarding = json.loads(
			(
				PACKAGE
				/ "camera_archive_management"
				/ "module_onboarding"
				/ "camera_archive_management_setup"
				/ "camera_archive_management_setup.json"
			).read_text(encoding="utf-8")
		)
		url = onboarding["documentation_url"]
		marker = "/tree/main/"
		self.assertIn(marker, url)
		self.assertTrue((REPO / url.split(marker, 1)[1]).is_dir(), url)


if __name__ == "__main__":
	unittest.main()
