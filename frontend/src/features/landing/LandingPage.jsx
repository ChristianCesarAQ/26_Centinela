import {
  ArrowRight,
  ArrowUpRight,
  Brain,
  CheckCircle,
  ClockCounterClockwise,
  Database,
  Eye,
  FileText,
  Fingerprint,
  LockKey,
  ShieldCheck,
  SlidersHorizontal,
  UsersThree,
  WarningCircle,
  Waveform,
} from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { useAuth } from "../../auth/useAuth";
import { LogoMark } from "../../components/ui/LogoMark";
import { SCORE_THRESHOLDS } from "../../config/constants";
import { formatScore } from "../../utils/format";
import { HeroIllustration } from "./HeroIllustration";
import { FLOW_STEPS, SECURITY_POINTS } from "./landingContent";
import "./landing.css";

const BANDS = [
  {
    id: "log",
    range: `< ${formatScore(SCORE_THRESHOLDS.confirm)}`,
    title: "Observación",
    text: "La actividad queda registrada para su análisis. No se aplican cambios en la red.",
    icon: Eye,
  },
  {
    id: "confirm",
    range: `${formatScore(SCORE_THRESHOLDS.confirm)} – ${formatScore(SCORE_THRESHOLDS.auto)}`,
    title: "Revisión humana",
    text: "El sistema presenta una propuesta de contención para que una persona la apruebe o la rechace.",
    icon: UsersThree,
  },
  {
    id: "auto",
    range: `≥ ${formatScore(SCORE_THRESHOLDS.auto)}`,
    title: "Contención automática",
    text: "Puede aislarse el equipo si la acción cumple las políticas y salvaguardas configuradas.",
    icon: WarningCircle,
  },
];

const FLOW_ICONS = [Waveform, Brain, Database, SlidersHorizontal, ShieldCheck];
const SECURITY_ICONS = [
  Fingerprint,
  ShieldCheck,
  ClockCounterClockwise,
  LockKey,
  FileText,
  Database,
];

function TopBar({ cta }) {
  return (
    <header className="landing-header">
      <div className="landing-container landing-nav">
        <Link to="/" className="landing-brand" aria-label="Centinela-IA, inicio">
          <LogoMark className="landing-brand-mark" />
          <span>Centinela<span className="landing-brand-accent">.IA</span></span>
        </Link>
        <nav aria-label="Navegación principal" className="landing-nav-links">
          <a href="#como-funciona">Cómo funciona</a>
          <a href="#decision">Niveles de respuesta</a>
          <a href="#seguridad">Salvaguardas</a>
          <Link to={cta.to} className="landing-nav-cta">
            {cta.label}
            <ArrowUpRight size={16} weight="bold" aria-hidden="true" />
          </Link>
        </nav>
      </div>
    </header>
  );
}

function Hero({ cta }) {
  return (
    <section className="landing-hero">
      <div className="landing-container landing-hero-layout">
        <div className="landing-hero-copy">
          <p className="landing-eyebrow">
            <span className="landing-eyebrow-dot" aria-hidden="true" />
            Ciberseguridad defensiva · control humano
          </p>
          <h1>
            Detecta lo inusual.
            <span> Actúa con criterio.</span>
          </h1>
          <p className="landing-hero-description">
            Centinela-IA analiza el comportamiento de los equipos de tu red, identifica
            desviaciones y aporta contexto para responder. Las políticas definen los
            límites; cada acción queda registrada y puede revisarse.
          </p>
          <div className="landing-hero-actions">
            <Link to={cta.to} className="landing-button landing-button-primary">
              {cta.label}
              <ArrowRight size={18} weight="bold" aria-hidden="true" />
            </Link>
            <a href="#como-funciona" className="landing-button landing-button-secondary">
              Explorar la plataforma
            </a>
          </div>
        </div>

        <figure className="landing-visual">
          <div className="landing-visual-topline">
            <span><Waveform size={15} weight="bold" aria-hidden="true" /> MODELO DE RESPUESTA</span>
            <span className="landing-visual-tag">ILUSTRATIVO</span>
          </div>
          <div className="landing-visual-diagram">
            <HeroIllustration />
          </div>
          <figcaption className="landing-visual-caption">
            <ShieldCheck size={19} weight="duotone" aria-hidden="true" />
            <span>
              <strong>Contención con salvaguardas</strong>
              <small>Políticas, aprobación y trazabilidad en cada etapa</small>
            </span>
            <CheckCircle className="landing-caption-check" size={20} weight="fill" aria-hidden="true" />
          </figcaption>
        </figure>
      </div>
      <div className="landing-container landing-hero-note">
        <span>OBSERVAR</span><i aria-hidden="true" />
        <span>CONTEXTUALIZAR</span><i aria-hidden="true" />
        <span>RESPONDER CON CONTROL</span>
      </div>
    </section>
  );
}

