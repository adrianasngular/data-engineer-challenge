import requests

BASE_URL = "http://localhost:3001"
HEADERS = {"X-API-Key": "de-test-2026"}

# 1. Preguntamos la fecha actual del origen
clock = requests.get(f"{BASE_URL}/v1/clock", headers=HEADERS).json()
print("Reloj:", clock)

# 2. Pedimos la foto de tiendas de un día
resp = requests.get(f"{BASE_URL}/v1/stores/snapshot", headers=HEADERS, params={"date": "2026-10-01"})
print("Código de estado:", resp.status_code)

snapshot = resp.json()
stores = snapshot["stores"]
print("Número de tiendas:", len(stores))

# 3. Mostramos cada tienda con los campos que nos interesan
for store in stores:
    print(store["store_code"], store["country_code"], store["currency"], store["timezone"], store["pos_system"])

# 4. Agrupamos las tiendas por región
regions = {}
for store in stores:
    regions.setdefault(store["region"], []).append(store["store_code"])

for region, codes in sorted(regions.items()):
    print(region, "->", codes)