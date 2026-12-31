# Centinela-IA

**Detects devices that scan an internal network and isolates them for a limited time. AI advises; fixed
rules decide.**

[![CI](https://github.com/ChristianCesarAQ/26_Centinela/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ChristianCesarAQ/26_Centinela/actions/workflows/ci.yml)

[Español](README.es.md) · The interface, the code and the detailed documentation are in Spanish.

![A device scans the network; the system detects it, decides to isolate it, explains why and returns it to its network](docs/img/demo.en.gif)

## The problem

An attacker who gets into one computer usually explores the network from there to find the next target.
A perimeter firewall does not see it, because that traffic never leaves. Someone has to notice it, work
out whether it is an attack or a backup job, and disconnect the device without breaking anything else.

Centinela does this in a container lab, from the packet to the quarantine, and records why it made each
decision.

## What makes it different

- **The AI cannot act.** The language model returns a rating and an explanation. A deterministic policy
  engine decides, and the model neither receives tools nor chooses which device is affected.
  [Why](docs/adr/0001-la-ia-recomienda-las-reglas-deciden.md)
- **It cannot be turned against its victims.** Only the source of the activity is isolated. Isolating the
  target would let anyone disconnect a server just by scanning it.
  [Why](docs/adr/0003-se-aisla-al-origen.md)
- **Isolation is real, verified and temporary.** The container changes network, the result is read back,
  and it returns after 30 minutes at most.
- **It is measured, including what did not work.** The first model was worse than a simple rule and was
  replaced, and the AI does not improve the decision over rules alone.
  [Evaluation](docs/evaluacion.md)

## How it works

```mermaid
flowchart LR
  S[Sensor<br/>finds unusual activity] -->|alert| G[AI agent<br/>rates and explains]
  R[(Policies and<br/>past incidents)] --> G
  G -->|proposal| P{Policy engine<br/>decides}
  P -->|clear case| Q[Quarantine<br/>30 min at most]
  P -->|doubt or external source| H[Administrator]
  H -->|approves| Q
  H -->|approves, if external| F[Firewall block<br/>30 min at most]
```

The sensor learns only from normal traffic and measures ports, contacted devices and failed connections.
Details in [arquitectura.md](docs/arquitectura.md).

## Results

| Question | Result |
|---|---|
| Does the detector beat a simple rule? | Yes on network sweeps: 15 of 15 against 10 of 15. Same result on port scans |
| How much did it improve on the first model? | F1 from 0.42 to 0.96; false alarms from 40 to 0.6 per device-hour |
| Would legitimate devices be isolated? | 0 of 75 legitimate alerts, down from 67. All 14 fast scans are still isolated automatically |
| Does the AI improve the decision? | **No.** The same attacks are isolated without it. It adds an explanation for the reviewer |
| How long does it take? | About 5 seconds from observation to isolation, most of it waiting for the language model |

Measured with synthetic traffic in a lab. The numbers compare alternatives; they do not predict behaviour
in a real network. Method, limits and commands to repeat it: [evaluacion.md](docs/evaluacion.md).

## Quick start

Requires Git and Docker. On Windows, use WSL or Git Bash.

```bash
git clone https://github.com/ChristianCesarAQ/26_Centinela.git && cd 26_Centinela
./scripts/setup.sh you@example.com
docker compose up -d --build
```

The first build downloads an embedding model and takes several minutes. Then open http://localhost:5173
with that email and the `BOOTSTRAP_ADMIN_PASSWORD` value from `.env`.

Without a language model, every relevant alert waits for your approval. To enable it, set `AGENT_MODEL` and
`OPENAI_API_KEY` in `.env` and repeat `docker compose up -d`; a compatible local server also works.
[All options](docs/configuracion.md)

## Try an attack

1. Containment is simulated by default. To move containers for real, set `CONTAINMENT_DRY_RUN=false` in `.env` and
   run `docker compose up -d`.
2. Scan one lab device from another:

   ```bash
   docker compose --profile attack up -d --build attacker
   docker exec -it attacker ./scan.sh client-b
   ```

3. The alert appears in the panel within seconds, with `attacker` as its source. Open it to see the evidence
   and the decision, and approve it if it is waiting for you.
4. Under *Hosts*, `attacker` is in quarantine and `client-b` keeps working. Release it, or wait for the time to
   expire.

To try an attack from outside the network, use `outsider`, which can only reach it through the firewall. The alert
waits for your approval and, once given, the firewall blocks its address:

```bash
docker compose --profile attack up -d --build outsider
docker exec -it outsider ./scan.sh 172.30.0.14
```

Only scan networks you are authorised to test.

## From the lab to a real network

Detection and decision do not depend on Docker. The two ends change:

| Piece | In the lab | In a real network |
|---|---|---|
| Capture | Docker bridge | Mirror port or TAP |
| Device identity | Fixed IP | MAC address, switch port or 802.1X |
| Isolation | Move the container to another network | NAC over RADIUS, switch or EDR |
| Blocking an external source | Container running `nftables` | The perimeter firewall's API |

This part is design and has not been tested on physical equipment. What would be missing is explained in
[redes-reales.md](docs/redes-reales.md).

## Limitations

- It is a lab, not a product. It does not replace a firewall, an IDS or an EDR.
- It only detects network exploration, not stolen credentials or data exfiltration.
- Very slow scans, under one port per second, may produce a single weak alert.
- A forged source IP can cause the wrong device to be isolated; the network must prevent it.
- Whoever controls the backend can sign orders and isolate ordinary devices, though not protected ones.
  [Threat model](docs/modelo-amenazas.md)

## Documentation

[Architecture](docs/arquitectura.md) · [Decisions](docs/adr/README.md) · [Evaluation](docs/evaluacion.md) ·
[Threat model](docs/modelo-amenazas.md) · [Real networks](docs/redes-reales.md) ·
[Configuration](docs/configuracion.md)

Version 1.0.0 was developed by a team; see the
[contributors](https://github.com/ChristianCesarAQ/26_Centinela/graphs/contributors).
