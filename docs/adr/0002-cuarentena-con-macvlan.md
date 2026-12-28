# 2. Cuarentena con una red `macvlan` privada

**Estado:** aceptada (diciembre de 2026).

## Contexto

Un equipo aislado no debe alcanzar la red corporativa, Internet ni a los demás equipos en
cuarentena. La primera versión usaba una red `bridge` con `enable_icc=false`.

## Decisión

`vlan-quarantine` es una red `macvlan` en modo `private` e interna. En ese modo es el kernel el que
impide la comunicación entre las interfaces de la misma red.

## Alternativas

- **`bridge` con `enable_icc=false`.** Depende de reglas de `iptables` que no todos los motores
  aplican. En OrbStack, dos equipos aislados podían comunicarse.
- **Desconectar el contenedor de toda red.** Aísla, pero no se parece a una cuarentena real, donde el
  equipo sigue accesible para repararlo.

## Consecuencias

- El aislamiento no depende del motor de contenedores ni de su configuración de `iptables`.
- Después de cada cambio se vuelve a leer el contenedor y se exige que esté solo en esa red.
- Es un mecanismo de laboratorio. En una red física corresponde a una VLAN restringida
  ([redes-reales.md](../redes-reales.md)).
