"""Stock allocation. The only code that moves quantities between Stock Batch buckets.

Every move updates the batch, the Inventory aggregate and writes a Stock Movement in the same
transaction. Batch rows are locked (SELECT ... FOR UPDATE) in a fixed order (expiry, name) so
concurrent orders for the same SKU serialise instead of overselling or deadlocking.
"""

from dataclasses import dataclass

import frappe
from frappe import _
from frappe.utils import add_days, cint, today


@dataclass
class Reservation:
	stock_batch: str
	warehouse: str
	qty: int


def _min_expiry() -> str:
	days = cint(frappe.get_cached_doc("Lens Commerce Settings").min_shelf_life_days)
	return add_days(today(), days)


def lock_allocatable_batches(product_variant: str) -> list[dict]:
	"""FEFO-ordered sellable batches for a variant, locked for this transaction."""
	return frappe.db.sql(
		"""
		select b.name, b.warehouse, b.available_qty
		from `tabStock Batch` b
		join `tabWarehouse` w on w.name = b.warehouse
		where b.product_variant = %(variant)s
			and b.available_qty > 0
			and b.status in ('Active', 'Near Expiry')
			and b.expiry_date >= %(min_expiry)s
			and w.is_sellable = 1 and w.is_active = 1
		order by b.expiry_date asc, b.name asc
		for update
		""",
		{"variant": product_variant, "min_expiry": _min_expiry()},
		as_dict=True,
	)


def reserve(
	product_variant: str, qty: int, reference_doctype: str, reference_name: str, reference_row: str
) -> list[Reservation]:
	"""Reserve up to `qty` from own stock (FEFO). Returns what was reserved; may be less than qty."""
	remaining = cint(qty)
	out: list[Reservation] = []
	for batch in lock_allocatable_batches(product_variant):
		if remaining <= 0:
			break
		take = min(remaining, cint(batch.available_qty))
		move(
			batch.name,
			take,
			"Available",
			"Reserved",
			"Reservation",
			reference_doctype,
			reference_name,
			reference_row,
		)
		out.append(Reservation(batch.name, batch.warehouse, take))
		remaining -= take
	return out


def release(reference_doctype: str, reference_name: str, remarks: str | None = None) -> int:
	"""Return all still-reserved stock for a document back to Available. Returns qty released."""
	rows = frappe.db.sql(
		"""
		select stock_batch, reference_row,
			sum(case when movement_type = 'Reservation' then qty else -qty end) as qty
		from `tabStock Movement`
		where reference_doctype = %s and reference_name = %s
			and movement_type in ('Reservation', 'Reservation Release', 'Sale')
		group by stock_batch, reference_row
		order by stock_batch
		""",
		(reference_doctype, reference_name),
		as_dict=True,
	)
	released = 0
	for row in rows:
		if cint(row.qty) > 0:
			move(
				row.stock_batch,
				cint(row.qty),
				"Reserved",
				"Available",
				"Reservation Release",
				reference_doctype,
				reference_name,
				row.reference_row,
				remarks,
			)
			released += cint(row.qty)
	return released


_BUCKET_FIELD = {
	"Available": "available_qty",
	"Reserved": "reserved_qty",
	"Sold": "sold_qty",
	"Expired": "expired_qty",
	"Damaged": "damaged_qty",
	"Returned": "returned_qty",  # customer returns held in quarantine until inspected
}
_INVENTORY_FIELDS = ("available_qty", "reserved_qty", "sold_qty")


def move(
	stock_batch: str,
	qty: int,
	from_bucket: str,
	to_bucket: str,
	movement_type: str,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
	reference_row: str | None = None,
	remarks: str | None = None,
):
	qty = cint(qty)
	batch = frappe.get_doc("Stock Batch", stock_batch, for_update=True)
	src, dst = _BUCKET_FIELD.get(from_bucket), _BUCKET_FIELD.get(to_bucket)
	if src and cint(batch.get(src)) < qty:
		frappe.throw(_("Batch {0} has only {1} {2}").format(stock_batch, batch.get(src), from_bucket.lower()))
	if src:
		batch.set(src, cint(batch.get(src)) - qty)
	if dst:
		batch.set(dst, cint(batch.get(dst)) + qty)
	batch.flags.from_stock_ledger = True
	batch.save(ignore_permissions=True)

	_update_inventory(batch.product_variant, batch.warehouse, src, dst, qty)

	frappe.get_doc(
		{
			"doctype": "Stock Movement",
			"movement_type": movement_type,
			"product_variant": batch.product_variant,
			"stock_batch": batch.name,
			"warehouse": batch.warehouse,
			"qty": qty,
			"from_bucket": from_bucket,
			"to_bucket": to_bucket,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"reference_row": reference_row,
			"remarks": remarks,
		}
	).insert(ignore_permissions=True)


