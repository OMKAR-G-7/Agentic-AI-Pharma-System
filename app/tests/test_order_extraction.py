from app.services.order_extraction_service import (
    extract_explicit_order,
    extract_simple_medicine_order,
    is_multi_item_request
)


def run_tests():

    request = (
        "I want two DEMO Paracetamol, "
        "500 mg tablets and one DEMO "
        "prescription medicine, 250 mg tablet."
    )

    result = extract_explicit_order(request)

    assert result is not None
    assert not result.needs_clarification
    assert len(result.items) == 2

    first, second = result.items

    assert first.medicine.casefold() == (
        "demo paracetamol"
    )

    assert first.quantity == 2
    assert first.dosage == "500 mg"

    assert second.medicine.casefold() == (
        "demo prescription medicine"
    )

    assert second.quantity == 1
    assert second.dosage == "250 mg"

    print("PASS: Original failed voice request")

    # Repeated extraction must remain consistent.

    for _ in range(20):

        repeated = extract_explicit_order(request)

        assert repeated.model_dump() == (
            result.model_dump()
        )

    print("PASS: Consistent repeated extraction")

    # Single medicine extraction.

    result = extract_explicit_order(
        "I need two DEMO Paracetamol 500 mg tablets."
    )

    assert result is not None
    assert len(result.items) == 1
    assert result.items[0].quantity == 2

    print("PASS: Single medicine extraction")

    # Compact strength format.

    result = extract_explicit_order(
        "Add 3 DEMO Paracetamol 500mg tablets"
    )

    assert result.items[0].quantity == 3
    assert result.items[0].dosage == "500 mg"

    print("PASS: Numeric quantity and compact strength")

    # Whisper can join the final letter of a multi-word medicine to the strength.
    for transcript in (
        "I need two vitamin C500mg tablets.",
        "I need two Vitamin C 500 mg tablets.",
    ):
        result = extract_simple_medicine_order(transcript)
        item, = result.items
        assert (item.medicine.casefold(), item.quantity, item.dosage, item.unit) == (
            "vitamin c", 2, "500 mg", "tablets"
        )
    assert extract_simple_medicine_order("I need two vitamin C tablets") is None
    brand = extract_simple_medicine_order("I need two Dolo650mg tablets")
    assert brand.items[0].medicine == "Dolo 650" and brand.items[0].dosage is None
    print("PASS: Compact multi-word voice strength parsed and Dolo brand preserved")

    # Repeated medicine requests.

    result = extract_explicit_order(
        "I want one DEMO Paracetamol 500 mg tablet "
        "and two DEMO Paracetamol 500 mg tablets"
    )

    assert len(result.items) == 2

    assert sum(
        item.quantity for item in result.items
    ) == 3

    print("PASS: Explicit repeated medicine preserved")

    # Comma-separated medicine requests.

    result = extract_explicit_order(
        "I want 2 DEMO Paracetamol 500 mg tablets, "
        "1 DEMO Prescription Medicine 250 mg tablet"
    )

    assert len(result.items) == 2
    assert result.items[0].quantity == 2
    assert result.items[1].quantity == 1

    print("PASS: Comma-separated medicines")

    # Missing strength must preserve medicine context.

    result = extract_explicit_order(
        "I need two DEMO Paracetamol tablets"
    )

    assert result is not None
    assert not result.needs_clarification
    assert len(result.items) == 1

    assert result.items[0].medicine.casefold() == (
        "demo paracetamol"
    )

    assert result.items[0].quantity == 2
    assert result.items[0].dosage is None
    assert result.items[0].unit == "tablets"

    print("PASS: Missing strength context retained")

    # Missing quantity must preserve medicine context.

    result = extract_explicit_order(
        "I need DEMO Paracetamol 500 mg tablets"
    )

    assert result is not None
    assert not result.needs_clarification
    assert len(result.items) == 1

    assert result.items[0].medicine.casefold() == (
        "demo paracetamol"
    )

    assert result.items[0].quantity is None
    assert result.items[0].dosage == "500 mg"
    assert result.items[0].unit == "tablets"

    print("PASS: Missing quantity context retained")

    # Test the actual browser failure.

    result = extract_explicit_order(
        "Add 2 DEMO Testamine tablets"
    )

    assert result is not None
    assert not result.needs_clarification
    assert len(result.items) == 1

    assert result.items[0].medicine.casefold() == (
        "demo testamine"
    )

    assert result.items[0].quantity == 2
    assert result.items[0].dosage is None
    assert result.items[0].unit == "tablets"

    print("PASS: Incomplete Testamine request retained")

    # Invalid quantity.

    result = extract_explicit_order(
        "I need zero DEMO Paracetamol 500 mg tablets"
    )

    assert result is not None
    assert result.needs_clarification

    print("PASS: Invalid quantity rejected")

    # Incomplete multi-item requests must remain blocked.

    result = extract_explicit_order(
        "I want two DEMO Paracetamol 500 mg tablets "
        "and DEMO Prescription Medicine"
    )

    assert result is not None
    assert result.needs_clarification
    assert not result.items

    print("PASS: Incomplete multi-item order blocked")

    # Multiple medicines with missing strengths.

    result = extract_explicit_order(
        "I need two DEMO Paracetamol tablets "
        "and one DEMO Testamine tablet"
    )

    assert result is not None
    assert result.needs_clarification
    assert not result.items

    print("PASS: Incomplete multi-medicine strengths blocked")

    # Negated requests must not use the fast path.

    assert extract_explicit_order(
        "I don't want two DEMO Paracetamol "
        "500 mg tablets"
    ) is None

    print("PASS: Negated request excluded from fast path")

    # Medical questions must not become purchase requests.

    assert extract_explicit_order(
        "Should I take two DEMO Paracetamol "
        "500 mg tablets?"
    ) is None

    print("PASS: Medical question excluded from fast path")

    assert extract_explicit_order(
        "I need two DEMO Paracetamol "
        "500 mg tablets for fever"
    ) is None

    print("PASS: Medical context excluded from fast path")

    # Alternative requests require clarification.

    assert extract_explicit_order(
        "I want two DEMO Paracetamol "
        "500 mg tablets or one other medicine"
    ) is None

    print("PASS: Alternative request excluded from fast path")

    # Non-DEMO medicine requests use the existing workflow.

    assert extract_explicit_order(
        "I want two Crocin tablets"
    ) is None

    print("PASS: Non-DEMO request uses existing workflow")

    # Multi-item detection.

    assert is_multi_item_request(
        "I need two Crocin and one Cetirizine"
    )

    assert is_multi_item_request(
        "I need two Crocin plus one Cetirizine"
    )

    assert not is_multi_item_request(
        "I need two DEMO Paracetamol, 500 mg tablets"
    )

    assert not is_multi_item_request(
        "Add 2 DEMO Testamine tablets"
    )

    print("PASS: Multi-item request detection")

    # Requested strength must never be substituted.

    result = extract_explicit_order(
        "I want two DEMO Paracetamol 100 mg tablets"
    )

    assert result.items[0].dosage == "100 mg"

    print("PASS: Requested strength preserved without substitution")

    print("\nALL ORDER EXTRACTION TESTS PASSED")


if __name__ == "__main__":

    run_tests()
