"""Adaptador del modelo de lenguaje al puerto ``AssessmentModel``."""

from __future__ import annotations

from app.config import AgentSettings


class OpenAIChatModel:
    """Cliente de Chat Completions para OpenAI o un servidor compatible.

    No declara herramientas: el modelo únicamente devuelve un objeto JSON, que el grafo
    valida. Las credenciales no llegan al estado del grafo ni a los registros.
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

        settings = AgentSettings()
        if settings.model is None:
            raise ValueError("Define AGENT_MODEL con el modelo que usará el agente")
        if settings.api_key is None:
            raise ValueError("Define OPENAI_API_KEY para usar el modelo del agente")
        client = OpenAI(
            api_key=settings.api_key.get_secret_value(),
            base_url=settings.base_url,
            timeout=settings.timeout_s,
            max_retries=settings.max_retries,
        )
        return cls(client, settings.model, settings.temperature)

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
