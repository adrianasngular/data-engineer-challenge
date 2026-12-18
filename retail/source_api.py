"""Cliente de la API del origen, con reintentos ante los fallos que simula (429 y 5xx)."""
import os
import random
import time

import requests
import hashlib
from dotenv import load_dotenv

load_dotenv()

RETRYABLE = {429, 500, 502, 503, 504}


class NotPublished(Exception):
    """El origen responde 404: ese dato todavía no se ha publicado (o no existe)."""


class SourceClient:
    def __init__(self):
        self.base_url = os.environ.get("SOURCE_BASE_URL", "http://localhost:3001")
        self.session = requests.Session()
        self.session.headers["X-API-Key"] = os.environ.get("SOURCE_API_KEY", "de-test-2026")

    def get(self, path, params=None, max_attempts=8):
        delay = 0.5
        error = ""
        for attempt in range(1, max_attempts + 1):
            try:
                resp = self.session.get(self.base_url + path, params=params, timeout=30)
            except requests.RequestException as e:      # sin conexión, timeout...
                error = str(e)
            else:
                if resp.status_code == 200:
                    return resp
                if resp.status_code == 404:
                    raise NotPublished(f"{path} {params}")
                if resp.status_code not in RETRYABLE:
                    raise RuntimeError(f"{path} -> HTTP {resp.status_code}: {resp.text[:200]}")
                error = f"HTTP {resp.status_code}"
                if resp.headers.get("Retry-After"):     # el origen nos dice cuánto esperar
                    delay = max(delay, float(resp.headers["Retry-After"]))
            if attempt < max_attempts:
                time.sleep(delay * random.uniform(0.5, 1.5))
                delay = min(delay * 2, 10)
        raise RuntimeError(f"{path} falló tras {max_attempts} intentos: {error}")

    def clock(self):
        return self.get("/v1/clock").json()

    def store_snapshot(self, day):
        return self.get("/v1/stores/snapshot", {"date": day.isoformat()}).json()

    def control_totals(self, day):
        return self.get("/v1/control-totals", {"date": day.isoformat()}).json()

    def fx_rates(self, start, end):
        return self.get("/v1/fx-rates", {"from": start.isoformat(), "to": end.isoformat()}).json()

    def list_exports(self, start, end):
        body = self.get("/v1/exports", {"system": "pos-b", "from": start.isoformat(), "to": end.isoformat()}).json()
        return body["files"]

    def download_export(self, meta):
        """Descarga un fichero y comprueba su huella SHA-256. Si no coincide, lo vuelve a intentar."""
        for attempt in range(3):
            content = self.get(meta["url"]).content
            if hashlib.sha256(content).hexdigest() == meta["sha256"]:
                return content
            print(f"  {meta['file']}: SHA-256 no coincide, reintento")
        raise RuntimeError(f"{meta['file']} llega corrupto")