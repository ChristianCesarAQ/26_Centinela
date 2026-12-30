# Modelo de amenazas

Un sistema que aísla equipos de forma automática también puede usarse para causar daño: basta con
engañarlo. Este documento recoge qué protege Centinela, cómo podría atacarse y qué riesgos quedan
sin resolver.

## Alcance

**Se busca detectar** a un equipo interno que explora la red: escaneos de puertos y barridos de
equipos ([MITRE ATT&CK T1046](https://attack.mitre.org/techniques/T1046/)). Es un paso habitual
tras comprometer un equipo, antes de avanzar hacia otros.

**Quedan fuera** los ataques que no exploran, como el uso de credenciales robadas, la exfiltración
o el phishing. Tampoco se inspecciona el contenido del tráfico.

**Qué se protege:** la disponibilidad de los equipos legítimos, que un aislamiento injusto
interrumpe; la integridad de las decisiones y su registro; las credenciales y claves; y el motor de
Docker, cuyo control equivale al del anfitrión.

**Se confía en** el anfitrión, los administradores del panel, el archivo de inventario y las
imágenes base. **No se confía en** el tráfico, los equipos vigilados ni las respuestas del modelo de
lenguaje.

## Ataques contra el propio sistema

| Ataque | Protección actual | Riesgo que queda |
|---|---|---|
| Escanear un servidor para que lo aíslen | Se aísla al origen, nunca al destino ([ADR 3](adr/0003-se-aisla-al-origen.md)) | — |
| Falsificar la IP de origen para aislar a un tercero | Equipos protegidos, tres aislamientos autónomos por hora y liberación automática. Bloquear una IP externa siempre exige aprobación ([ADR 9](adr/0009-bloqueo-en-el-firewall.md)) | **No se impide.** Corresponde al switch: DHCP Snooping e IP Source Guard |
| Bloquear la propia red en el firewall | El servicio de contención rechaza las direcciones registradas y las de `INTERNAL_NETWORKS` | Una red propia que falte en esa lista |
| Aislar un equipo esencial | Los protegidos se escalan, nunca se aíslan; se comprueba al decidir, al firmar y, con un inventario propio, al ejecutar | Un equipo esencial sin marcar en el inventario |
| Manipular al modelo con instrucciones en los datos | Solo recibe cifras, direcciones y documentos internos; formato estricto, sin herramientas y con reglas que no controla | Un documento manipulado puede alterar la confianza o la justificación. No se ha medido con ataques dirigidos |
| Que el modelo invente datos | Se rechazan precedentes inexistentes, campos desconocidos y valores fuera de rango | La justificación es texto libre y puede contener errores |
| Enviar alertas falsas | Credencial del sensor de 32 caracteres o más, comparada en tiempo constante | Quien robe la credencial puede inventar alertas, sujetas a la política |
| Leer la credencial del sensor o hacerse pasar por la API | TLS 1.3 con una autoridad propia; el sensor rechaza certificados ajenos, vencidos o de otro nombre, y no envía nada sin cifrar ([ADR 7](adr/0007-entrada-cifrada-para-los-sensores.md)) | Quien obtenga la clave de la autoridad puede emitir certificados válidos |
| Borrar o cambiar la auditoría | Registros encadenados y huellas en un servicio que no permite modificarlas ([ADR 8](adr/0008-auditoria-encadenada-con-testigo.md)) | Se detecta, no se impide. Los últimos segundos antes de una intrusión pueden no tener huella |
| Alterar o reutilizar una orden | Firma ECDSA de todas las órdenes, comprobada por un servicio que no puede emitirlas; caducan en un minuto y no se ejecutan dos veces | Quien controle el backend puede firmar órdenes, dentro de los límites del servicio |
| Agotar el sistema o el presupuesto del modelo | Una alerta por episodio, cola con intentos limitados y cola en disco acotada | Muchos orígenes falsos generarían muchas consultas. Conviene fijar un límite de gasto en el proveedor |
| Evadir la detección | Ventanas deslizantes y aviso si el alcance crece | Un escaneo de menos de un puerto por segundo puede dar una sola alerta con poca evidencia |
| Enseñar al modelo tráfico malicioso | La línea base se recoge de forma manual y forma parte de la imagen; no se reentrena sola | Una línea base grabada con un ataque en curso lo daría por normal |

## Acceso al panel y a los datos

- Contraseñas con Argon2id y bloqueo de 15 minutos tras cinco intentos fallidos.
- Sesión en una cookie `HttpOnly` y `SameSite=Strict`, y token CSRF en las operaciones que modifican.
- Dos roles: `analyst` consulta; `admin`, además, aprueba, aísla, libera y edita la base de
  conocimiento.
- La API y el panel solo escuchan en `127.0.0.1`. La base de datos no publica puertos.
- Con un modelo externo, el proveedor recibe direcciones y nombres internos, las cifras de la alerta
  y los documentos recuperados. Para evitarlo, `OPENAI_BASE_URL` admite un servidor local.

## Riesgos abiertos

1. **El backend puede firmar órdenes.** Quien lo controle podría aislar equipos registrados que no
   estén protegidos, o mantenerlos aislados, y bloquear direcciones externas legítimas. No podría aislar los protegidos ni usar Docker
   ([ADR 6](adr/0006-servicio-de-contencion-separado.md)).
2. **El filtro de Docker es una pieza crítica.** Tiene acceso al socket, y un fallo suyo daría control
   sobre el anfitrión. Quien controle el servicio de contención podría además mover cualquier contenedor
   entre las redes corporativa y de cuarentena.
3. **Quien controle el backend puede escribir auditoría falsa.** No puede cambiar la anterior sin que
   se note, pero sí añadir registros nuevos con contenido inventado.
4. **La suplantación de IP** depende de controles de la red que Centinela no aplica.
5. **La identidad de un equipo es su IP.** Es válido con direcciones fijas; con DHCP hace falta otra
   ([redes-reales.md](redes-reales.md#identidad-de-los-equipos)).