function SectionHeading({ eyebrow, title, description }) {
  return (
    <div className="landing-section-heading">
      <p className="landing-section-eyebrow">{eyebrow}</p>
      <h2>{title}</h2>
      <p className="landing-section-description">{description}</p>
    </div>
  );
}

function HowItWorks() {
  return (
    <section id="como-funciona" className="landing-section landing-process">
      <div className="landing-container">
        <SectionHeading
          eyebrow="Del dato a la respuesta"
          title="Un proceso que puedes seguir."
          description="Cinco etapas explican cómo una señal de red se convierte en una decisión revisable."
        />
        <ol className="landing-flow">
          {FLOW_STEPS.map((step, index) => {
            const Icon = FLOW_ICONS[index];
            return (
              <li className="landing-flow-card" key={step.id}>
                <div className="landing-flow-meta">
                  <span className="landing-step-number">0{index + 1}</span>
                  <Icon size={21} weight="duotone" aria-hidden="true" />
                </div>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

function Bands() {
  return (
    <section id="decision" className="landing-section landing-decision">
      <div className="landing-container">
        <SectionHeading
          eyebrow="Autonomía proporcional al riesgo"
          title="No todas las alertas requieren la misma respuesta."
          description="El puntaje de anomalía orienta el nivel de intervención. Las políticas y las excepciones configuradas siguen teniendo prioridad."
        />
        <div className="landing-bands">
          {BANDS.map((band) => {
            const Icon = band.icon;
            return (
              <article className={`landing-band landing-band-${band.id}`} key={band.id}>
                <div className="landing-band-heading">
                  <span className="landing-band-icon"><Icon size={20} weight="duotone" aria-hidden="true" /></span>
                  <span className="landing-band-range">{band.range}</span>
                </div>
                <h3>{band.title}</h3>
                <p>{band.text}</p>
              </article>
            );
          })}
        </div>
        <p className="landing-decision-note">
          <ShieldCheck size={17} weight="duotone" aria-hidden="true" />
          La IA no puede omitir las reglas del motor de políticas.
        </p>
      </div>
    </section>
  );
}

function Security() {
  return (
    <section id="seguridad" className="landing-section landing-security">
      <div className="landing-container">
        <SectionHeading
          eyebrow="Control y responsabilidad"
          title="La confianza se construye con límites claros."
          description="La inteligencia artificial aporta contexto; las reglas deterministas y la supervisión humana mantienen el control."
        />
        <div className="landing-security-grid">
          {SECURITY_POINTS.map((point, index) => {
            const Icon = SECURITY_ICONS[index];
            return (
              <article className="landing-security-card" key={point.id}>
                <span className="landing-security-icon">
                  <Icon size={21} weight="duotone" aria-hidden="true" />
                </span>
                <div>
                  <h3>{point.title}</h3>
                  <p>{point.text}</p>
                </div>
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}

function ClosingCta({ cta }) {
  return (
    <section className="landing-closing">
      <div className="landing-closing-orbit landing-closing-orbit-one" aria-hidden="true" />
      <div className="landing-closing-orbit landing-closing-orbit-two" aria-hidden="true" />
      <div className="landing-container landing-closing-content">
        <span className="landing-closing-mark"><LogoMark className="landing-brand-mark" /></span>
        <p className="landing-section-eyebrow">Visibilidad para decidir mejor</p>
        <h2>Una respuesta clara empieza por entender tu red.</h2>
        <p>Consulta los equipos, revisa las alertas y conoce el contexto detrás de cada decisión.</p>
        <Link to={cta.to} className="landing-button landing-button-primary">
          {cta.label}
          <ArrowRight size={18} weight="bold" aria-hidden="true" />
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
    <div className="landing-page">
      <TopBar cta={cta} />
      <main>
        <Hero cta={cta} />
        <HowItWorks />
        <Bands />
        <Security />
        <ClosingCta cta={cta} />
      </main>
      <footer className="landing-footer">
        <div className="landing-container landing-footer-content">
          <Link to="/" className="landing-brand" aria-label="Centinela-IA, inicio">
            <LogoMark className="landing-brand-mark" />
            <span>Centinela<span className="landing-brand-accent">.IA</span></span>
          </Link>
          <p>Detección de anomalías de red con respuesta supervisada y trazable.</p>
        </div>
      </footer>
    </div>
  );
}
