"""Persona prompt tests: every persona carries example lines that quote real text,
and the system prompt still includes the safety guardrails."""
import re

from app.llm.personas import GUARDRAILS, PERSONAS, QUOTE_RULE, system_prompt


def test_every_persona_has_code_and_resume_examples():
    for pid, p in PERSONAS.items():
        examples = p["examples"]
        assert len(examples) >= 4, pid
        assert any("`" in e for e in examples), f"{pid}: no code example"
        assert any('"' in e for e in examples), f"{pid}: no resume example"


def test_every_example_quotes_something():
    for pid, p in PERSONAS.items():
        for line in p["examples"]:
            assert "`" in line or '"' in line, f"{pid}: {line}"


def test_gordon_is_loud_and_short():
    for line in PERSONAS["gordon_ramsay"]["examples"]:
        sentences = [s for s in re.split(r"[.!?]+", line) if s.strip()]
        assert len(sentences) <= 3, line
        assert re.search(r"\b[A-Z]{3,}\b", line), line  # at least one shouted word


def test_system_prompt_has_guardrails_rule_and_examples():
    for pid, p in PERSONAS.items():
        prompt = system_prompt(pid)
        assert GUARDRAILS in prompt and QUOTE_RULE in prompt
        assert p["examples"][0] in prompt
