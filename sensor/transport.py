"""Conexión cifrada con el backend."""

import ssl
from urllib.parse import urlsplit


def tls_context(backend_url, ca_path):
    """Contexto TLS que solo confía en la autoridad de la instalación.

    No carga las autoridades del sistema: un certificado emitido por otra, aunque sea
    pública, no identifica a este backend. Rechaza las direcciones sin cifrar porque la
    credencial del sensor viajaría en claro.
    """
    if urlsplit(backend_url).scheme != "https":
        raise ValueError(f"BACKEND_URL debe empezar por https://: {backend_url}")
    context = ssl.create_default_context(cafile=ca_path)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    return context
