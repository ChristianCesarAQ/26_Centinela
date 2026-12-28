import { ArrowRight, GithubLogo } from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { useAuth } from "../../auth/useAuth";
import { LogoMark } from "../../components/ui/LogoMark";
import { REPOSITORY_URL } from "../../config/constants";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";
import { FLOW_STEPS, RESPONSES, RESULTS, SAFEGUARDS } from "./landingContent";
import panelImage from "./panel.webp";
import panelMobileImage from "./panel-mobile.webp";
import "./landing.css";

const EVALUATION_URL = `${REPOSITORY_URL}/blob/main/docs/evaluacion.md`;

function Brand() {
  return (
    <Link to="/" className="landing-brand">
      <LogoMark className="landing-brand-mark" />
      Centinela-IA
    </Link>
  );
}

function TopBar({ cta }) {
  return (
    <header className="landing-header">
      <div className="landing-container landing-nav">
        <Brand />
        <nav aria-label="Navegación principal" className="landing-nav-links">
          <a href="#como-funciona">Cómo funciona</a>
          <a href="#respuesta">Respuesta</a>
          <a href="#resultados">Resultados</a>
          <Link to={cta.to} className="landing-button landing-button-primary">
            {cta.label}
          </Link>
        </nav>
      </div>
    </header>
  );
}

function Hero({ cta }) {
  return (
    <section className="landing-hero">
      <div className="landing-container">
        <div className="landing-hero-copy">
          <h1>Detecta escaneos de red y decide cuándo aislar un equipo</h1>
          <div>
            <p>
              Centinela-IA vigila la actividad de cada equipo, explica qué tiene de inusual y
              propone una respuesta. Unas reglas fijas deciden si se aísla, si hace falta una
              aprobación o si basta con registrarlo.
            </p>
            <div className="landing-actions">
              <Link to={cta.to} className="landing-button landing-button-primary">
                {cta.label}
                <ArrowRight size={18} weight="bold" aria-hidden="true" />
              </Link>
              <a href={REPOSITORY_URL} className="landing-button landing-button-secondary">
                <GithubLogo size={18} weight="bold" aria-hidden="true" />
                Ver el código
              </a>
            </div>
          </div>
        </div>
        <picture>
          <source
            media="(max-width: 700px)"
            srcSet={panelMobileImage}
            width="780"
            height="1520"
          />
          <img
            src={panelImage}
            width="2560"
            height="1600"
            alt="Panel de Centinela-IA con una alerta abierta: por qué se generó, la decisión de la política y los botones para aprobar o rechazar la contención."
            className="landing-screenshot"
          />
        </picture>
      </div>
    </section>
  );
}

function HowItWorks() {
  return (
    <section id="como-funciona" className="landing-section landing-section-white">
      <div className="landing-container">
        <h2>De la actividad a la respuesta</h2>
        <ol className="landing-flow">
          {FLOW_STEPS.map((step, index) => (
            <li key={step.title}>
              <h3>
                <span aria-hidden="true">{index + 1}</span>
                {step.title}
              </h3>
              <p>{step.text}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function Response() {
  return (
    <section id="respuesta" className="landing-section landing-section-dark">
      <div className="landing-container">
        <h2>Qué hace con cada alerta</h2>
        <dl className="landing-responses">
          {RESPONSES.map((response) => (
            <div key={response.id}>
              <dt className={`landing-response-${response.id}`}>{response.title}</dt>
              <dd>{response.text}</dd>
            </div>
          ))}
        </dl>
        <h3 className="landing-subheading">Límites de la contención</h3>
        <dl className="landing-safeguards">
          {SAFEGUARDS.map((safeguard) => (
            <div key={safeguard.title}>
              <dt>{safeguard.title}</dt>
              <dd>{safeguard.text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}

function Results() {
  return (
    <section id="resultados" className="landing-section">
      <div className="landing-container landing-results">
        <div>
          <h2>Resultados medidos</h2>
          <p className="landing-lead">
            Sobre tráfico grabado y etiquetado en el laboratorio del proyecto. No equivale a una
            medición en una red real.
          </p>
          <a href={EVALUATION_URL} className="landing-link">
            Método, datos y límites
            <ArrowRight size={16} weight="bold" aria-hidden="true" />
          </a>
        </div>
        <table>
          <caption className="sr-only">Resultados de la evaluación</caption>
          <tbody>
            {RESULTS.map((result) => (
              <tr key={result.label}>
                <th scope="row">{result.label}</th>
                <td>{result.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function LandingPage() {
  const { status } = useAuth();
  useDocumentTitle();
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
        <Response />
        <Results />
      </main>
      <footer className="landing-footer">
        <div className="landing-container landing-footer-content">
          <Brand />
          <nav aria-label="Enlaces del proyecto">
            <a href={REPOSITORY_URL}>Código</a>
            <a href={`${REPOSITORY_URL}/tree/main/docs`}>Documentación</a>
          </nav>
        </div>
      </footer>
    </div>
  );
}
