-- Access control with Unity Catalog. Create the groups first (Settings > Identity and access),
-- or replace the group names with teammates' e-mail addresses.
-- Analysts: read the gold layer only. They never see landing, bronze or silver.
GRANT USE CATALOG ON CATALOG olist TO `analysts`;
GRANT USE SCHEMA, SELECT ON SCHEMA olist.gold TO `analysts`;

-- Data scientists: read silver + gold, own the ml schema.
GRANT USE CATALOG ON CATALOG olist TO `data_scientists`;
GRANT USE SCHEMA, SELECT ON SCHEMA olist.silver TO `data_scientists`;
GRANT USE SCHEMA, SELECT ON SCHEMA olist.gold TO `data_scientists`;
GRANT ALL PRIVILEGES ON SCHEMA olist.ml TO `data_scientists`;

-- Data engineers: full control of the catalog.
GRANT ALL PRIVILEGES ON CATALOG olist TO `data_engineers`;

-- Check what a group can do:
SHOW GRANTS `analysts` ON SCHEMA olist.gold;
