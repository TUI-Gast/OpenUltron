from scripts.gast_brain.evaluate_adapter import normalize, token_f1


def test_token_f1_is_one_for_same_text() -> None:
    assert token_f1("Plants use light to make food.", "Plants use light to make food.") == 1.0


def test_token_f1_rewards_overlap_and_handles_no_overlap() -> None:
    score = token_f1("Plants use sunlight for food.", "Plants use light to make food.")
    assert 0 < score < 1
    assert token_f1("completely different", "unrelated words") == 0.0


def test_normalization_ignores_punctuation_and_case() -> None:
    assert normalize("Gast, LEARNS!") == ["gast", "learns"]
