import { Link } from "react-router-dom";
import { useAuth } from "../../auth/useAuth";
import { LogoMark } from "../../components/ui/LogoMark";
import { SCORE_THRESHOLDS } from "../../config/constants";
import { formatScore } from "../../utils/format";
import { HeroIllustration } from "./HeroIllustration";
import { FLOW_STEPS, HERO_FACTS, SECURITY_POINTS } from "./landingContent";

// Los umbrales salen de config/constants.js: si cambian, la landing se actualiza sola.
const BANDS = [
  {
    id: "log",
    range: `< ${formatScore(SCORE_THRESHOLDS.confirm)}`,
    title: "Solo registro",
    text: "El comportamiento se anota para análisis posterior, sin tocar la red.",
    accent: "border-ok text-ok",
  },
  {
    id: "confirm",
    range: `${formatScore(SCORE_THRESHOLDS.confirm)} – ${formatScore(SCORE_THRESHOLDS.auto)}`,
    title: "Propuesta al administrador",
    text: "Se prepara una contención y una persona la aprueba o la rechaza.",
    accent: "border-warn text-warn",
  },
  {
    id: "auto",
    range: `≥ ${formatScore(SCORE_THRESHOLDS.auto)}`,
    title: "Contención automática",
    text: "El equipo se aísla de inmediato, siempre que el motor de políticas lo permita.",
    accent: "border-danger text-danger",
  },
];

const primaryLink =
  "inline-flex items-center justify-center rounded-md bg-brand px-5 py-2.5 font-medium text-nav hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand";

function TopBar({ cta }) {
  return (
    <header className="sticky top-0 z-10 border-b border-white/10 bg-nav/90 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-3">
        <Link to="/" className="flex items-center gap-2 font-semibold text-white">
          <LogoMark className="h-6 w-6 text-brand" />
          Centinela-IA
        </Link>
        <nav aria-label="Principal" className="flex items-center gap-5 text-sm text-white/70">
          <a href="#como-funciona" className="hidden hover:text-white sm:inline">
            Cómo funciona
          </a>
          <a href="#decision" className="hidden hover:text-white sm:inline">
            Decisión
          </a>
          <a href="#seguridad" className="hidden hover:text-white sm:inline">
            Seguridad
          </a>
          <Link
            to={cta.to}
            className="rounded-md bg-brand px-3.5 py-1.5 font-medium text-nav hover:brightness-110"
          >
            {cta.label}
          </Link>
        </nav>
      </div>
    </header>
  );
}

function Hero({ cta }) {
  return (
    <section className="relative overflow-hidden bg-nav text-white">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(60%_50%_at_75%_30%,rgba(111,176,203,0.22),transparent)]"
      />
      <div className="relative mx-auto grid max-w-6xl items-center gap-10 px-5 py-16 md:grid-cols-2 md:py-24">
        <div>
          <span className="mb-5 inline-flex items-center gap-2 rounded-full border border-white/15 px-3 py-1 text-xs text-white/70">
            <span className="h-1.5 w-1.5 rounded-full bg-ok" aria-hidden="true" />
            Detección y contención asistidas por IA
          </span>
          <h1 className="text-4xl leading-tight font-semibold md:text-5xl">
            Tu red, vigilada.{" "}
            <span className="text-brand">Cada decisión, bajo tu control.</span>
          </h1>
          <p className="mt-5 max-w-[52ch] text-lg text-white/70">
            Centinela-IA detecta comportamiento anómalo en tiempo real, razona con el
            contexto de tu organización y aísla el equipo sospechoso en una red de
            cuarentena, siempre con reglas inviolables y trazabilidad.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to={cta.to} className={primaryLink}>
              {cta.label}
            </Link>
            <a
              href="#como-funciona"
              className="inline-flex items-center justify-center rounded-md border border-white/25 px-5 py-2.5 font-medium hover:bg-white/10"
            >
              Cómo funciona
            </a>
          </div>
          <dl className="mt-10 grid max-w-md grid-cols-3 gap-4 text-sm">
            {HERO_FACTS.map((fact) => (
              <div key={fact.label}>
                <dd className="text-2xl font-semibold">{fact.value}</dd>
                <dt className="text-white/55">{fact.label}</dt>
              </div>
            ))}
          </dl>
        </div>
        <HeroIllustration />
      </div>
    </section>
  );
}