def _update_inventory(variant: str, warehouse: str, src: str | None, dst: str | None, qty: int):
	name = frappe.db.get_value(
		"Inventory", {"product_variant": variant, "warehouse": warehouse}, "name", for_update=True
	)
	if name:
		inv = frappe.get_doc("Inventory", name)
	else:
		inv = frappe.get_doc({"doctype": "Inventory", "product_variant": variant, "warehouse": warehouse})
	for field, delta in ((src, -qty), (dst, qty)):
		if field in _INVENTORY_FIELDS:
			inv.set(field, max(cint(inv.get(field)) + delta, 0))
	inv.last_movement_on = frappe.utils.now_datetime()
	inv.flags.from_stock_ledger = True
	inv.save(ignore_permissions=True)


def supplier_can_fulfil(product_variant: str) -> bool:
	"""An active, licensed supplier lists this variant (or its whole product) as available."""
	return bool(
		frappe.db.sql(
			"""
			select 1 from `tabSupplier Product` sp
			join `tabSupplier` s on s.name = sp.supplier
			join `tabProduct Variant` v on v.name = %s
			where sp.product = v.product
				and (sp.product_variant = v.name or ifnull(sp.product_variant, '') = '')
				and sp.is_active = 1 and sp.availability_status in ('In Stock', 'Limited')
				and s.is_active = 1 and s.license_valid_till >= curdate()
			limit 1
			""",
			product_variant,
		)
	)


def receive(
	product_variant: str,
	qty: int,
	supplier: str,
	warehouse: str,
	batch_no: str,
	manufacturing_date,
	expiry_date,
	unit_cost: float = 0,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
	remarks: str | None = None,
) -> str:
	"""Book received goods into Available stock (Receipt movement). Returns the Stock Batch name.

	The same lot (batch_no, variant, supplier) received again tops up the existing batch, which must be
	in the same warehouse with the same dates.
	"""
	batch_no = (batch_no or "").strip().upper()
	existing = frappe.db.get_value(
		"Stock Batch",
		{"batch_no": batch_no, "product_variant": product_variant, "supplier": supplier},
		["name", "warehouse", "expiry_date", "manufacturing_date"],
		as_dict=True,
		for_update=True,
	)
	if existing:
		if existing.warehouse != warehouse or str(existing.expiry_date) != str(
			frappe.utils.getdate(expiry_date)
		):
			frappe.throw(
				_("Batch {0} already exists in {1} with expiry {2}; check the batch details").format(
					batch_no, existing.warehouse, existing.expiry_date
				)
			)
		doc = frappe.get_doc("Stock Batch", existing.name)
		# received_qty is set-once for users; the ledger raises it with each receipt
		doc.db_set("received_qty", cint(doc.received_qty) + cint(qty), update_modified=False)
		move(
			doc.name,
			qty,
			"External",
			"Available",
			"Receipt",
			reference_doctype,
			reference_name,
			None,
			remarks,
		)
		return doc.name
	batch = frappe.get_doc(
		{
			"doctype": "Stock Batch",
			"batch_no": batch_no,
			"product_variant": product_variant,
			"supplier": supplier,
			"warehouse": warehouse,
			"purchase_order": reference_name if reference_doctype == "Purchase Order" else None,
			"manufacturing_date": manufacturing_date,
			"expiry_date": expiry_date,
			"received_qty": cint(qty),
			"unit_cost": unit_cost,
		}
	).insert(ignore_permissions=True)
	move(
		batch.name, qty, "External", "Available", "Receipt", reference_doctype, reference_name, None, remarks
	)
	return batch.name


def reserve_from_batch(
	stock_batch: str, qty: int, reference_doctype: str, reference_name: str, reference_row: str
) -> None:
	"""Reserve from one specific batch (goods received for a Back-to-Back order line)."""
	move(
		stock_batch,
		qty,
		"Available",
		"Reserved",
		"Reservation",
		reference_doctype,
		reference_name,
		reference_row,
	)


def reserved_rows(reference_doctype: str, reference_name: str) -> list[dict]:
	"""Still-reserved qty per (batch, reference row) for a document."""
	return frappe.db.sql(
		"""
		select stock_batch, reference_row,
			sum(case movement_type when 'Reservation' then qty else -qty end) as qty
		from `tabStock Movement`
		where reference_doctype = %s and reference_name = %s
			and movement_type in ('Reservation', 'Reservation Release', 'Sale')
		group by stock_batch, reference_row
		having qty > 0
		order by stock_batch
		""",
		(reference_doctype, reference_name),
		as_dict=True,
	)


def sell(reference_doctype: str, reference_name: str, reference_row: str | None = None) -> int:
	"""Reserved -> Sold for a delivered document (optionally one row). Returns qty sold."""
	sold = 0
	for row in reserved_rows(reference_doctype, reference_name):
		if reference_row and row.reference_row != reference_row:
			continue
		move(
			row.stock_batch,
			cint(row.qty),
			"Reserved",
			"Sold",
			"Sale",
			reference_doctype,
			reference_name,
			row.reference_row,
		)
		sold += cint(row.qty)
	return sold
