"""Generate the synthetic resume benchmark: eval/resume_samples/*.pdf + labels.json.

Every resume here is invented (no real person), so the PDFs can live in a public
repo. Each bullet is labeled with the problems a careful human reviewer would flag,
using the definitions in data/kb/resume/. Run once after editing SAMPLES:

    pip install reportlab   # dev dependency, already in requirements-dev.txt
    python3 eval/make_resume_samples.py

Real resumes (yours, classmates' with permission) should NOT be committed: put
them in a private folder and run the eval with --samples that/folder; unlabeled
PDFs still get roast and mercy metrics.
"""
import json
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent / "resume_samples"
FONT, SIZE, LEADING = "Helvetica", 10, 13
LEFT, TEXT_WIDTH = 50, 500

# Each sample: sections of (heading, [entries]); an entry is (header, [bullets]).
# A bullet is (text, [expected metrics]). "columns": two-column layout.
SAMPLES = {
    "01_weak_verbs": {
        "note": "Job-description openers",
        "sections": [("EXPERIENCE", [
            ("Northwind Retail - Marketing Intern        Boston, MA | 06/2025 - 08/2025", [
                ("Responsible for managing the Instagram account and posting 4 times a week",
                 ["weak_verb"]),
                ("Helped the analytics team clean 20K rows of campaign data in Excel",
                 ["weak_verb"]),
                ("Worked on a pricing survey that reached 300 customers across 3 stores",
                 ["weak_verb"]),
            ]),
            ("Campus Library - Student Assistant         Boston, MA | 09/2023 - 05/2025", [
                ("Assisted with shelving and checkout for about 200 visitors per day",
                 ["weak_verb"]),
                ("Redesigned the study-room booking sheet, cutting double bookings 60%", []),
            ]),
        ])],
    },
    "02_no_metrics": {
        "note": "Real actions, zero numbers",
        "sections": [("WORK EXPERIENCE", [
            ("Brightside Health - Data Analyst Intern    New York, NY | 05/2025 - 08/2025", [
                ("Built a dashboard tracking patient appointment no-shows for the clinic team",
                 ["no_metrics"]),
                ("Analyzed survey responses to identify the main drivers of patient churn",
                 ["no_metrics"]),
                ("Automated the weekly operations report with Python and SQL scripts",
                 ["no_metrics"]),
                ("Presented findings to the operations director and two clinic managers", []),
            ]),
        ])],
    },
    "03_vague_language": {
        "note": "Buzzwords and uncounted quantities",
        "sections": [("EXPERIENCE", [
            ("Greenfield Consulting - Business Analyst   Chicago, IL | 2024 - 2025", [
                ("Delivered various analyses for several clients in a fast-paced environment",
                 ["vague_language", "no_metrics"]),
                ("Created multiple reports and dashboards using many different BI tools",
                 ["vague_language", "no_metrics"]),
                ("Led a 5-person team to rebuild the client KPI model in 6 weeks", []),
            ]),
        ])],
    },
    "04_too_long": {
        "note": "Three- and four-line bullets",
        "sections": [("EXPERIENCE", [
            ("Atlas Logistics - Operations Analyst       Dallas, TX | 01/2024 - 12/2024", [
                ("Analyzed shipment delay data from 12 regional warehouses using SQL, Python and "
                 "Tableau, identified that carrier handoffs rather than weather caused most late "
                 "deliveries, built a weekly monitoring dashboard for the operations leadership "
                 "team, and recommended a new carrier scorecard that was adopted in Q3 2024",
                 ["too_long"]),
                ("Coordinated with procurement, finance and three regional managers to redesign "
                 "the vendor onboarding process, documented every step in a shared playbook, "
                 "trained 15 new coordinators on the workflow, and reduced average onboarding "
                 "time from 21 days to 9 days across all regions while keeping compliance "
                 "checks intact for audit",
                 ["too_long"]),
                ("Cut fuel spend 8% by rerouting 40 weekly trips with a routing model", []),
            ]),
        ])],
    },
    "05_crammed_mechanics": {
        "note": "Two achievements per bullet, capital after semicolon",
        "sections": [("EXPERIENCE", [
            ("Summit Bank - Credit Risk Intern           Charlotte, NC | 06/2025 - 08/2025", [
                ("Built a logistic model scoring 8K small-business loans; Presented it to the "
                 "credit committee", ["crammed", "mechanics"]),
                ("Cleaned 3 years of default data in SQL; documented the pipeline for the "
                 "next analyst", ["crammed"]),
                ("Reduced manual review queue 25% by flagging low-risk renewals", []),
            ]),
        ])],
    },
    "06_repeated_opener": {
        "note": "Same opening verb four times",
        "resume_level": ["repeated_opener"],
        "sections": [("PROJECTS", [
            ("Course Projects                            New York, NY | 2025", [
                ("Built a churn model for a telecom dataset with 7K customers in Python", []),
                ("Built a Tableau dashboard of NYC 311 complaints across 5 boroughs", []),
                ("Built a SQL pipeline joining 4 public transit datasets for analysis", []),
                ("Built a sentiment classifier on 10K product reviews with 86% accuracy", []),
            ]),
        ])],
    },
    "07_two_column": {
        "note": "Experience left, skills right",
        "columns": True,
        "sections": [("EXPERIENCE", [
            ("Pine Media - Growth Intern   2025", [
                ("Helped with email campaigns", ["weak_verb", "no_metrics", "too_short"]),
                ("Ran 6 subject-line tests lifting open rate 3 points", []),
                ("Responsible for social media posting", ["weak_verb", "no_metrics",
                                                          "too_short"]),
            ]),
        ])],
        "right": [("SKILLS", [("", [("Python, SQL, Excel", []), ("Tableau, Looker", []),
                                    ("Google Analytics", []), ("Figma, Canva", [])])])],
    },
    "08_no_bullet_symbols": {
        "note": "Plain sentences, no bullet glyphs",
        "symbols": False,
        "sections": [("Work Experience", [
            ("Harbor Coffee Co - Shift Lead              Seattle, WA | 2023 - 2025", [
                ("Was responsible for opening the store and handling various tasks.",
                 ["weak_verb", "vague_language", "no_metrics"]),
                ("Trained 8 new baristas and cut average order time by 40 seconds.", []),
            ]),
        ]), ("Education", [
            ("State University, BA Economics             Seattle, WA | 2019 - 2023", []),
        ])],
    },
    "09_control_analyst": {
        "note": "Strong control: should produce no findings",
        "sections": [("EXPERIENCE", [
            ("Orbit Analytics - Data Analyst             Austin, TX | 06/2024 - Present", [
                ("Cut monthly reporting time 30 hours by automating 12 SQL reports", []),
                ("Found that onboarding emails drove 18% of trial conversions", []),
                ("Designed an A/B test on pricing copy that lifted upgrades 4%", []),
            ]),
        ]), ("SKILLS", [("", [("Python, SQL, Tableau, dbt, Snowflake", [])])])],
    },
    "10_control_product": {
        "note": "Strong control: should produce no findings",
        "sections": [("EXPERIENCE", [
            ("Loop Fitness - Product Analyst             Denver, CO | 2024 - 2025", [
                ("Prioritized the onboarding backlog from 30 user interviews and funnel data", []),
                ("Launched a streak feature that raised 30-day retention 6 points", []),
                ("Presented quarterly churn drivers to the CEO and 3 product leads", []),
            ]),
        ])],
    },
}


