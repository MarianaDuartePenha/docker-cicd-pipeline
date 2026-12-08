CREATE TABLE IF NOT EXISTS shipping_zones (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    base_fee_cents INTEGER NOT NULL CHECK (base_fee_cents >= 0),
    per_kg_cents INTEGER NOT NULL CHECK (per_kg_cents >= 0),
    per_km_cents INTEGER NOT NULL CHECK (per_km_cents >= 0),
    max_weight_g INTEGER NOT NULL CHECK (max_weight_g > 0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_shipping_zones_name ON shipping_zones (name);
