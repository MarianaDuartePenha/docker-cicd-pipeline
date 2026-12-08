INSERT INTO shipping_zones
    (code, name, base_fee_cents, per_kg_cents, per_km_cents, max_weight_g)
VALUES
    ('SP-CAPITAL', 'São Paulo - Capital', 1290, 350, 2, 30000)
ON CONFLICT (code) DO NOTHING;

INSERT INTO shipping_zones
    (code, name, base_fee_cents, per_kg_cents, per_km_cents, max_weight_g)
VALUES
    ('SP-INTERIOR', 'São Paulo - Interior', 1890, 420, 6, 50000)
ON CONFLICT (code) DO NOTHING;

INSERT INTO shipping_zones
    (code, name, base_fee_cents, per_kg_cents, per_km_cents, max_weight_g)
VALUES
    ('NORTE', 'Região Norte', 3490, 890, 14, 20000)
ON CONFLICT (code) DO NOTHING;
