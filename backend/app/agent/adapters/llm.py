"""Adaptador del modelo de lenguaje al puerto ``AssessmentModel``."""

from __future__ import annotations

import os


class OpenAIChatModel:
    """Cliente de Chat Completions para OpenAI o un servidor compatible.

    No declara herramientas: el modelo únicamente devuelve un objeto JSON, que el grafo
    valida. Las credenciales las lee el SDK del entorno y no llegan al estado del grafo
    ni a los registros.
    """

    def __init__(self, client, model: str, temperature: float | None = None) -> None:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model debe ser un texto no vacío")
        self._client = client
        self._model = model.strip()
        self._temperature = temperature

    @classmethod
    def from_env(cls) -> OpenAIChatModel:
        from openai import OpenAI  # diferido: las pruebas con un modelo simulado no lo requieren

        env = os.environ.get
        model = env("AGENT_MODEL", "").strip()
        if not model:
            raise ValueError("Define AGENT_MODEL con el modelo que usará el agente")
        if not env("OPENAI_API_KEY", "").strip():
            raise ValueError("Define OPENAI_API_KEY para usar el modelo del agente")
        temperature = env("AGENT_TEMPERATURE")
        client = OpenAI(
            timeout=float(env("AGENT_TIMEOUT_S", "30")),
            max_retries=int(env("AGENT_MAX_RETRIES", "1")),
        )
        return cls(client, model, float(temperature) if temperature else None)

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        options = {} if self._temperature is None else {"temperature": self._temperature}
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            **options,
        )
        if not response.choices:
            raise ValueError("El modelo no devolvió ninguna opción")
        message = response.choices[0].message
        if getattr(message, "tool_calls", None):
            raise ValueError("El modelo intentó llamar herramientas")
        if not isinstance(message.content, str):
            raise ValueError("El modelo no devolvió texto")
        return message.content
