# Del laboratorio a una red real

> **Qué está probado y qué no.** Todo lo implementado se ha probado con contenedores y redes de
> Docker. Lo que se describe aquí sobre switches, NAC, firewalls y EDR es diseño: no se ha
> implementado ni probado en equipos físicos.

## Para qué serviría

En una oficina, un campus o un laboratorio, un equipo comprometido suele explorar la red interna
antes de avanzar. El firewall perimetral no lo ve, porque ese tráfico no sale. Centinela observa el
tráfico interno, señala al equipo que explora y lo separa mientras alguien lo revisa.

La detección, el análisis y la decisión no dependen de Docker. Cambian los dos extremos: cómo se
obtiene el tráfico y cómo se aísla.

## Equivalencias

| Pieza | En el laboratorio | En una red real |
|---|---|---|
| Captura | Interfaz puente de Docker | Puerto espejo (SPAN) o TAP conectado al sensor |
| Identidad del equipo | IP fija en `inventory.json` | MAC, puerto del switch o identidad 802.1X |
| Aislar un equipo interno | Mover el contenedor de red | NAC por RADIUS, configuración del switch o aislamiento desde el EDR |
| Frenar un origen externo | Regla temporal en un contenedor con `nftables` | Regla temporal en el firewall perimetral, mediante su API |
| Red de cuarentena | `macvlan` privada sin salida | VLAN restringida que solo alcanza los servicios de reparación |
| Verificación | Consultar el estado a Docker | Consultar al switch, NAC, firewall o EDR |
| Liberación | Al vencer el plazo o por un administrador | Igual, tras comprobar que el equipo está limpio |

La cuarentena no es una idea propia. La recomendación C1 para «los incidentes se contienen» de
[NIST SP 800-61 Rev. 3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-61r3.pdf)
propone automatizar algunas acciones, como trasladar un equipo comprometido a una red de
remediación aislada, y mantener la posibilidad de actuar de forma manual.

## Tres formas de aislar

**NAC con RADIUS.** Si la red usa 802.1X, el servidor puede modificar la autorización de un equipo ya
conectado. [RFC 5176](https://www.rfc-editor.org/rfc/rfc5176) define dos mensajes: `CoA-Request`, que
cambia los permisos de la sesión, normalmente sus filtros, y `Disconnect-Request`, que la termina.
Exige switches y puntos de acceso compatibles. Es la opción más general.

**Configuración del switch.** Cambiar la VLAN del puerto mediante la API del fabricante. Depende del
modelo y afecta a todo lo que cuelgue de ese puerto, por ejemplo otro switch o un teléfono.

**EDR.** El agente instalado corta las conexiones desde el propio equipo. Funciona fuera de la
oficina, pero solo donde haya agente: no cubre impresoras, cámaras ni equipos de visitantes.

## Qué se conserva

- El contrato de la alerta (`AnomalyAlert`), que no menciona Docker.
- El agente, la política, la firma, la cola, la auditoría y el panel.
- La interfaz [`Mechanism`](../containment/mechanism.py): localizar, aislar, liberar y comprobar.
  Un mecanismo nuevo implementa esas cuatro operaciones. Ya hay dos: el cambio de red en Docker y el
  bloqueo en el [firewall](../containment/perimeter.py).

En ambos el objetivo se indica por IP, algo que debería generalizarse.

## Qué falta

### Identidad de los equipos

Con DHCP una IP cambia de equipo. Aislar por IP podría afectar a quien la heredó. Hay que relacionar
IP, MAC y puerto en el momento de la alerta, a partir de los registros de DHCP o del NAC.

### Visibilidad

- El sensor solo ve lo que pasa por el punto de captura. Dos equipos del mismo switch pueden
  comunicarse sin que el tráfico llegue al espejo: haría falta un sensor por segmento.
- Detrás de un NAT, muchos equipos comparten una dirección. El sensor debe estar en el lado interno.
- El cifrado no afecta a los atributos actuales, que salen de las cabeceras. Sí impediría analizar el
  contenido.

### Rendimiento

Scapy procesa cada paquete en Python: es adecuado para un laboratorio, no para un enlace de varios
gigabits. Con más tráfico conviene recibir flujos (NetFlow o IPFIX) o alertas de un motor
especializado como Suricata.

### Línea base propia

El modelo publicado describe la red del laboratorio y no sirve para otra. Hay que grabar tráfico
normal con `sensor/collect_baseline.py` durante semanas representativas, con las copias de seguridad
y las tareas de administración incluidas. Una línea base incompleta genera falsas alarmas: es lo que
muestra la [evaluación](evaluacion.md#cuánto-tráfico-legítimo-se-aislaría-por-error).

### Autorización y privacidad

Capturar tráfico y desconectar equipos exige permiso por escrito del responsable de la red, informar
a los usuarios según la normativa aplicable y limitar cuánto tiempo se guardan los datos.

## Orden de adopción recomendado

1. **Observar.** Sensor y línea base propia, sin decisiones.
2. **Alertar.** `CONTAINMENT_DRY_RUN=true`: se registra qué se habría aislado y se revisan los errores.
3. **Aprobar.** Aislamiento real, siempre con la aprobación de una persona. Con el código actual se
   consigue sin configurar un modelo de lenguaje.
4. **Automatizar** solo los casos que en las fases anteriores no produjeron ningún error.

Conviene mantener abierto un canal de gestión hacia el equipo aislado, para poder repararlo, y un
procedimiento manual para revertir cualquier aislamiento si Centinela deja de funcionar.
