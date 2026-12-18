"""Independent hand-worked solar scheduling expectations."""

from datetime import date
from decimal import Decimal
from unittest import TestCase

from app.decision.schedule import delivery_variance_days, estimated_holding_cost, procurement_dates, schedule_dag
from app.v2_schedule_templates import build_solar_activities, material_stage


class V2ScheduleTests(TestCase):
    def test_jit_dates_match_calendar_day_example(self):
        dates = procurement_dates("2026-06-10", staging=2, lead=20, safety=0,
                                  approval=0, as_of="2026-05-01")
        self.assertEqual(dates["required_on_site"], "2026-06-08")
        self.assertEqual(dates["latest_po_date"], "2026-05-19")

    def test_material_readiness_shifts_successors_and_exposes_target_backward_dates(self):
        network = [
            {"id": "engineering", "duration": 10},
            {"id": "install", "duration": 10, "predecessors": ["engineering"],
             "materials": [{"id": "panel", "lead": 20, "staging": 2,
                            "safety": 3, "approval": 2,
                            "earliest_arrival": "2026-05-25", "value_inr": "365000"}]},
        ]
        result = schedule_dag(network, "2026-05-01", "2026-05-01", "2026-06-01",
                              enforce_material_readiness=True, annual_holding_rate="0.10")
        install = result["activities"][1]
        material = result["material_requirements"][0]
        backward = result["target_backward"][1]
        self.assertEqual((install["early_start"], install["early_finish"]),
                         ("2026-05-28", "2026-06-07"))
        self.assertEqual((backward["latest_start"], backward["latest_finish"],
                          backward["target_float_days"]),
                         ("2026-05-22", "2026-06-01", -6))
        self.assertEqual((material["planned_order_date"], material["planned_delivery_date"],
                          material["material_need_date"]),
                         ("2026-05-01", "2026-05-26", "2026-05-28"))
        self.assertEqual(material["unconstrained_latest_po_date"], "2026-04-14")
        self.assertIn("ORDER_DATE_PAST", [alert["code"] for alert in result["alerts"]])
        self.assertEqual((material["holding_days"], material["estimated_holding_cost_inr"]),
                         (2, "200.00"))
        self.assertIsNone(material["actual_holding_cost_inr"])
        self.assertEqual(result["expected_delay_days"], 6)
        self.assertFalse(result["target_feasible"])
        self.assertIn("panel", next(cause for cause in result["delay_causes"]
                                    if cause["activity_id"] == "install")["material_ids"])

    def test_target_change_preserves_feasible_activity_and_material_dates(self):
        activity = [{"id": "install", "duration": 4,
                     "materials": [{"id": "m", "lead": 10, "staging": 2,
                                    "safety": 1, "approval": 1}]}]
        early = schedule_dag(activity, 0, 0, 30, enforce_material_readiness=True)
        late = schedule_dag(activity, 0, 0, 18, enforce_material_readiness=True)
        self.assertEqual(early["activities"], late["activities"])
        self.assertEqual(early["material_requirements"], late["material_requirements"])
        self.assertEqual(early["completion_date"], 18)
        self.assertEqual(early["available_buffer_days"], 12)
        self.assertEqual(late["available_buffer_days"], 0)

    def test_holding_cost_uses_decimal_and_never_invents_actuals(self):
        result = estimated_holding_cost(36500, Decimal("0.20"), date(2026, 1, 1), date(2026, 1, 6))
        self.assertEqual(result, {"holding_days": 5,
                                  "estimated_holding_cost_inr": "100.00",
                                  "actual_holding_cost_inr": None})
        self.assertEqual(delivery_variance_days("2026-06-08", "2026-06-11"), 3)
        self.assertEqual(delivery_variance_days("2026-06-08", "2026-06-06"), -2)

    def test_released_order_forecast_uses_delivery_event_without_restarting_supplier_lead(self):
        network = [
            {"id": "civil", "duration": 10, "actual_start": 30,
             "completed_on": 40, "remaining_duration": 0},
            {"id": "install", "duration": 20, "remaining_duration": 5,
             "predecessors": ["civil"],
             "materials": [{"id": "module", "lead": 30, "approval": 4,
                            "safety": 3, "staging": 2, "released": True,
                            "released_on": 25, "committed_arrival": 55,
                            "earliest_arrival": 53, "value_inr": "36500"}]},
        ]
        result = schedule_dag(network, 0, 50, 65, enforce_material_readiness=True,
                              annual_holding_rate="0.10")
        self.assertEqual((result["activities"][0]["early_start"],
                          result["activities"][0]["early_finish"]), (30, 40))
        self.assertEqual((result["activities"][1]["early_start"],
                          result["activities"][1]["early_finish"]), (55, 60))
        material = result["material_requirements"][0]
        self.assertEqual((material["planned_order_date"], material["planned_delivery_date"],
                          material["forecast_delivery_date"]), (25, 53, 53))
        self.assertEqual(material["estimated_holding_cost_inr"], "20.00")
        self.assertEqual(result["available_buffer_days"], 5)

    def test_template_assigns_lines_once_and_omits_irrelevant_stages(self):
        selected = [
            {"line_id": "module", "item_id": "EQ001", "group_name": "PV modules",
             "lead_days": 15, "line_total_inr": "1000", "delivery_date": "2026-06-01"},
            {"line_id": "mount", "item_id": "EQ004", "group_name": "Mounting",
             "lead_days": 8, "line_total_inr": "800", "delivery_date": "2026-05-20"},
            {"line_id": "survey", "item_id": "EQ036", "group_name": "Services",
             "lead_days": 2, "line_total_inr": "200", "delivery_date": "2026-05-05"},
        ]
        activities = build_solar_activities(selected, typical_min_days=90, duration_factor="1")
        ids = {row["id"] for row in activities}
        self.assertTrue({"engineering", "civil", "mounting", "modules", "commissioning"} <= ids)
        self.assertFalse({"inverter", "transformer_ac", "monitoring", "earthing"} & ids)
        self.assertEqual([material["id"] for row in activities for material in row["materials"]],
                         ["survey", "mount", "module"])
        self.assertEqual(material_stage({"item_id": "EQ035", "group_name": "Services"}),
                         "electrical_testing")
        large = build_solar_activities(selected, typical_min_days=90, typical_max_days=180,
                                       min_ac_mw="1", max_ac_mw="10", capacity_ac_mw="10")
        small = build_solar_activities(selected, typical_min_days=90, typical_max_days=180,
                                       min_ac_mw="1", max_ac_mw="10", capacity_ac_mw="1")
        self.assertGreater(large[0]["duration"], small[0]["duration"])
