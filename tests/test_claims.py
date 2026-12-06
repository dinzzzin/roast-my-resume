"""'No new claims' check for resume rewrites (final review, 2026-12-05): Mercy stopped
inventing numbers but still added outcomes, scope and roles the original never claimed."""
from app.mercy.claims import new_claims
from app.mercy.validate import validate_bullet


def test_reported_examples_are_caught():
    # added outcome with no revenue in the original
    assert "outcome" in new_claims(
        "Proposed a pricing strategy for each customer stage",
        "Proposed a stage-based pricing strategy targeting revenue growth")
    # "Specialized in" upgraded to a leadership role
    assert new_claims(
        "Specialized in building onboarding materials for new hires",
        "Led creation of onboarding materials for new hires")["leadership"] == ["led"]
    # added reach
    assert new_claims(
        "Ran store-level promotions for a retail chain",
        "Ran nationwide promotions for a retail chain")["scope"] == ["nationwide"]


def test_placeholder_outcomes_count_but_neutral_placeholders_do_not():
    original = "Responsible for social media posting"
    assert "outcome" in new_claims(original, "Created daily social posts, raising engagement by [X%]")
    assert new_claims(original, "Created and scheduled daily social media posts, resulting in "
                                "[result]") == {}


def test_no_false_alarms():
    # leadership the original already claims
    assert new_claims("Managed a 4-person analytics team", "Led a 4-person analytics team") == {}
    # "led to" is cause and effect, not leadership
    assert new_claims("Found the main churn drivers in survey data, which cut churn 5%",
                      "Found survey-based churn drivers, which led to a 5% churn drop") == {}
    # same outcome family as the original ("adopted" -> "adoption")
    assert new_claims("Recommended a carrier scorecard that was adopted in Q3 2024",
                      "Recommended a carrier scorecard, with adoption in Q3 2024") == {}
    # result the original already states
    assert new_claims("Cut fuel spend 8% by rerouting 40 weekly trips",
                      "Cut fuel spend 8% by rerouting 40 trips each week") == {}


def test_validator_sends_new_claims_back_for_a_retry():
    ok, err = validate_bullet("Led creation of onboarding materials for all new hires",
                              "Specialized in building onboarding materials for new hires")
    assert not ok and "added claims the original does not make: leadership (led)" in err
    assert validate_bullet("Built onboarding materials for new hires, resulting in [result]",
                           "Specialized in building onboarding materials for new hires")[0]
