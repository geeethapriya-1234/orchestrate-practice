import csv
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finance_agent import run_pipeline


def put_csv(path: Path, headers, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=headers)
        w.writeheader()
        w.writerows(rows)


class PipelineTests(unittest.TestCase):
    def test_small_end_to_end_dataset(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ds = root / 'dataset'
            put_csv(ds/'requests.csv',
                    ['request_id','user_id','request_date','request_type','requested_amount','desired_completion_date','allows_partial_payment','request_text'],
                    [{'request_id':'request_01','user_id':'user_01','request_date':'2026-01-01','request_type':'purchase','requested_amount':'300','desired_completion_date':'2026-01-15','allows_partial_payment':'false','request_text':'Can I buy this?'}])
            put_csv(ds/'financial_profiles.csv',
                    ['user_id','home_currency','current_available_balance','minimum_balance_to_keep','financial_priorities','expense_categories_to_protect','expense_categories_user_is_willing_to_reduce','expense_categories_user_is_willing_to_stop','payment_methods_user_will_consider','max_installment_months'],
                    [{'user_id':'user_01','home_currency':'INR','current_available_balance':'1000','minimum_balance_to_keep':'200','financial_priorities':'savings','expense_categories_to_protect':'rent','expense_categories_user_is_willing_to_reduce':'','expense_categories_user_is_willing_to_stop':'','payment_methods_user_will_consider':'full_payment','max_installment_months':''}])
            put_csv(ds/'financial_events.csv',
                    ['event_id','user_id','event_type','description','category','direction','amount','currency','event_date','settlement_date','status','linked_event_id','flexibility','minimum_allowed_amount'],
                    [{'event_id':'e1','user_id':'user_01','event_type':'expense','description':'Monthly rent','category':'rent','direction':'debit','amount':'100','currency':'INR','event_date':'2025-12-01','settlement_date':'2025-12-01','status':'settled','linked_event_id':'','flexibility':'fixed','minimum_allowed_amount':''},
                     {'event_id':'e2','user_id':'user_01','event_type':'expense','description':'Monthly rent','category':'rent','direction':'debit','amount':'100','currency':'INR','event_date':'2025-12-31','settlement_date':'2025-12-31','status':'settled','linked_event_id':'','flexibility':'fixed','minimum_allowed_amount':''}])
            put_csv(ds/'request_payment_options.csv',
                    ['payment_option_id','request_id','payment_method','payment_amount','number_of_payments','first_payment_date','payment_frequency_days','financing_fee','total_payable_amount'],
                    [{'payment_option_id':'po1','request_id':'request_01','payment_method':'full_payment','payment_amount':'300','number_of_payments':'1','first_payment_date':'2026-01-01','payment_frequency_days':'','financing_fee':'0','total_payable_amount':'300'}])
            put_csv(ds/'messages.csv', ['message_id','user_id','request_id','related_event_id','sent_at','source_type','message_text'], [])
            put_csv(ds/'images.csv', ['image_id','user_id','request_id','related_event_id'], [])
            put_csv(ds/'exchange_rates.csv', ['rate_date','from_currency','to_currency','rate'], [])
            out, errors = run_pipeline(root)
            self.assertEqual(len(out), 1)
            self.assertFalse(errors, errors)
            self.assertTrue((root/'output.csv').exists())
            self.assertTrue((root/'code'/'evaluation'/'usage_report.md').exists())
            self.assertIn('Requests in dataset: **1**', (root/'code'/'evaluation'/'usage_report.md').read_text(encoding='utf-8'))
            self.assertEqual(out[0]['affordability_status'], 'affordable_now')
            self.assertEqual(out[0]['recommended_payment_method'], 'full_payment')

if __name__ == '__main__':
    unittest.main()
