# 6. Servicio de contención separado

**Estado:** aceptada.

## Contexto

Mover un equipo de red exige acceso al socket de Docker, que equivale a controlar el anfitrión. En la
versión 1.1 lo tenían dos servicios: `backend`, que ejecutaba las órdenes, y otro que las revertía. El
backend atiende además al panel, consulta al modelo de lenguaje y guarda la clave privada: era
demasiado poder en un solo proceso. La firma de las órdenes tampoco aportaba mucho, porque firmaba y
verificaba el mismo programa.

## Decisión

Un servicio `containment` independiente es el único que modifica la red:

- **Solo tiene la clave pública.** Puede comprobar órdenes, pero no emitirlas. Son JWT firmados con
  ES256 que caducan en un minuto.
- **Aplica sus propios límites.** Rechaza equipos protegidos o sin registrar y plazos de más de 30
  minutos, aunque la firma sea válida.
- **Guarda su propio registro**, en SQLite. No depende de PostgreSQL, que controla el backend.
- **Libera los equipos por su cuenta** al vencer el plazo, aunque el backend o la base de datos estén
  detenidos.
- **Repetir una orden no la ejecuta dos veces:** devuelve el estado de su contención. Si se pierde una
  respuesta, el backend puede preguntar o reintentar.
- **No accede al socket directamente.** Un filtro solo le permite listar contenedores y moverlos entre
  las dos redes de la contención.

## Alternativas

- **Mantenerlo dentro del backend.** Más sencillo, pero un fallo en el panel o la API expone Docker.
- **MCP.** Es un protocolo para que un modelo de lenguaje descubra y use herramientas. Aquí el modelo
  no ejecuta acciones: el emisor es un programa con cuatro operaciones conocidas. Habría añadido una
  dependencia al servicio más delicado sin aumentar el aislamiento.
- **Compartir PostgreSQL.** Evita sincronizar dos registros, pero quien controlara el backend podría
  alterar los plazos o los equipos protegidos.

## Consecuencias

- Con el backend comprometido no se puede aislar un equipo protegido ni usar Docker. Sí se podría
  aislar un equipo registrado corriente, porque la clave que firma está en el backend.
- El panel puede tardar unos segundos en reflejar una liberación: consulta al servicio cada cinco.
- Hay dos registros. Manda el del servicio; si se elimina su volumen con equipos aislados, hay que
  devolverlos a su red a mano.
- Hay más piezas que desplegar, aunque la imagen del servicio ocupa una fracción de la del backend.
