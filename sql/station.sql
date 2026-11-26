CREATE TABLE IF NOT EXISTS loaded_proofs (
    proof_id TEXT PRIMARY KEY NOT NULL,
    edition_id TEXT NOT NULL,
    artifact TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sheets (
    sheet_id TEXT PRIMARY KEY NOT NULL,
    proof_id TEXT NOT NULL REFERENCES loaded_proofs(proof_id),
    UNIQUE (sheet_id, proof_id)
);

CREATE TABLE IF NOT EXISTS observations (
    observation_id INTEGER PRIMARY KEY,
    sheet_id TEXT NOT NULL REFERENCES sheets(sheet_id),
    probe TEXT NOT NULL CHECK (probe IN ('edge', 'top')),
    point TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS observations_by_sheet ON observations(sheet_id, observation_id);

CREATE TABLE IF NOT EXISTS impressions (
    impression_id INTEGER PRIMARY KEY,
    sheet_id TEXT NOT NULL,
    proof_id TEXT NOT NULL,
    face TEXT NOT NULL CHECK (face IN ('front', 'back')),
    command TEXT NOT NULL,
    position TEXT NOT NULL,
    front_impression_id INTEGER REFERENCES impressions(impression_id),
    slot_receipt TEXT,
    FOREIGN KEY (sheet_id, proof_id) REFERENCES sheets(sheet_id, proof_id),
    UNIQUE (sheet_id, face),
    CHECK ((face = 'front' AND front_impression_id IS NULL) OR
           (face = 'back' AND front_impression_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS acceptances (
    acceptance_id TEXT PRIMARY KEY NOT NULL,
    receipt TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS carriers (
    carrier_id TEXT PRIMARY KEY NOT NULL,
    identified INTEGER NOT NULL DEFAULT 0 CHECK (identified IN (0, 1))
);

CREATE TABLE IF NOT EXISTS carrier_members (
    carrier_id TEXT NOT NULL REFERENCES carriers(carrier_id),
    sheet_id TEXT NOT NULL UNIQUE REFERENCES sheets(sheet_id),
    PRIMARY KEY (carrier_id, sheet_id)
);

CREATE TABLE IF NOT EXISTS carrier_slots (
    carrier_id TEXT NOT NULL REFERENCES carriers(carrier_id),
    slot TEXT NOT NULL CHECK (slot IN ('A', 'B')),
    sheet_id TEXT NOT NULL,
    PRIMARY KEY (carrier_id, slot),
    UNIQUE (carrier_id, sheet_id),
    FOREIGN KEY (carrier_id, sheet_id) REFERENCES carrier_members(carrier_id, sheet_id)
);

CREATE TABLE IF NOT EXISTS carrier_prints (
    carrier_id TEXT NOT NULL REFERENCES carriers(carrier_id),
    request_id TEXT NOT NULL,
    slot TEXT NOT NULL CHECK (slot IN ('A', 'B')),
    command TEXT NOT NULL,
    impression_id INTEGER REFERENCES impressions(impression_id),
    PRIMARY KEY (carrier_id, request_id),
    UNIQUE (carrier_id, slot)
);

