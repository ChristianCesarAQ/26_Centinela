// Esquema ilustrativo: un equipo anómalo sale de vlan-corp hacia vlan-quarantine.
// Es decorativo (no usa datos reales). La pulsación respeta "reducir movimiento".
const nodes = [
  { id: "a", x: 65, y: 115, label: "client-a" },
  { id: "b", x: 235, y: 115, label: "backend" },
  { id: "c", x: 65, y: 255, label: "client-c" },
];

export function HeroIllustration() {
  return (
    <svg
      viewBox="0 0 480 340"
      role="img"
      aria-label="Esquema: un equipo con comportamiento anómalo pasa de la red corporativa a la red de cuarentena"
      className="h-auto w-full"
    >
      {/* Zonas de red */}
      <rect x="8" y="30" width="290" height="290" rx="16" fill="rgba(255,255,255,0.04)" stroke="rgba(255,255,255,0.18)" />
      <text x="24" y="56" fill="rgba(255,255,255,0.55)" fontSize="13" fontFamily="system-ui, sans-serif">
        vlan-corp
      </text>
      <rect x="330" y="30" width="142" height="290" rx="16" fill="rgba(226,124,109,0.07)" stroke="#e27c6d" strokeDasharray="6 6" />
      <text x="346" y="56" fill="#e27c6d" fontSize="13" fontFamily="system-ui, sans-serif">
        vlan-quarantine
      </text>

      {/* Enlaces desde el sensor (centro) */}
      <g stroke="rgba(255,255,255,0.25)" strokeWidth="1.5">
        {nodes.map((node) => (
          <line key={node.id} x1="150" y1="185" x2={node.x} y2={node.y} />
        ))}
        <line x1="150" y1="185" x2="235" y2="255" />
      </g>

      {/* Sensor */}
      <circle cx="150" cy="185" r="11" fill="#6fb0cb" />
      <circle cx="150" cy="185" r="20" fill="none" stroke="#6fb0cb" strokeOpacity="0.4" />
      <text x="150" y="222" textAnchor="middle" fill="rgba(255,255,255,0.7)" fontSize="12" fontFamily="system-ui, sans-serif">
        sensor
      </text>

      {/* Equipos normales */}
      {nodes.map((node) => (
        <g key={node.id}>
          <circle cx={node.x} cy={node.y} r="20" fill="#15232d" stroke="#6fbe9f" strokeWidth="2" />
          <text x={node.x} y={node.y + 38} textAnchor="middle" fill="rgba(255,255,255,0.7)" fontSize="12" fontFamily="system-ui, sans-serif">
            {node.label}
          </text>
        </g>
      ))}

      {/* Equipo anómalo */}
      <circle cx="235" cy="255" r="28" fill="none" stroke="#e27c6d" strokeOpacity="0.5" className="motion-safe:animate-pulse" />
      <circle cx="235" cy="255" r="20" fill="#15232d" stroke="#e27c6d" strokeWidth="2" />
      <text x="235" y="259" textAnchor="middle" fill="#e27c6d" fontSize="12" fontWeight="600" fontFamily="system-ui, sans-serif">
        0,91
      </text>
      <text x="235" y="293" textAnchor="middle" fill="rgba(255,255,255,0.7)" fontSize="12" fontFamily="system-ui, sans-serif">
        client-d
      </text>

      {/* Traslado a cuarentena */}
      <line x1="264" y1="255" x2="372" y2="255" stroke="#e27c6d" strokeWidth="2" strokeDasharray="6 6" />
      <polygon points="372,248 384,255 372,262" fill="#e27c6d" />
      <circle cx="420" cy="255" r="20" fill="#3d1f1b" stroke="#e27c6d" strokeWidth="2" strokeDasharray="4 3" />
      <text x="420" y="293" textAnchor="middle" fill="#e27c6d" fontSize="12" fontFamily="system-ui, sans-serif">
        client-d
      </text>
    </svg>
  );
}