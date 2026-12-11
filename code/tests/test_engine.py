import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finance_agent import (ExchangeBook, SafetyVerifier, CashFlow, money, pipe_set,
                           EvidenceAgent, ForecastAgent, PaymentPlannerAgent)

class EngineTests(unittest.TestCase):
    def test_fx_inverse_and_direct(self):
        fx = ExchangeBook([{"rate_date":"2026-01-01","from_currency":"USD","to_currency":"INR","rate":"83.0"}])
        self.assertAlmostEqual(fx.factor(date(2026,1,2), "USD", "INR"), 83.0)
        self.assertAlmostEqual(fx.factor(date(2026,1,2), "INR", "USD"), 1/83.0)

    def test_simulation_rejects_minimum_breach(self):
        safe, _, _ = SafetyVerifier.simulate(1000, 300, date(2026,1,1), date(2026,1,5), [], [(date(2026,1,2), 800)])
        self.assertFalse(safe)

    def test_full_payment_does_not_require_a_payment_option_row(self):
        planner = PaymentPlannerAgent(SafetyVerifier())
        request = {"requested_amount":"300", "allows_partial_payment":"false"}
        profile = {"payment_methods_user_will_consider":"full_payment"}
        options = []
        candidates = planner.candidates(request, profile, options, 1000, 200,
                                        date(2026,1,1), date(2026,1,15), date(2026,3,31),
                                        [], 300, date(2026,1,1))
        chosen = planner.choose(candidates)
        self.assertEqual(chosen["method"], "full_payment")
        self.assertEqual(chosen["payments"], [(date(2026,1,1), 300.0)])

    def test_confirmed_future_income_can_make_later_payment_safe(self):
        flows = [CashFlow(date(2026,1,5), 500, "salary", "credit", "e1", "salary")]
        earliest = SafetyVerifier.earliest_full_date(800, 1000, 300, date(2026,1,1), date(2026,3,31), flows)
        self.assertEqual(earliest, date(2026,1,6))

    def test_format_and_preferences(self):
        self.assertEqual(money(2500.0), "2500")
        self.assertEqual(money(25.6), "25.6")
        self.assertEqual(pipe_set("full_payment|installments"), {"full_payment", "installments"})

    def test_approved_invoice_message_adds_confirmed_future_income(self):
        fx = ExchangeBook([{"rate_date":"2026-01-01","from_currency":"USD","to_currency":"USD","rate":"1"}])
        message = {"message_id":"m1", "user_id":"u1", "request_id":"r1", "related_event_id":"",
                   "sent_at":"2026-01-01", "source_type":"service_provider",
                   "message_text":"Client approved invoice payment of USD 1,200; settlement expected on 2026-01-10."}
        agent = EvidenceAgent(Path('.'), fx, [], {"u1":{"home_currency":"USD"}}, [message], [])
        out = agent.apply_message_updates([], {"user_id":"u1","request_id":"r1","request_date":"2026-01-02"})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["_amount_home"], 1200)
        self.assertEqual(out[0]["_settlement_date"], date(2026,1,10))

    def test_own_account_transfer_pair_is_excluded(self):
        fx = ExchangeBook([])
        events = [
            {"event_id":"d1","user_id":"u1","_direction":"debit","_category":"transfer","_type":"transfer","_amount_raw":500.0,"_amount_home":500.0,"currency":"USD","_settlement_date":date(2026,1,5),"_status":"settled"},
            {"event_id":"c1","user_id":"u1","_direction":"credit","_category":"transfer","_type":"transfer","_amount_raw":500.0,"_amount_home":500.0,"currency":"USD","_settlement_date":date(2026,1,6),"_status":"settled"},
        ]
        msg = {"message_id":"m2","user_id":"u1","request_id":"r1","related_event_id":"","sent_at":"2026-01-02","source_type":"bank",
               "message_text":"This is a transfer between accounts with the same account holder; matching debit and credit rows are recorded."}
        agent = EvidenceAgent(Path('.'), fx, [], {"u1":{"home_currency":"USD"}}, [msg], [])
        agent.apply_message_updates(events, {"user_id":"u1","request_id":"r1","request_date":"2026-01-03"})
        self.assertEqual({e["_status"] for e in events}, {"internal_transfer"})

    def test_monthly_salary_change_updates_recurring_series(self):
        fx = ExchangeBook([])
        events = [
            {"event_id":"s1","user_id":"u1","_direction":"credit","_category":"salary","_type":"salary","_amount_raw":3000,"_amount_home":3000,"currency":"USD","_settlement_date":date(2025,11,1),"_event_date":date(2025,11,1),"_status":"settled","_description_key":"monthly salary","description":"Monthly salary","linked_event_id":""},
            {"event_id":"s2","user_id":"u1","_direction":"credit","_category":"salary","_type":"salary","_amount_raw":3000,"_amount_home":3000,"currency":"USD","_settlement_date":date(2025,12,1),"_event_date":date(2025,12,1),"_status":"settled","_description_key":"monthly salary","description":"Monthly salary","linked_event_id":""},
        ]
        msg = {"message_id":"m3","user_id":"u1","request_id":"r1","related_event_id":"","sent_at":"2026-01-01","source_type":"employer",
               "message_text":"Your monthly pay increased to USD 4,000 effective from 2026-01-15."}
        agent = EvidenceAgent(Path('.'), fx, [], {"u1":{"home_currency":"USD"}}, [msg], [])
        agent.apply_message_updates(events, {"user_id":"u1","request_id":"r1","request_date":"2026-01-02"})
        self.assertEqual(events[0]["_salary_override_home"], 4000)
        flows, _ = ForecastAgent(fx).build({"user_id":"u1","request_date":"2026-01-02"}, {"home_currency":"USD"}, events)
        self.assertTrue(any(f.amount == 4000 for f in flows))

    def test_ended_seasonal_contract_does_not_project_future_salary(self):
        fx = ExchangeBook([])
        events = [
            {"event_id":"s1","user_id":"u1","_direction":"credit","_category":"salary","_type":"salary","_amount_raw":2000,"_amount_home":2000,"currency":"USD","_settlement_date":date(2025,11,1),"_event_date":date(2025,11,1),"_status":"settled","_description_key":"seasonal salary","description":"Seasonal salary","linked_event_id":""},
            {"event_id":"s2","user_id":"u1","_direction":"credit","_category":"salary","_type":"salary","_amount_raw":2000,"_amount_home":2000,"currency":"USD","_settlement_date":date(2025,12,1),"_event_date":date(2025,12,1),"_status":"settled","_description_key":"seasonal salary","description":"Seasonal salary","linked_event_id":""},
            {"event_id":"s3","user_id":"u1","_direction":"credit","_category":"salary","_type":"salary","_amount_raw":2000,"_amount_home":2000,"currency":"USD","_settlement_date":date(2026,1,1),"_event_date":date(2026,1,1),"_status":"scheduled","_description_key":"seasonal salary","description":"Seasonal salary","linked_event_id":""},
        ]
        msg = {"message_id":"m4","user_id":"u1","request_id":"r1","related_event_id":"","sent_at":"2026-01-02","source_type":"employer",
               "message_text":"The seasonal contract ended and there will be no further salary payments."}
        agent = EvidenceAgent(Path('.'), fx, [], {"u1":{"home_currency":"USD"}}, [msg], [])
        agent.apply_message_updates(events, {"user_id":"u1","request_id":"r1","request_date":"2026-01-03"})
        flows, _ = ForecastAgent(fx).build({"user_id":"u1","request_date":"2026-01-03"}, {"home_currency":"USD"}, events)
        self.assertFalse(any(f.direction == "credit" and f.category == "salary" for f in flows))

    def test_rent_increase_applies_from_next_recurring_payment(self):
        fx = ExchangeBook([])
        events = [
            {"event_id":"r1","user_id":"u1","_direction":"debit","_category":"rent","_type":"expense","_amount_raw":1000,"_amount_home":1000,"currency":"USD","_settlement_date":date(2025,10,1),"_event_date":date(2025,10,1),"_status":"settled","_description_key":"monthly rent","description":"Monthly rent","linked_event_id":"","flexibility":"fixed"},
            {"event_id":"r2","user_id":"u1","_direction":"debit","_category":"rent","_type":"expense","_amount_raw":1000,"_amount_home":1000,"currency":"USD","_settlement_date":date(2025,11,1),"_event_date":date(2025,11,1),"_status":"settled","_description_key":"monthly rent","description":"Monthly rent","linked_event_id":"","flexibility":"fixed"},
            {"event_id":"r3","user_id":"u1","_direction":"debit","_category":"rent","_type":"expense","_amount_raw":1000,"_amount_home":1000,"currency":"USD","_settlement_date":date(2025,12,1),"_event_date":date(2025,12,1),"_status":"settled","_description_key":"monthly rent","description":"Monthly rent","linked_event_id":"","flexibility":"fixed"},
        ]
        msg = {"message_id":"m5","user_id":"u1","request_id":"r1","related_event_id":"","sent_at":"2026-01-02","source_type":"service_provider",
               "message_text":"Your monthly rent will increase by 10% from the next monthly payment."}
        agent = EvidenceAgent(Path('.'), fx, [], {"u1":{"home_currency":"USD"}}, [msg], [])
        agent.apply_message_updates(events, {"user_id":"u1","request_id":"r1","request_date":"2026-01-03"})
        flows, _ = ForecastAgent(fx).build({"user_id":"u1","request_date":"2026-01-03"}, {"home_currency":"USD"}, events)
        rent_flows = [f for f in flows if f.category == "rent"]
        self.assertTrue(rent_flows)
        self.assertAlmostEqual(rent_flows[0].amount, -1100)

if __name__ == "__main__":
    unittest.main()
