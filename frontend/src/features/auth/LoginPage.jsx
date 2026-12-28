import { useState } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { ApiError } from "../../api/apiClient";
import { useAuth } from "../../auth/useAuth";
import { Button } from "../../components/ui/Button";
import { LogoMark } from "../../components/ui/LogoMark";
import { useAuthConfig } from "../../hooks/useAuthConfig";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";

const inputClass =
  "w-full rounded-md border border-line bg-surface px-3 py-2.5 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent";

export function LoginPage() {
  const { status, login } = useAuth();
  const location = useLocation();
  const authConfig = useAuthConfig();
  useDocumentTitle("Iniciar sesión");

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
    <main className="grid min-h-screen place-items-center bg-bg p-6">
      <div className="w-full max-w-sm">
        <Link to="/" className="mb-8 inline-flex items-center gap-2.5 font-semibold">
          <LogoMark className="size-7 text-accent" />
          Centinela-IA
        </Link>
        <h1 className="mb-1 text-2xl font-semibold">Iniciar sesión</h1>
        <p className="mb-6 text-muted">Accede con tu cuenta de la organización.</p>

        {error && (
          <p role="alert" className="mb-4 rounded-md bg-danger-soft px-3 py-2.5 text-sm text-danger">
            {error}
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

        {authConfig.status === "ready" && !authConfig.config.registration_enabled && (
          <p className="mt-6 text-sm text-muted">
            ¿No tienes cuenta? Las cuentas las crea un administrador.
          </p>
        )}
      </div>
    </main>
  );
}