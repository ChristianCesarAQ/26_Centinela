# 8. Auditoría encadenada, con un testigo externo

**Estado:** aceptada.

## Contexto

La auditoría dice quién aprobó, aisló o liberó un equipo. Estaba en una tabla corriente: quien accediera
a la base de datos podía cambiarla sin dejar rastro, justo cuando más falta hace.

## Decisión

- **Cada registro incluye una huella SHA-256** de su contenido y de la huella anterior. Cambiar, borrar o
  insertar uno invalida los siguientes.
- **La calcula PostgreSQL** al confirmar la transacción, de modo que ningún componente puede olvidarla.
- **La comprueba otro código**, `app.audit`, que recalcula la cadena sin usar la base de datos.
- **El servicio de contención actúa de testigo.** Cada diez segundos recibe la última huella y solo puede
  añadirla. Sin esto, quien controle la base de datos podría rehacer la cadena entera.

## Alternativas

- **Cifrar los registros.** Oculta el contenido, pero no revela si falta uno o si se cambió.
- **Firmar cada registro.** El backend tendría la clave: quien lo controlara podría firmar los falsos.
- **Un servicio externo de sellado de tiempo.** Más independiente, pero exige conexión a Internet.

## Consecuencias

- Las alteraciones se detectan, no se impiden, y solo al ejecutar la comprobación.
- No están protegidos los registros de los segundos previos a una intrusión que aún no tengan huella.
- Los registros anteriores a esta versión se encadenan tal como estaban.
- Las confirmaciones que escriben auditoría se realizan de una en una. Con el volumen previsto no se nota.
- Eliminar el volumen de PostgreSQL sin eliminar el del servicio de contención hace que el testigo
  rechace la auditoría nueva. `docker compose down -v` elimina ambos.