function SectionTitle({ title, description }) {
  return (
    <div className="mb-10 max-w-2xl">
      <h2 className="mb-2 text-3xl font-semibold">{title}</h2>
      <p className="text-muted">{description}</p>
    </div>
  );
}

function HowItWorks() {
  return (
    <section id="como-funciona" className="scroll-mt-16 bg-bg">
      <div className="mx-auto max-w-6xl px-5 py-16">
        <SectionTitle
          title="Cómo funciona"
          description="Del tráfico de red a la contención, en cinco pasos que una persona puede auditar."
        />
        <ol className="grid list-none gap-4 md:grid-cols-5">
          {FLOW_STEPS.map((step, index) => (
            <li key={step.id} className="rounded-lg bg-surface p-5">
              <span className="mb-3 grid h-8 w-8 place-items-center rounded-full bg-accent-soft font-mono text-sm font-semibold text-accent">
                {index + 1}
              </span>
              <h3 className="mb-1.5 font-semibold">{step.title}</h3>
              <p className="text-sm text-muted">{step.text}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function Bands() {
  return (
    <section id="decision" className="scroll-mt-16 bg-surface">
      <div className="mx-auto max-w-6xl px-5 py-16">
        <SectionTitle
          title="Tres bandas de decisión"
          description="Ningún detector es perfecto. Por eso el puntaje decide cuánta autonomía tiene el sistema."
        />
        <div className="grid gap-4 md:grid-cols-3">
          {BANDS.map((band) => (
            <article
              key={band.id}
              className={`rounded-lg border-t-4 bg-bg p-6 ${band.accent.split(" ")[0]}`}
            >
              <p className={`mb-2 font-mono text-2xl font-semibold ${band.accent.split(" ")[1]}`}>
                {band.range}
              </p>
              <h3 className="mb-1.5 font-semibold">{band.title}</h3>
              <p className="text-sm text-muted">{band.text}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

function Security() {
  return (
    <section id="seguridad" className="scroll-mt-16 bg-bg">
      <div className="mx-auto max-w-6xl px-5 py-16">
        <SectionTitle
          title="Diseñado para no confiar a ciegas"
          description="La IA propone; las reglas, las firmas y las personas deciden."
        />
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {SECURITY_POINTS.map((point) => (
            <article key={point.id} className="rounded-lg bg-surface p-5">
              <h3 className="mb-1.5 font-semibold">{point.title}</h3>
              <p className="text-sm text-muted">{point.text}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

function ClosingCta({ cta }) {
  return (
    <section className="bg-nav text-white">
      <div className="mx-auto max-w-6xl px-5 py-16 text-center">
        <h2 className="mb-3 text-3xl font-semibold">Entra al panel de control</h2>
        <p className="mx-auto mb-6 max-w-[52ch] text-white/70">
          Revisa los equipos de la red, aprueba o rechaza las propuestas del agente y
          consulta qué documentos usa para decidir.
        </p>
        <Link to={cta.to} className={primaryLink}>
          {cta.label}
        </Link>
      </div>
    </section>
  );
}

export function LandingPage() {
  const { status } = useAuth();
  const cta =
    status === "authenticated"
      ? { to: "/panel", label: "Ir al panel" }
      : { to: "/login", label: "Iniciar sesión" };

  return (
    <div className="min-h-screen">
      <TopBar cta={cta} />
      <main>
        <Hero cta={cta} />
        <HowItWorks />
        <Bands />
        <Security />
        <ClosingCta cta={cta} />
      </main>
      <footer className="bg-nav px-5 py-6 text-center text-sm text-white/50">
        Centinela-IA · Detección de anomalías de red y contención asistida por IA
      </footer>
    </div>
  );
}