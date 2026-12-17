import os

import snowflake.connector
from cryptography.hazmat.primitives import serialization
from dotenv import load_dotenv

# 1. Cargamos las variables del fichero .env
load_dotenv()

# 2. Leemos la clave privada y la convertimos al formato que pide Snowflake
with open(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], "rb") as f:
    private_key = serialization.load_pem_private_key(f.read(), password=None)

private_key_bytes = private_key.private_bytes(
    encoding=serialization.Encoding.DER,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
)

# 3. Nos conectamos
conn = snowflake.connector.connect(
    account=os.environ["SNOWFLAKE_ACCOUNT"],
    user=os.environ["SNOWFLAKE_USER"],
    private_key=private_key_bytes,
    role=os.environ["SNOWFLAKE_ROLE"],
    warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
    database=os.environ["SNOWFLAKE_DATABASE"],
)

# 4. Hacemos una consulta sencilla: ¿quién soy y dónde estoy?
cursor = conn.cursor()
cursor.execute("""
    SELECT CURRENT_USER(), CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_DATABASE(), CURRENT_VERSION()
""")
user, role, warehouse, database, version = cursor.fetchone()

print("¡Conectada a Snowflake!")
print("  Usuario:  ", user)
print("  Rol:      ", role)
print("  Warehouse:", warehouse)
print("  Base de datos:", database)
print("  Versión de Snowflake:", version)

cursor.close()
conn.close()