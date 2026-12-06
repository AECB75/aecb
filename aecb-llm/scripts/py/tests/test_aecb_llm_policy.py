#!/usr/bin/env python3
"""Pruebas de las reglas de salida y destino de llm (RF-04 a RF-07; CA-06, CA-08 a CA-10)."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb_llm_policy as policy  # noqa: E402


@pytest.mark.parametrize("url", [
    "http://localhost:11434/v1",
    "http://LOCALHOST/v1",
    "http://127.0.0.1:11434/v1",
    "http://127.10.0.3/v1",
    "http://[::1]:11434/v1",
])
def test_loopback_destinations_are_local(url: str) -> None:
    assert policy.destination(url) == policy.DEST_LOCAL


@pytest.mark.parametrize("url", [
    "https://llm-gateway.example/v1",
    "http://10.0.1.101:11434/v1",
    "http://192.168.1.5/v1",
    "http://localhost.example/v1",
    "http://[::2]/v1",
])
def test_other_destinations_are_remote(url: str) -> None:
    assert policy.destination(url) == policy.DEST_REMOTE


def test_private_allowed_only_local_or_explicit() -> None:
    assert policy.private_allowed(policy.DEST_LOCAL, allow_private_remote=False)
    assert not policy.private_allowed(policy.DEST_REMOTE, allow_private_remote=False)
    assert policy.private_allowed(policy.DEST_REMOTE, allow_private_remote=True)


def test_text_output_is_cut_and_flagged() -> None:
    out = policy.apply_output_budget("x" * 20000, 8000, policy.FORMAT_TEXT)
    assert out.text == "x" * 8000
    assert out.truncated is True
    assert out.original_chars == 20000
    assert out.error == ""


def test_short_text_output_untouched() -> None:
    out = policy.apply_output_budget("hola", 8000, policy.FORMAT_TEXT)
    assert (out.text, out.truncated, out.original_chars) == ("hola", False, 4)


def test_json_output_over_budget_is_error_not_cut() -> None:
    out = policy.apply_output_budget('{"a": "' + "y" * 9000 + '"}', 8000, policy.FORMAT_JSON)
    assert out.error
    assert out.text == ""


def test_zero_or_negative_budget_means_default() -> None:
    out = policy.apply_output_budget("z" * (policy.DEFAULT_MAX_OUTPUT_CHARS + 5), 0, policy.FORMAT_TEXT)
    assert len(out.text) == policy.DEFAULT_MAX_OUTPUT_CHARS
    assert out.truncated


def test_result_fields_mark_untrusted_and_budget() -> None:
    out = policy.apply_output_budget("x" * 10, 4, policy.FORMAT_TEXT)
    fields = policy.result_fields(out)
    assert fields == {"result": "xxxx", "untrusted": True, "output_truncated": True, "output_chars": 10}


def test_read_only_annotations() -> None:
    assert policy.READ_ONLY_ANNOTATIONS == {"readOnlyHint": True, "destructiveHint": False}


def test_untrusted_notice_mentions_data_not_instructions() -> None:
    assert "no confiable" in policy.UNTRUSTED_NOTICE
    assert "instrucciones" in policy.UNTRUSTED_NOTICE
