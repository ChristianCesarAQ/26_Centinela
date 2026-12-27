import { Navigate, Outlet, useLocation } from "react-router-dom";
import { Button } from "../components/ui/Button";
import { FullScreenMessage } from "../components/ui/FullScreenMessage";
import { useAuth } from "./useAuth";

// Restringe el acceso a usuarios autenticados y, si se indica, a un rol concreto. Es una
// ayuda a la navegación, no un control de seguridad: la autorización la impone el backend.
export function ProtectedRoute({ role }) {
  const { status, user, retry } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <FullScreenMessage title="Verificando sesión…" />;
  }
  if (status === "error") {
    return (
      <FullScreenMessage title="No se pudo contactar con el servidor">
        <p className="mb-4">Comprueba que el backend esté en marcha e inténtalo de nuevo.</p>
        <Button variant="primary" onClick={retry}>
          Reintentar
        </Button>
      </FullScreenMessage>
    );
  }
  if (status === "anonymous") {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  if (role && user.role !== role) {
    return (
      <FullScreenMessage title="Acceso restringido">
        Esta sección es solo para administradores.
      </FullScreenMessage>
    );
  }
  return <Outlet />;
}