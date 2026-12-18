"""Optional language-model helper. The system runs fully without it."""
import json
import os
import urllib.request


def get_llm():
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None

    def ask(prompt):
        body = json.dumps({"model": os.environ.get("DESK_MODEL", "claude-sonnet-4-5"),
                           "max_tokens": 400,
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages", data=body,
            headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)["content"][0]["text"].strip()
    return ask
