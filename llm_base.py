import os
from functools import lru_cache


class SimulationSetupError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def get_client():
    if not os.environ.get("OPENAI_API_KEY"):
        raise SimulationSetupError("Set OPENAI_API_KEY before generating a simulation.")

    try:
        from openai import OpenAI
    except ModuleNotFoundError as exc:
        if exc.name != "openai":
            raise
        raise SimulationSetupError(
            "Install simulation dependencies with python -m pip install -r requirements.txt."
        ) from exc

    return OpenAI()


def send_message(system_message: str, user_message: str, model=None):
    completion = get_client().chat.completions.create(
        model=model or os.environ.get("FEMA_CHAT_MODEL", "gpt-3.5-turbo"),
        messages=[
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_message},
        ],
    )
    return completion.choices[0].message.content
