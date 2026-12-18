from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def rupees_to_paise(amount: int | float | str | Decimal) -> int:
    """Round an INR amount to integer paise using commercial rounding."""
    try:
        value = Decimal(str(amount))
        if not value.is_finite():
            raise ValueError("Amount must be finite.")
        return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except InvalidOperation as error:
        raise ValueError("Invalid INR amount.") from error
