# 6. Servicio de contención separado, con MCP

**Estado:** propuesta. **No está implementada.**

## Contexto

Mover un equipo de red exige acceso al socket de Docker, que equivale a controlar el anfitrión. Hoy
lo tienen dos servicios: `backend`, que ejecuta las órdenes, y `mcp-worker`, que las revierte. El
backend atiende además al panel, consulta al modelo de lenguaje y guarda la clave privada: es
demasiado poder en un solo proceso.

Existe un servidor MCP (`backend/app/mcp/server.py`), pero está escrito para la versión 1 de la
biblioteca, no arranca con la instalada y ningún componente lo usa.

## Decisión propuesta

Un servicio `containment` independiente, accesible mediante MCP, que sea el único con acceso a
Docker:

- solo tendría la clave pública: podría comprobar órdenes, pero no emitirlas;
- ofrecería tres operaciones: aislar, liberar y consultar el estado;
- rechazaría por su cuenta las órdenes repetidas, vencidas o dirigidas a equipos protegidos;
- asumiría la liberación al vencer el plazo, hoy en `mcp-worker`.

## Alternativas

- **Mantenerlo dentro del backend.** Es lo que hay: sencillo, pero un fallo en el panel o la API
  expone el control de Docker.
- **API HTTP propia.** Daría el mismo aislamiento. MCP aporta un contrato estándar que otros agentes
  podrían usar.

## Consecuencias esperadas

- Con el backend comprometido no se podría aislar un equipo protegido ni usar Docker libremente.
- La firma ECDSA alcanzaría su sentido completo, con emisor y verificador separados.
- Habría un servicio más que desplegar y vigilar.
