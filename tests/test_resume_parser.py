"""Resume parser tests. Each builds a small synthetic PDF with reportlab, so no real
(personal) resume is ever committed to the repo."""
import io

from reportlab.pdfgen import canvas

from app.analyzers.resume_parser import (analyze_bullets, analyze_resume, check_bullet,
                                         extract_lines, lines_to_bullets)


def make_pdf(rows: list[tuple[float, str]], right: list[tuple[float, str]] | None = None) -> bytes:
    """rows: (x, text) drawn top to bottom. right: optional second column at x=330."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(612, 792))
    c.setFont("Helvetica", 10)
    for i, (x, text) in enumerate(rows):
        c.drawString(x, 740 - 14 * i, text)
    for i, (x, text) in enumerate(right or []):
        c.drawString(330 + x, 740 - 14 * i, text)
    c.save()
    return buf.getvalue()


def bullets_of(pdf: bytes):
    return lines_to_bullets(extract_lines(pdf))


def test_wrapped_line_starting_with_capital_is_kept():
    pdf = make_pdf([
        (40, "EXPERIENCE"),
        (40, "Acme Corp - Data Analyst            New York, NY | 06/2024 - Present"),
        (45, "• Automated weekly KPI reporting for the growth team using Python and"),
        (55, "SQL, cutting manual work by 10 hours a week"),
        (45, "• Led a pricing test across 3 markets that raised conversion 4%"),
    ])
    bullets, _ = bullets_of(pdf)
    assert len(bullets) == 2
    assert bullets[0].text.endswith("10 hours a week") and bullets[0].lines == 2


def test_entry_header_is_not_merged_into_previous_bullet():
    pdf = make_pdf([
        (40, "EXPERIENCE"),
        (40, "Acme Corp - Analyst                  May 2023 - Aug 2023"),
        (45, "• Built a churn dashboard used by 12 account managers every week"),
        (40, "Beta Inc - Intern                    Jun 2022 - Aug 2022"),
        (45, "• Cleaned 40K CRM records and fixed duplicate customer IDs"),
    ])
    bullets, _ = bullets_of(pdf)
    assert [b.text[:7] for b in bullets] == ["Built a", "Cleaned"]


def test_education_and_skills_bullets_are_not_checked():
    pdf = make_pdf([
        (40, "EDUCATION"),
        (45, "• Responsible for things in various student clubs"),
        (40, "EXPERIENCE"),
        (45, "• Helped the team with various tasks and things"),
        (40, "SKILLS"),
        (45, "• Python, SQL, Tableau, Excel"),
    ])
    result = analyze_resume(pdf)
    assert result.summary["bullets_found"] == 3
    assert result.summary["bullets_checked"] == 1
    assert len(result.findings) == 1 and "experience" in result.findings[0].location


def test_resume_without_bullet_symbols():
    pdf = make_pdf([
        (40, "Work Experience"),
        (40, "Acme Corp, Analyst                   2023 - 2024"),
        (40, "Helped the marketing team with various reports and analysis."),
        (40, "Built a forecasting model that cut stockouts 18% across 40 stores."),
        (40, "Education"),
        (40, "State University, BA Economics       2019 - 2023"),
    ])
    result = analyze_resume(pdf)
    assert result.summary["bullets_found"] == 2
    assert result.findings[0].snippet.startswith("Helped")
    assert "weak_verb" in result.findings[0].metric


def test_two_column_layout_reads_each_column_in_order():
    left = [(40, "EXPERIENCE")] + [
        (45, f"• Shipped feature {i} that lifted weekly retention by {i}% for users") for i in range(1, 9)]
    right = [(0, "SKILLS")] + [(5, f"• Tool number {i} plus extras") for i in range(1, 9)]
    pdf = make_pdf(left, right)
    bullets, sections = bullets_of(pdf)
    experience = [b for b in bullets if b.section == "experience"]
    assert len(experience) == 8
    assert all("Tool" not in b.text for b in experience)  # columns were not interleaved
    assert {"experience", "skills"} <= sections


def test_two_printed_lines_is_fine_three_is_too_long():
    assert not [i for i in check_bullet("Built x " * 15, lines=2) if i[0] == "too_long"]
    assert [i for i in check_bullet("Built x " * 15, lines=3) if i[0] == "too_long"]


def test_semicolon_rules():
    metrics = {i[0] for i in check_bullet(
        "Analyzed retention for 3 cohorts of users; Presented results to the leadership team", 2)}
    assert {"crammed", "mechanics"} <= metrics


def test_repeated_opener_becomes_one_finding():
    bullets = [f"Built dashboard number {i} for the sales team in 2024" for i in range(4)]
    result = analyze_bullets(bullets)
    repeated = [f for f in result.findings if f.metric == "repeated_opener"]
    assert len(repeated) == 1 and repeated[0].value == 4


def test_findings_are_varied_not_eight_of_the_same():
    bullets = [f"Drove outcome {i} " + "with extra words " * 14 for i in range(10)]
    bullets += ["Helped with things", "Responsible for various stuff in the office"]
    result = analyze_bullets(bullets, max_findings=5)
    leads = [f.metric.split("+")[0] for f in result.findings]
    assert "weak_verb" in leads
    assert leads.count("too_long") <= 3


def test_value_is_the_measurement_not_the_issue_count():
    text = "Led " + "a long bullet about growth " * 9 + "in 2024"
    f = analyze_bullets([text]).findings[0]
    assert f.metric == "too_long" and f.value == len(text.split())


def test_wrapped_line_containing_a_year_stays_in_the_bullet():
    """Found by the resume eval: 'adopted in Q3 2024' on a wrapped line was mistaken
    for a company/date header, cutting the bullet short."""
    pdf = make_pdf([
        (40, "EXPERIENCE"),
        (40, "Atlas Logistics - Analyst                Dallas, TX | 01/2024 - 12/2024"),
        (45, "• Analyzed shipment delays across 12 warehouses and built a weekly dashboard"),
        (55, "for the operations team, then recommended a carrier scorecard that was"),
        (55, "adopted by leadership in Q3 2024"),
        (45, "• Cut fuel spend 8% by rerouting 40 weekly trips"),
    ])
    bullets, _ = bullets_of(pdf)
    assert len(bullets) == 2 and bullets[0].lines == 3
    assert bullets[0].text.endswith("Q3 2024")


# --- Reported bugs (final review, 2026-12-05) --------------------------------------

def test_title_and_location_header_without_date_is_not_merged():
    """Repro: a job header with title and location but no date was glued onto the bullet."""
    pdf = make_pdf([
        (40, "EXPERIENCE"),
        (40, "Acme Corp                              Seoul, Korea | 2023 - 2024"),
        (45, "• Proposed a pricing strategy to optimize revenue at each stage"),
        (40, "Product Manager    Seoul, Korea"),
        (45, "• Led weekly roadmap reviews with 4 engineering teams"),
    ])
    bullets, _ = bullets_of(pdf)
    assert [b.text for b in bullets] == [
        "Proposed a pricing strategy to optimize revenue at each stage",
        "Led weekly roadmap reviews with 4 engineering teams",
    ]


def test_title_header_without_location_or_date_is_not_merged():
    pdf = make_pdf([
        (40, "EXPERIENCE"),
        (45, "• Proposed a pricing strategy to optimize revenue at each stage"),
        (40, "Senior Product Manager"),
        (45, "• Led weekly roadmap reviews with 4 engineering teams"),
    ])
    assert len(bullets_of(pdf)[0]) == 2


def test_capitalized_wrap_after_dangling_word_is_still_a_continuation():
    """The header rule must not eat a real wrapped line like 'SQL, Python and Tableau'."""
    pdf = make_pdf([
        (40, "EXPERIENCE"),
        (45, "• Automated weekly KPI reporting for the growth team using"),
        (45, "SQL, Python And Tableau Dashboards"),
        (45, "• Cut fuel spend 8% by rerouting 40 weekly trips"),
    ])
    bullets, _ = bullets_of(pdf)
    assert len(bullets) == 2 and bullets[0].text.endswith("Tableau Dashboards")


import pytest  # noqa: E402


@pytest.mark.parametrize("opener", ['"Excel"', "“Excel”", "'Excel'", "(Excel)", "[Excel]"])
@pytest.mark.parametrize("indent", [55, 45])  # wrapped under the text, or flush with the symbol
def test_wrapped_line_starting_with_punctuation_stays_in_the_bullet(opener, indent):
    """Repro: a wrapped line starting with a quote split the bullet in two."""
    pdf = make_pdf([
        (40, "EXPERIENCE"),
        (45, "• Facilitated cross-functional alignment on OKRs, earning"),
        (indent, f"{opener} ratings in every leadership evaluation"),
        (45, "• Cut fuel spend 8% by rerouting 40 weekly trips"),
    ])
    bullets, _ = bullets_of(pdf)
    assert len(bullets) == 2, [b.text for b in bullets]
    assert bullets[0].text.endswith("ratings in every leadership evaluation")


def test_unmapped_quote_glyph_is_not_a_bullet():
    """pdfplumber writes unmapped glyphs as (cid:N). A curly quote at the start of a
    wrapped line ('(cid:147)Excel') used to match the bullet pattern."""
    lines = [{"text": "EXPERIENCE", "x0": 40},
             {"text": "(cid:127) Facilitated cross-functional alignment on OKRs, earning", "x0": 45},
             {"text": "(cid:147)Excel(cid:148) ratings in every leadership evaluation", "x0": 55},
             {"text": "(cid:127) Cut fuel spend 8% by rerouting 40 weekly trips", "x0": 45}]
    bullets, _ = lines_to_bullets(lines)
    assert len(bullets) == 2
    assert bullets[0].text == ("Facilitated cross-functional alignment on OKRs, earning "
                               "Excel ratings in every leadership evaluation")
