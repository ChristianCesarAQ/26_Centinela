# 7. Entrada cifrada y separada para los sensores

**Estado:** aceptada.

## Contexto

El sensor enviaba las alertas y su credencial por HTTP. Dentro del mismo equipo es aceptable; con el
sensor en otro, cualquiera en el camino podría leer la credencial y enviar alertas falsas. Además, la
API del panel y la recepción de alertas compartían puerto: abrirlo a la red de los sensores exponía
también el panel.

## Decisión

- **Un puerto propio**, el `8443`, con una sola ruta: recibir alertas. La API del panel ya no las acepta.
- **Solo TLS 1.3.** Ambos extremos son nuestros, así que no hay clientes antiguos que admitir.
- **Una autoridad certificadora propia de cada instalación.** El sensor confía únicamente en ella y no
  en las del sistema.
- **El sensor no envía nada sin cifrar.** Una dirección `http://` impide que arranque.
- **Si la comprobación falla, la alerta se conserva** en disco y se reintenta.

La credencial del sensor se mantiene: TLS identifica a la API; la credencial, al sensor.

## Alternativas

- **Un proxy como nginx o Caddy.** Habitual con varios servicios; aquí añadiría otro contenedor para una
  sola ruta.
- **Certificado autofirmado, sin autoridad.** Más simple, pero renovarlo obliga a actualizar todos los
  sensores.
- **Certificado de cliente para el sensor (mTLS).** Evita compartir un secreto, a cambio de emitir y
  revocar un certificado por sensor. Compensa con muchos; con uno, no.
- **Cifrar también el panel.** Solo se publica en `localhost`, y un certificado propio provocaría avisos
  del navegador. Fuera de `localhost` ya se exige HTTPS en la configuración.

## Consecuencias

- El certificado vence a los 13 meses. El backend avisa 30 días antes y se renueva sin tocar los sensores.
- La clave de la autoridad permite emitir certificados válidos. Ningún servicio la recibe.
