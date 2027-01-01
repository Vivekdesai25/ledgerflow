"""Integer INR calculations shared by both fixture modes."""


def fee(amount, rate_bps):
    if type(amount) is not int or amount <= 0:
        raise ValueError("capture must be positive integer paise")
    if type(rate_bps) is not int or not 0 <= rate_bps <= 10000:
        raise ValueError("invalid basis points")
    return (amount * rate_bps + 5000) // 10000
