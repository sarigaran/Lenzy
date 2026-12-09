from frappe.model.document import Document

from lens_commerce.utils.common import set_slug


class Brand(Document):
	def validate(self):
		set_slug(self, "brand_name")
