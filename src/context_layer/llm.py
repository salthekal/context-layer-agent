"""Optional language model. Without a key the agent still runs: rules route the question and a template writes the answer."""
import os
from pathlib import Path

PROMPTS = Path(__file__).parent / "prompts"


def prompt(name, **values):
    text = (PROMPTS / f"{name}.md").read_text().split("\n\n", 1)[1]
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def claude():
    """Returns a function text -> text, or None when no key is set."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    client = anthropic.Anthropic()

    def call(text):
        r = client.messages.create(model=os.getenv("CONTEXT_MODEL", "claude-sonnet-5-6"), max_tokens=500,
                                   messages=[{"role": "user", "content": text}])
        return "".join(b.text for b in r.content if b.type == "text")
    return call
