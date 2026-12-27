// Mensajes para los códigos que el backend añade a /login?error=<código>. El contenido de
// la URL nunca se muestra: un enlace manipulado podría presentar un texto engañoso.
const GOOGLE_ERRORS = {
  google_not_configured: "El acceso con Google aún no está configurado.",
  google_denied: "Cancelaste el acceso con Google.",
  google_unverified_email: "Google no ha verificado el correo de esa cuenta.",
  google_account_unlinked:
    "Ya existe una cuenta con ese correo. Inicia sesión con tu contraseña; la vinculación con Google aún no está disponible.",
  google_registration_disabled:
    "El acceso con Google está configurado, pero el registro de esa cuenta está deshabilitado. Contacta a un administrador.",
  google_inactive: "Tu cuenta está desactivada. Contacta a un administrador.",
  google_failed: "No se pudo completar el acceso con Google. Inténtalo de nuevo.",
};

export function googleErrorMessage(code) {
  return GOOGLE_ERRORS[code] ?? GOOGLE_ERRORS.google_failed;
}