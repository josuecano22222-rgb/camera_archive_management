"""Migrate legacy encrypted Camera secrets into the protected plain-text fields.

This post-model-sync patch runs before the legacy credential merge. It decrypts
Frappe Password values with the site's existing encryption key, preserves the
plain-text value in the restricted Camera columns, and removes the old __Auth
entry only after checking for conflicts. It never changes site_config.encryption_key.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils.password import get_decrypted_password

from camera_archive_management.patches.v1_0.migrate_camera_credentials_to_plaintext import (
	_redact_credential_versions,
)

CREDENTIAL_FIELDS = ("password", "secondary_secret")


def execute() -> None:
	if not frappe.db.table_exists("Camera"):
		return
	missing = [field for field in CREDENTIAL_FIELDS if not frappe.db.has_column("Camera", field)]
	if missing:
		frappe.throw(
			_("Camera credential columns are missing after model sync: {0}.").format(", ".join(missing)),
			frappe.ValidationError,
		)

	auth_rows = (
		frappe.db.sql(
			"SELECT `name`, `fieldname` FROM `__Auth` "
			"WHERE `doctype` = %s AND `fieldname` IN (%s, %s) ORDER BY `name`, `fieldname`",
			("Camera", *CREDENTIAL_FIELDS),
			as_dict=True,
		)
		if frappe.db.table_exists("__Auth")
		else []
	)
	migrated_keys = set()
	recovered = {}
	for row in auth_rows:
		if row.fieldname not in CREDENTIAL_FIELDS:
			continue
		if not frappe.db.exists("Camera", row.name):
			frappe.throw(
				_(
					"Encrypted camera credential for missing Camera {0}; resolve the orphan before migration."
				).format(row.name),
				frappe.ValidationError,
			)
		value = get_decrypted_password("Camera", row.name, row.fieldname, raise_exception=False)
		if not isinstance(value, str) or not value:
			frappe.throw(
				_("Could not decrypt {0} for Camera {1}; the encrypted value was retained.").format(
					row.fieldname, row.name
				),
				frappe.ValidationError,
			)
		current = frappe.db.get_value("Camera", row.name, row.fieldname)
		if current and set(str(current)) != {"*"} and current != value:
			frappe.throw(
				_("Camera {0} has conflicting plain-text and encrypted {1} values; migration stopped.").format(
					row.name, row.fieldname
				),
				frappe.ValidationError,
			)
		frappe.db.set_value("Camera", row.name, row.fieldname, value, update_modified=False)
		recovered[(row.name, row.fieldname)] = value
		migrated_keys.add((row.name, row.fieldname))

	# Password controls write asterisks to the old physical columns. If a
	# placeholder has no matching __Auth row, fail closed: the underlying secret
	# may be missing, and deleting the marker would conceal that data-loss state.
	for fieldname in CREDENTIAL_FIELDS:
		placeholder_rows = frappe.db.sql(
			f"SELECT `name`, `{fieldname}` AS `value` FROM `tabCamera` "
			f"WHERE `{fieldname}` IS NOT NULL AND `{fieldname}` <> ''",
			as_dict=True,
		)
		for row in placeholder_rows:
			value = str(row.value)
			if value and set(value) == {"*"} and (row.name, fieldname) not in migrated_keys:
				frappe.throw(
					_(
						"Camera {0} has a {1} placeholder without a matching encrypted value; migration stopped."
					).format(row.name, fieldname),
					frappe.ValidationError,
				)

	for (camera_name, fieldname), expected in recovered.items():
		if frappe.db.get_value("Camera", camera_name, fieldname) != expected:
			frappe.throw(
				_("Camera {0} {1} verification failed; the encrypted value was retained.").format(
					camera_name, fieldname
				),
				frappe.ValidationError,
			)

	# Scrub legacy Version diffs before discarding any recoverable secret source.
	# If history is malformed, this patch fails with the encrypted rows intact.
	_redact_credential_versions()

	if auth_rows:
		frappe.db.delete("__Auth", {"doctype": "Camera", "fieldname": ["in", list(CREDENTIAL_FIELDS)]})
		frappe.logger("camera_archive_management.credentials").warning(
			"Recovered %s legacy encrypted Camera credential value(s) into restricted plain-text columns.",
			len(auth_rows),
		)
	frappe.clear_cache(doctype="Camera")
