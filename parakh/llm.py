"""Optional language model, through any service that speaks the OpenAI chat format.

Set three variables to switch it on:
  PARAKH_LLM_URL    base address, for example http://localhost:11434/v1 for Ollama
  PARAKH_LLM_MODEL  model name
  PARAKH_LLM_KEY    your key, if the service needs one
Without them Parakh plans with its built-in planner and needs no internet.
"""
import json
import os

import httpx


def ready():
    return bool(os.environ.get("PARAKH_LLM_URL") and os.environ.get("PARAKH_LLM_MODEL"))


def chat(messages, tools=None, timeout=40):
    body = {"model": os.environ["PARAKH_LLM_MODEL"], "messages": messages, "temperature": 0}
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    key = os.environ.get("PARAKH_LLM_KEY")
    r = httpx.post(os.environ["PARAKH_LLM_URL"].rstrip("/") + "/chat/completions", json=body, timeout=timeout,
                   headers={"Authorization": f"Bearer {key}"} if key else {})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]


def as_json(text):
    """Read a JSON object from a reply that may be wrapped in a code fence."""
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError("no JSON in the reply")
    return json.loads(text[a:b + 1])
