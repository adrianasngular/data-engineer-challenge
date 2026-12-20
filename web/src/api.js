// Todas las llamadas a la API pasan por aquí
export async function apiGet(path, params = {}) {
  const query = new URLSearchParams(params).toString();
  const url = query ? `${path}?${query}` : path;

  const response = await fetch(url);
  const body = await response.json().catch(() => null);

  if (!response.ok) {
    // Nuestra API devuelve los errores en formato Problem Details: { title, status, detail }
    const message = body?.detail || body?.title || `HTTP ${response.status}`;
    throw new Error(message);
  }
  return body;
}