def wrap(text: str, width: float) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if stringWidth(trial, FONT, SIZE) <= width:
            current = trial
        else:
            lines.append(current)
            current = word
    return lines + [current]


def draw_column(c, sections, x: float, width: float, symbols: bool) -> None:
    y = 720
    for heading, entries in sections:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(x, y, heading)
        y -= LEADING + 2
        c.setFont(FONT, SIZE)
        for header, bullets in entries:
            if header:
                c.drawString(x, y, header)
                y -= LEADING
            for text, _ in bullets:
                indent = 12 if symbols else 0
                for i, line in enumerate(wrap(text, width - indent)):
                    if i == 0 and symbols:
                        c.drawString(x + 2, y, "•")
                    c.drawString(x + indent, y, line)
                    y -= LEADING
        y -= 6


def build(name: str, spec: dict) -> dict:
    pdf = OUT / f"{name}.pdf"
    c = canvas.Canvas(str(pdf), pagesize=letter)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(LEFT, 750, "Sample Candidate")  # invented person
    symbols = spec.get("symbols", True)
    if spec.get("columns"):
        draw_column(c, spec["sections"], LEFT, 290, symbols)
        draw_column(c, spec["right"], 370, 190, symbols)
    else:
        draw_column(c, spec["sections"], LEFT, TEXT_WIDTH, symbols)
    c.save()
    checked = {"EXPERIENCE", "WORK EXPERIENCE", "PROJECTS", "Work Experience"}
    bullets = [{"text": t, "expected": exp}
               for heading, entries in spec["sections"] if heading in checked
               for _, items in entries for t, exp in items]
    return {"file": pdf.name, "note": spec["note"], "bullets": bullets,
            "resume_level": spec.get("resume_level", [])}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    labels = {name: build(name, spec) for name, spec in SAMPLES.items()}
    (OUT / "labels.json").write_text(json.dumps(labels, indent=1))
    print(f"Wrote {len(labels)} PDFs and labels.json to {OUT}")


if __name__ == "__main__":
    main()
