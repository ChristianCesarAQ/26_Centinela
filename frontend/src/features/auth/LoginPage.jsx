import { useState } from "react";
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom";
import { ApiError } from "../../api/apiClient";
import { useAuth } from "../../auth/useAuth";
import { Button } from "../../components/ui/Button";
import { LogoMark } from "../../components/ui/LogoMark";
import { useAuthConfig } from "../../hooks/useAuthConfig";
import { GoogleAccess } from "./GoogleAccess";
import { googleErrorMessage } from "./authMessages";

const inputClass =
  "w-full rounded-md border border-line bg-surface px-3 py-2.5 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent";

const HIGHLIGHTS = [
  "Aprueba o rechaza las contenciones propuestas por el agente.",
  "Consulta qué equipos están en cuarentena y cuándo se revierten.",
  "Cada acción queda registrada con tu usuario.",
];

export function LoginPage() {
  const { status, login } = useAuth();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const authConfig = useAuthConfig();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  // Con una sesión activa se continúa hacia la ruta solicitada originalmente.
  const destination = location.state?.from?.pathname ?? "/panel";
  if (status === "authenticated") {
    return <Navigate to={destination} replace />;
  }

  const googleCode = searchParams.get("error");
  const message = error ?? (googleCode ? googleErrorMessage(googleCode) : null);

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(email, password);
      // La redirección la realiza <Navigate> cuando cambia el estado de la sesión.
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "No se pudo contactar con el servidor. Inténtalo de nuevo.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="grid min-h-screen md:grid-cols-[1fr_1.1fr]">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-nav p-10 text-white md:flex">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(70%_50%_at_30%_20%,rgba(111,176,203,0.2),transparent)]"
        />
        <Link to="/" className="relative flex items-center gap-2 text-lg font-semibold">
          <LogoMark className="h-7 w-7 text-brand" />
          Centinela-IA
        </Link>
        <div className="relative">
          <h2 className="mb-6 max-w-[18ch] text-3xl leading-tight font-semibold">
            Una red vigilada, con una persona al mando.
          </h2>
          <ul className="grid gap-3 text-white/70">
            {HIGHLIGHTS.map((item) => (
              <li key={item} className="flex gap-2.5">
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-brand" aria-hidden="true" />
                {item}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-sm text-white/45">Panel de control</p>
      </aside>

      <main className="grid place-items-center bg-bg p-6">
        <div className="w-full max-w-sm">
          <Link to="/" className="mb-8 flex items-center gap-2 font-semibold md:hidden">
            <LogoMark className="h-6 w-6 text-accent" />
            Centinela-IA
          </Link>
          <h1 className="mb-1 text-2xl font-semibold">Iniciar sesión</h1>
          <p className="mb-6 text-muted">Accede con tu cuenta de la organización.</p>

          {message && (
            <p role="alert" className="mb-4 rounded-md bg-danger-soft px-3 py-2.5 text-sm text-danger">
              {message}
            </p>
          )}

          <form onSubmit={handleSubmit} className="grid gap-4">
            <div>
              <label htmlFor="email" className="mb-1.5 block text-sm font-medium">
                Correo
              </label>
              <input
                id="email"
                type="email"
                autoComplete="username"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className={inputClass}
              />
            </div>
            <div>
              <label htmlFor="password" className="mb-1.5 block text-sm font-medium">
                Contraseña
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className={`${inputClass} pr-20`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((value) => !value)}
                  aria-pressed={showPassword}
                  className="absolute inset-y-0 right-0 cursor-pointer px-3 text-sm text-muted hover:text-ink"
                >
                  {showPassword ? "Ocultar" : "Mostrar"}
                </button>
              </div>
            </div>
            <Button type="submit" variant="primary" disabled={submitting} className="w-full">
              {submitting ? "Entrando…" : "Entrar"}
            </Button>
          </form>

          <div className="my-6 flex items-center gap-3 text-sm text-muted">
            <span className="h-px flex-1 bg-line" />
            o
            <span className="h-px flex-1 bg-line" />
          </div>

          <GoogleAccess state={authConfig} />

          {authConfig.status === "ready" && !authConfig.config.registration_enabled && (
            <p className="mt-6 text-center text-sm text-muted">
              ¿No tienes cuenta? Las cuentas las crea un administrador.
            </p>
          )}
          <p className="mt-4 text-center text-sm">
            <Link to="/" className="text-accent hover:underline">
              ← Volver al inicio
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}