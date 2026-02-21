# tests/test_agent.py
import pytest
from solver.agent import parse_steps_from_text


def test_parse_single_step():
    text = "Step 1: We place the triangle vertices."
    steps = parse_steps_from_text(text)
    assert len(steps) == 1
    assert "place the triangle" in steps[0]


def test_parse_multiple_steps():
    text = (
        "Step 1: First we create point A.\n"
        "Step 2: Now we create point B.\n"
        "Step 3: Finally compute the distance."
    )
    steps = parse_steps_from_text(text)
    assert len(steps) == 3


def test_parse_no_steps_returns_whole_text():
    text = "Here is the final answer: 25 square units."
    steps = parse_steps_from_text(text)
    assert len(steps) == 1
    assert steps[0] == text
