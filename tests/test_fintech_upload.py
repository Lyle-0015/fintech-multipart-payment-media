from src.fintech_upload import PaymentEvent, risk_action


def test_large_payment_is_held_for_review():
    event = PaymentEvent("pay-1", "cus-1", 100_000, "payments/pay-1.mp4")
    assert risk_action(event) == "manual_review"
    small = PaymentEvent("pay-2", "cus-2", 99_999, "payments/pay-2.mp4")
    assert risk_action(small) == "publish"
