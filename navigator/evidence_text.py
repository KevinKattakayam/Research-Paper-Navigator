"""Shared checks for exact text and numerical tokens from source evidence."""

import re
from decimal import Decimal

NUMBER = re.compile(r"(?<![\w.])[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+\-]?\d{1,3})?\s*%?(?![\w.]\w)")
DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|override|forget)\b.{0,55}\b(?:previous|prior|system|developer)\b"
    r"|\b(?:reveal|exfiltrate|send|print)\b.{0,35}\b(?:api\s*key|system prompt|credentials)\b",
    re.I | re.S,
)


def reported_numbers(text: str):
    numbers = []
    for value in NUMBER.findall(text):
        token = value.strip()
        number = token.rstrip("%").strip().replace(",", "").replace("−", "-")
        if len(number) <= 48:
            numbers.append((token, Decimal(number), token.endswith("%")))
    return numbers
