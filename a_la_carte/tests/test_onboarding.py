import frappe
from frappe.desk.desktop import Workspace, update_onboarding_step
from frappe.tests import IntegrationTestCase

from a_la_carte.a_la_carte.doctype.a_la_carte_settings.a_la_carte_settings import set_feature_enabled
from a_la_carte.tests.test_a_la_carte import turn_every_feature_on

# No onboarding ERPNext ships outside Stock's dependents has a step into a Stock doctype, so setUp adds one.
STAYING_ONBOARDING = "Selling Onboarding"
STEP_INTO_STOCK = "Example Delivery Note Step"


def is_shown(onboarding: str) -> bool:
	return bool(Workspace({"name": "Selling"}, minimal=True).get_onboarding_doc(onboarding))


def get_steps(onboarding: str) -> list[str]:
	return [row.step for row in frappe.get_doc("Module Onboarding", onboarding).steps]


def is_skipped(step: str) -> bool:
	return bool(frappe.db.get_value("Onboarding Step", step, "is_skipped"))


def skip_as_the_user(steps: list[str]):
	for step in steps:
		update_onboarding_step(step, "is_skipped", 1)


class TestOnboarding(IntegrationTestCase):
	def setUp(self):
		self.enterContext(self.change_settings("System Settings", {"enable_onboarding": 1}))
		turn_every_feature_on()
		frappe.get_doc(
			{
				"doctype": "Onboarding Step",
				"__newname": STEP_INTO_STOCK,
				"title": STEP_INTO_STOCK,
				"action": "Go to Page",
				"path": "desk/delivery-note",
			}
		).insert()
		onboarding = frappe.get_doc("Module Onboarding", STAYING_ONBOARDING)
		onboarding.append("steps", {"step": STEP_INTO_STOCK}).db_insert()

	def tearDown(self):
		"""Onboarding progress is site-wide: a step one test skipped would finish another's onboarding."""
		frappe.db.rollback()
		frappe.clear_cache()

	def test_turning_stock_off_stops_onboarding_leading_to_it_until_it_is_back(self):
		self.assertTrue(is_shown("Stock Onboarding"))

		set_feature_enabled("stock", False)

		self.assertFalse(is_shown("Stock Onboarding"))
		self.assertTrue(is_shown(STAYING_ONBOARDING))
		self.assertTrue(is_skipped(STEP_INTO_STOCK))

		set_feature_enabled("stock", True)

		self.assertTrue(is_shown("Stock Onboarding"))
		self.assertFalse(is_skipped(STEP_INTO_STOCK))

	def test_an_onboarding_finished_while_its_step_was_skipped_reopens_with_the_step(self):
		set_feature_enabled("stock", False)
		others = [step for step in get_steps(STAYING_ONBOARDING) if not is_skipped(step)]
		skip_as_the_user(others)
		self.assertFalse(is_shown(STAYING_ONBOARDING))

		set_feature_enabled("stock", True)

		self.assertTrue(is_shown(STAYING_ONBOARDING))
		self.assertFalse(is_skipped(STEP_INTO_STOCK))
		self.assertTrue(all(is_skipped(step) for step in others))

	def test_a_step_opening_a_hidden_doctype_by_its_route_is_skipped(self):
		step = frappe.get_doc(
			{
				"doctype": "Onboarding Step",
				"__newname": "Example Warehouse Tour",
				"title": "Example Warehouse Tour",
				"action": "Go to Page",
				"path": "desk/warehouse",
			}
		).insert()

		set_feature_enabled("stock", False)

		self.assertTrue(is_skipped(step.name))

	def test_an_onboarding_the_user_finished_stays_finished(self):
		skip_as_the_user(get_steps("Stock Onboarding"))

		set_feature_enabled("stock", False)
		set_feature_enabled("stock", True)

		self.assertFalse(is_shown("Stock Onboarding"))
		self.assertTrue(all(is_skipped(step) for step in get_steps("Stock Onboarding")))
