"""Recover any remaining encrypted Camera secrets into restricted Data columns.

The site's existing encryption key is read by Frappe's password helper; this
patch never changes site_config or the key. Plain-text values are preserved when
they match the decrypted value, and conflicts/undecryptable values stop migrate.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils.password import get_decrypted_password

SECRET_FIELDS = ("password", "secondary_secret")
RESTRICTED_CREDENTIAL_FIELDS = {
	"username",
	"password",
	"secondary_secret",
	"credential_label",
	"credentials_active",
	"last_rotated_at",
	"credential_notes",
}


def _redact_credential_versions() -> None:
	if not frappe.db.table_exists("Version"):
		return
	redacted = 0
	start = 0
	batch_size = 500
	while True:
		versions = frappe.db.sql(
			"SELECT `name`, `data` FROM `tabVersion` WHERE `ref_doctype` IN (%s, %s) "
			"ORDER BY `name` LIMIT %s OFFSET %s",
			("Camera", "Camera Credential", batch_size, start),
			as_dict=True,
		)
		if not versions:
			break
		start += len(versions)
		for version in versions:
			if not version.data:
				continue
			try:
				data = frappe.parse_json(version.data)
			except (TypeError, ValueError):
				frappe.throw(
					_(
						"Could not inspect Camera version history {0}; credential migration stopped safely."
					).format(version.name),
					frappe.ValidationError,
				)
			if not isinstance(data, dict):
				frappe.throw(
					_(
						"Camera version history {0} has an unsupported format; credential migration stopped safely."
					).format(version.name),
					frappe.ValidationError,
				)
			changed = data.get("changed")
			if changed is None:
				continue
			if not isinstance(changed, list):
				frappe.throw(
					_(
						"Camera version history {0} has an unsupported change list; migration stopped safely."
					).format(version.name),
					frappe.ValidationError,
				)
			filtered = [
				item
				for item in changed
				if not isinstance(item, (list, tuple))
				or not item
				or item[0] not in RESTRICTED_CREDENTIAL_FIELDS
			]
			if len(filtered) != len(changed):
				data["changed"] = filtered
				frappe.db.set_value(
					"Version",
					version.name,
					"data",
					frappe.as_json(data, indent=None, separators=(",", ":")),
					update_modified=False,
				)
				redacted += 1
	if redacted:
		frappe.logger("camera_archive_management.credentials").info(
			"Redacted restricted Camera credential fields from %s Version history record(s).", redacted
		)


def _remove_auth_rows(auth_rows: list[dict]) -> None:
	"""Delete only the verified source rows, then fail closed if any remain."""
	for row in auth_rows:
		frappe.db.delete(
			"__Auth",
			{"doctype": "Camera", "name": row.name, "fieldname": row.fieldname},
		)
	remaining = (
		frappe.db.sql(
			"SELECT `name`, `fieldname` FROM `__Auth` WHERE `doctype` = %s "
			"AND `fieldname` IN (%s, %s) ORDER BY `name`, `fieldname`",
			("Camera", *SECRET_FIELDS),
			as_dict=True,
		)
		if auth_rows
		else []
	)
	if remaining:
		row = remaining[0]
		frappe.throw(
			_("Could not remove the encrypted Camera {0} value for {1}; the source was retained.").format(
				row.fieldname, row.name
			),
			frappe.ValidationError,
		)


def execute() -> None:
	if not frappe.db.table_exists("Camera"):
		return

	missing = [field for field in SECRET_FIELDS if not frappe.db.has_column("Camera", field)]
	if missing:
		frappe.throw(
			_("Camera credential columns are missing after model sync: {0}.").format(", ".join(missing)),
			frappe.ValidationError,
		)

	auth_rows = (
		frappe.db.sql(
			"SELECT `name`, `fieldname` FROM `__Auth` "
			"WHERE `doctype` = %s AND `fieldname` IN (%s, %s) ORDER BY `name`, `fieldname`",
			("Camera", *SECRET_FIELDS),
			as_dict=True,
		)
		if frappe.db.table_exists("__Auth")
		else []
	)
	for auth_row in auth_rows:
		if not frappe.db.exists("Camera", auth_row.name):
			frappe.throw(
				_("Encrypted Camera {0} value for missing record {1}; migration stopped.").format(
					auth_row.fieldname, auth_row.name
				),
				frappe.ValidationError,
			)

		value = get_decrypted_password("Camera", auth_row.name, auth_row.fieldname, raise_exception=False)
		if not isinstance(value, str) or not value:
			frappe.throw(
				_("Could not decrypt Camera {0} value for {1}; encrypted data was retained.").format(
					auth_row.fieldname, auth_row.name
				),
				frappe.ValidationError,
			)

		current = frappe.db.get_value("Camera", auth_row.name, auth_row.fieldname)
		if current and current != value and set(str(current)) != {"*"}:
			frappe.throw(
				_(
					"Camera {0} has conflicting plain-text and encrypted {1} values; migration stopped."
				).format(auth_row.name, auth_row.fieldname),
				frappe.ValidationError,
			)
		frappe.db.set_value("Camera", auth_row.name, auth_row.fieldname, value, update_modified=False)

	# A Password widget writes asterisks to the SQL column; if its encrypted source
	# is absent, the actual secret is unrecoverable and migration must stop.
	auth_keys = {(row.name, row.fieldname) for row in auth_rows}
	for fieldname in SECRET_FIELDS:
		for row in frappe.db.sql(
			f"SELECT `name`, `{fieldname}` AS `value` FROM `tabCamera` "
			f"WHERE `{fieldname}` IS NOT NULL AND `{fieldname}` <> ''",
			as_dict=True,
		):
			value = str(row.value)
			if value and set(value) == {"*"} and (row.name, fieldname) not in auth_keys:
				frappe.throw(
					_(
						"Camera {0} has an unrecoverable {1} placeholder; encrypted data was not found."
					).format(row.name, fieldname),
					frappe.ValidationError,
				)

	# Verify every value before deleting any encrypted source record. The transaction
	# rolls back all column updates if a decryption, conflict, or verification fails.
	for auth_row in auth_rows:
		value = get_decrypted_password("Camera", auth_row.name, auth_row.fieldname, raise_exception=False)
		stored = frappe.db.get_value("Camera", auth_row.name, auth_row.fieldname)
		if value is None or stored != value:
			frappe.throw(
				_("Camera {0} credential verification failed; encrypted source was retained.").format(
					auth_row.name
				),
				frappe.ValidationError,
			)

	_redact_credential_versions()

	if auth_rows:
		_remove_auth_rows(auth_rows)
		frappe.logger("camera_archive_management.credentials").warning(
			"Recovered %s encrypted Camera secret value(s) into protected plain-text fields.", len(auth_rows)
		)
		frappe.clear_cache(doctype="Camera")
