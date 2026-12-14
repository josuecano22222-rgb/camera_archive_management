"""Move legacy Camera Password values from __Auth into the requested Data columns.

The Camera form now intentionally stores credential values in plain text. This
post-model-sync patch runs before the legacy credential merge so that merged
values cannot be overwritten by stale __Auth entries. It fails closed if an
existing encrypted value cannot be recovered, rather than dropping credentials.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils.password import get_decrypted_password

CREDENTIAL_FIELDS = ("password", "secondary_secret")


def execute() -> None:
	if not frappe.db.table_exists("Camera"):
		return
	missing = [field for field in CREDENTIAL_FIELDS if not frappe.db.has_column("Camera", field)]
	if missing:
		frappe.throw(
			_("Camera text credential columns are missing after model sync: {0}.").format(", ".join(missing)),
			frappe.ValidationError,
		)

	auth_rows = frappe.db.sql(
		"SELECT `name`, `fieldname` FROM `__Auth` "
		"WHERE `doctype` = %s AND `fieldname` IN (%s, %s) ORDER BY `name`, `fieldname`",
		("Camera", *CREDENTIAL_FIELDS),
		as_dict=True,
	)
	migrated_keys = set()
	for row in auth_rows:
		if row.fieldname not in CREDENTIAL_FIELDS:
			continue
		if not frappe.db.exists("Camera", row.name):
			frappe.throw(
				_("Encrypted camera credential for missing Camera {0}; resolve the orphan before migration.").format(
					row.name
				),
				frappe.ValidationError,
			)
		value = get_decrypted_password("Camera", row.name, row.fieldname, raise_exception=False)
		if value is None:
			frappe.throw(
				_("Could not decrypt {0} for Camera {1}; the encrypted value was retained.").format(
					row.fieldname, row.name
				),
				frappe.ValidationError,
			)
		frappe.db.set_value("Camera", row.name, row.fieldname, value, update_modified=False)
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
					_("Camera {0} has a {1} placeholder without a matching encrypted value; migration stopped.").format(
						row.name, fieldname
					),
					frappe.ValidationError,
				)

	if auth_rows:
		frappe.db.delete("__Auth", {"doctype": "Camera", "fieldname": ["in", list(CREDENTIAL_FIELDS)]})
		frappe.logger("camera_archive_management.credentials").warning(
			"Migrated %s Camera credential value(s) from __Auth into plain-text Camera columns.",
			len(auth_rows),
		)
	frappe.clear_cache(doctype="Camera")
