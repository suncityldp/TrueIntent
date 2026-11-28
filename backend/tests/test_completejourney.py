import pandas as pd

from marketbench.completejourney import prepare


def test_coupon_outcome_uses_positive_sale_in_campaign_window_and_prior_history():
    tables = {
        "campaign_descriptions.rda": pd.DataFrame({
            "campaign_id": [1], "campaign_type": ["Type B"],
            "start_date": ["2017-04-01"], "end_date": ["2017-04-03"],
        }),
        "campaigns.rda": pd.DataFrame({"campaign_id": [1, 1], "household_id": [10, 11]}),
        "coupons.rda": pd.DataFrame({"campaign_id": [1], "product_id": [100]}),
        "transactions.rds": pd.DataFrame({
            "household_id": [10, 10, 10, 10, 10, 10],
            "product_id": [100, 100, 100, 100, 100, 999],
            "basket_id": [1, 2, 3, 4, 5, 6],
            "quantity": [1, 1, 0, 1, 1, 1],
            "sales_value": [2, 3, 0, 0, 5, 1],
            "transaction_timestamp": [
                "2017-03-31", "2017-04-01", "2017-04-02", "2017-04-03",
                "2017-04-04", "2017-04-05",
            ],
        }),
    }
    examples, quality = prepare(tables)
    by_household = examples.set_index("household_id")
    assert by_household.loc["10", "label"] == 1
    assert by_household.loc["11", "label"] == 0
    assert by_household.loc["10", "prior_target_spend_90d"] == 2
    assert by_household.loc["10", "prior_target_baskets_90d"] == 1
    assert quality["zero_quantity_rows_excluded"] == 1
    assert quality["zero_sales_positive_quantity_rows_excluded"] == 1
