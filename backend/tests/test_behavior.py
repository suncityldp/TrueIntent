from marketbench.behavior import compare, event_label


def test_next_action_baseline_uses_only_previous_action_and_session_resampling():
    train = {f"train-{i}": ["search", "product_link", "purchase"] for i in range(20)}
    test = {f"test-{i}": ["search", "product_link", "purchase"] for i in range(5)}
    report = compare(train, test)
    assert report["train_actions"] == 60
    assert report["test_actions"] == 15
    assert report["first_order_transition"]["log_loss"] < report["historical_frequency"]["log_loss"]
    assert report["transition_minus_frequency_log_loss_gain"] > 0
    assert compare(train, test) == report


def test_filtered_action_label_keeps_purchase_as_click_category():
    assert event_label("click", "purchase") == "purchase"
    assert event_label("input", None) == "input"
    assert event_label("terminate", None) == "terminate"
