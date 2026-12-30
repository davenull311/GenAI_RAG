"""Switch answer models without changing the index or leaking API credentials."""

import os
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx

from .ollama import CHAT_MODEL, Ollama, checked, tag

KEYS = {"openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}
PROVIDERS = ("ollama", "search", "compatible", *KEYS)


@dataclass(frozen=True)
class Provider:
    """Configuration is selected at launch, never supplied by a page or document."""

    name: str = "ollama"
    model: str = CHAT_MODEL
    base_url: str = ""
    allow_remote: bool = False

    @property
    def remote(self) -> bool:
        if self.name == "compatible":
            return urlsplit(self.base_url).hostname not in {"localhost", "127.0.0.1", "::1"}
        return self.name in KEYS

    def validate(self) -> None:
        if self.name not in PROVIDERS:
            raise ValueError("Unknown answer provider.")
        if self.name == "search":
            return
        if not self.model.strip():
            raise ValueError(f"Specify --model for {self.name}.")
        if self.name == "ollama":
            tag(self.model)
        if self.name == "compatible":
            url = urlsplit(self.base_url)
            if (not url.hostname or url.username is not None or url.query or url.fragment
                    or url.scheme not in ("https", "http") or "\\" in self.base_url
                    or httpx.URL(self.base_url).host != url.hostname):
                raise ValueError("Supply a plain --base-url such as http://127.0.0.1:1234/v1.")
            if self.remote and url.scheme != "https":
                raise ValueError("Use HTTPS for a non-loopback model server.")
        if self.remote and not self.allow_remote:
            raise ValueError("Pass --allow-remote to share questions and retrieved text.")
        if self.name in KEYS and not os.getenv(KEYS[self.name]):
            raise ValueError(f"Set {KEYS[self.name]} before using this provider.")

    def answer(self, local: Ollama, system: str, prompt: str) -> str:
        """Translate a common grounded prompt to each provider's native API."""
        self.validate()
        if self.name == "search":
            raise ValueError("Use search or prompt mode, or start with an answer provider.")
        try:
            value = self._request(local, system, prompt)
        except httpx.HTTPError:
            raise RuntimeError("Could not connect to the selected model. Check the endpoint.") from None
        except (KeyError, IndexError, AttributeError, TypeError):
            raise RuntimeError("No usable text in the model response. Check model compatibility.") from None
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError("The model did not return an answer.")
        return value.strip()

    def _request(self, local: Ollama, system: str, prompt: str) -> str:
        def post(url: str, headers: dict, **body) -> dict:
            return checked(local.client.post(url, headers=headers, json=body, follow_redirects=False))

        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        if self.name == "ollama":
            local.identity(self.model)
            data = local.call("chat", model=self.model, messages=messages, stream=False,
                              options={"temperature": 0, "num_ctx": 8192})
            return data["message"]["content"]
        if self.name == "openai":
            data = post("https://api.openai.com/v1/responses",
                        {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                        model=self.model, instructions=system, input=prompt, store=False)
            return "\n".join(part["text"] for item in data["output"] if item["type"] == "message"
                             for part in item["content"] if part["type"] == "output_text")
        if self.name == "claude":
            data = post("https://api.anthropic.com/v1/messages",
                        {"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                         "anthropic-version": "2023-06-01"},
                        model=self.model, max_tokens=1500, system=system, messages=messages[1:])
            return "\n".join(part["text"] for part in data["content"] if part["type"] == "text")
        if self.name == "gemini":
            model = quote(self.model, safe="")
            data = post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                        {"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                        systemInstruction={"parts": [{"text": system}]},
                        contents=[{"role": "user", "parts": [{"text": prompt}]}])
            return "\n".join(p["text"] for p in data["candidates"][0]["content"]["parts"]
                             if "text" in p and not p.get("thought"))

        # Never forward an OpenAI credential to a third-party compatible endpoint.
        key = os.getenv("RAG_SERVER_KEY")
        headers = {"Authorization": "Bearer " + key} if key else {}
        data = post(self.base_url.rstrip("/") + "/chat/completions", headers,
                    model=self.model, stream=False, messages=messages)
        return data["choices"][0]["message"]["content"]
