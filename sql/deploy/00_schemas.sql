-- Esquemas del proyecto. IF NOT EXISTS: se puede ejecutar muchas veces sin romper nada.
CREATE SCHEMA IF NOT EXISTS OPS    COMMENT = 'Control del pipeline: qué se ha cargado y hasta dónde';
CREATE SCHEMA IF NOT EXISTS BRONZE COMMENT = 'Datos crudos tal cual llegan del origen';
CREATE SCHEMA IF NOT EXISTS SILVER COMMENT = 'Datos limpios y conformados';
CREATE SCHEMA IF NOT EXISTS GOLD   COMMENT = 'Modelo en estrella para consumir';