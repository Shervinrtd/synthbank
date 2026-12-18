-- SynthBank: relational schema for the Berka / PKDD'99 Czech bank dataset.
--
-- Two schemas:
--   raw   - one table per source file, every column TEXT, loaded as-is with COPY.
--           Nothing is cast here, so a bad value never stops the load; it is
--           caught in the typed load step instead.
--   core  - typed tables with primary keys, foreign keys, NOT NULL and CHECK
--           constraints. Populated from raw by sql/02_load.sql.
--
-- Run order: 01_schema.sql -> COPY into raw.* -> 02_load.sql -> 03_views.sql

DROP SCHEMA IF EXISTS core CASCADE;
DROP SCHEMA IF EXISTS raw CASCADE;
CREATE SCHEMA raw;
CREATE SCHEMA core;

-- ---------------------------------------------------------------------------
-- raw: mirrors the source CSV files (semicolon separated, quoted strings)
-- ---------------------------------------------------------------------------

CREATE TABLE raw.district (
    a1 TEXT, a2 TEXT, a3 TEXT, a4 TEXT, a5 TEXT, a6 TEXT, a7 TEXT, a8 TEXT,
    a9 TEXT, a10 TEXT, a11 TEXT, a12 TEXT, a13 TEXT, a14 TEXT, a15 TEXT, a16 TEXT
);
CREATE TABLE raw.client  (client_id TEXT, birth_number TEXT, district_id TEXT);
CREATE TABLE raw.account (account_id TEXT, district_id TEXT, frequency TEXT, date TEXT);
CREATE TABLE raw.disp    (disp_id TEXT, client_id TEXT, account_id TEXT, type TEXT);
CREATE TABLE raw.card    (card_id TEXT, disp_id TEXT, type TEXT, issued TEXT);
CREATE TABLE raw.loan    (loan_id TEXT, account_id TEXT, date TEXT, amount TEXT,
                          duration TEXT, payments TEXT, status TEXT);
CREATE TABLE raw."order" (order_id TEXT, account_id TEXT, bank_to TEXT, account_to TEXT,
                          amount TEXT, k_symbol TEXT);
CREATE TABLE raw.trans   (trans_id TEXT, account_id TEXT, date TEXT, type TEXT,
                          operation TEXT, amount TEXT, balance TEXT, k_symbol TEXT,
                          bank TEXT, account TEXT);

-- ---------------------------------------------------------------------------
-- core: typed, constrained model
-- ---------------------------------------------------------------------------

-- Translation of the Czech codes used in the source files. Documented in
-- docs/data_dictionary.md; the load step joins on it, so an unknown code
-- fails loudly instead of slipping through.
CREATE TABLE core.code_map (
    domain  TEXT NOT NULL,   -- which source column the code comes from
    code    TEXT NOT NULL,   -- value as it appears in the source ('' = blank)
    label   TEXT,            -- English value stored in core (NULL = unknown/blank)
    PRIMARY KEY (domain, code)
);

INSERT INTO core.code_map (domain, code, label) VALUES
    ('account.frequency', 'POPLATEK MESICNE',  'monthly'),
    ('account.frequency', 'POPLATEK TYDNE',    'weekly'),
    ('account.frequency', 'POPLATEK PO OBRATU','after_transaction'),
    ('trans.type',        'PRIJEM',            'credit'),
    ('trans.type',        'VYDAJ',             'debit'),
    ('trans.type',        'VYBER',             'debit'),   -- cash withdrawal, rare variant
    ('trans.operation',   'VYBER KARTOU',      'credit_card_withdrawal'),
    ('trans.operation',   'VKLAD',             'cash_credit'),
    ('trans.operation',   'PREVOD Z UCTU',     'collection_other_bank'),
    ('trans.operation',   'VYBER',             'cash_withdrawal'),
    ('trans.operation',   'PREVOD NA UCET',    'remittance_other_bank'),
    ('trans.operation',   '',                  NULL),
    ('trans.k_symbol',    'POJISTNE',          'insurance'),
    ('trans.k_symbol',    'SLUZBY',            'statement'),
    ('trans.k_symbol',    'UROK',              'interest_credited'),
    ('trans.k_symbol',    'SANKC. UROK',       'sanction_interest'),
    ('trans.k_symbol',    'SIPO',              'household'),
    ('trans.k_symbol',    'DUCHOD',            'pension'),
    ('trans.k_symbol',    'UVER',              'loan_payment'),
    ('trans.k_symbol',    '',                  NULL),
    ('order.k_symbol',    'POJISTNE',          'insurance'),
    ('order.k_symbol',    'SIPO',              'household'),
    ('order.k_symbol',    'LEASING',           'leasing'),
    ('order.k_symbol',    'UVER',              'loan_payment'),
    ('order.k_symbol',    '',                  NULL);

-- Demographic statistics per district (source columns A1-A16).
CREATE TABLE core.district (
    district_id              INTEGER PRIMARY KEY,
    name                     TEXT    NOT NULL,
    region                   TEXT    NOT NULL,
    inhabitants              INTEGER NOT NULL CHECK (inhabitants > 0),
    n_munic_lt_500           INTEGER NOT NULL CHECK (n_munic_lt_500 >= 0),
    n_munic_500_1999         INTEGER NOT NULL CHECK (n_munic_500_1999 >= 0),
    n_munic_2000_9999        INTEGER NOT NULL CHECK (n_munic_2000_9999 >= 0),
    n_munic_ge_10000         INTEGER NOT NULL CHECK (n_munic_ge_10000 >= 0),
    n_cities                 INTEGER NOT NULL CHECK (n_cities >= 0),
    urban_ratio              NUMERIC(5,1) NOT NULL CHECK (urban_ratio BETWEEN 0 AND 100),
    avg_salary               INTEGER NOT NULL CHECK (avg_salary > 0),
    unemployment_95          NUMERIC(5,2) CHECK (unemployment_95 BETWEEN 0 AND 100), -- '?' in source -> NULL
    unemployment_96          NUMERIC(5,2) NOT NULL CHECK (unemployment_96 BETWEEN 0 AND 100),
    entrepreneurs_per_1000   INTEGER NOT NULL CHECK (entrepreneurs_per_1000 >= 0),
    crimes_95                INTEGER CHECK (crimes_95 >= 0),                          -- '?' in source -> NULL
    crimes_96                INTEGER NOT NULL CHECK (crimes_96 >= 0)
);

-- Customers. birth_number encodes birth date and gender (month + 50 for women);
-- both are decoded at load time and the raw code is kept for traceability.
CREATE TABLE core.client (
    client_id     INTEGER PRIMARY KEY,
    birth_number  CHAR(6) NOT NULL,
    birth_date    DATE    NOT NULL,
    gender        CHAR(1) NOT NULL CHECK (gender IN ('F', 'M')),
    district_id   INTEGER NOT NULL REFERENCES core.district (district_id)
);

CREATE TABLE core.account (
    account_id    INTEGER PRIMARY KEY,
    district_id   INTEGER NOT NULL REFERENCES core.district (district_id),
    frequency     TEXT    NOT NULL CHECK (frequency IN ('monthly', 'weekly', 'after_transaction')),
    created_date  DATE    NOT NULL
);

-- Disposition: which client may operate which account, and with what rights.
CREATE TABLE core.disp (
    disp_id     INTEGER PRIMARY KEY,
    client_id   INTEGER NOT NULL REFERENCES core.client (client_id),
    account_id  INTEGER NOT NULL REFERENCES core.account (account_id),
    type        TEXT    NOT NULL CHECK (type IN ('OWNER', 'DISPONENT')),
    UNIQUE (client_id, account_id)
);
-- Business rule: every account has exactly one owner.
CREATE UNIQUE INDEX disp_one_owner_per_account
    ON core.disp (account_id) WHERE type = 'OWNER';

CREATE TABLE core.card (
    card_id      INTEGER PRIMARY KEY,
    disp_id      INTEGER NOT NULL REFERENCES core.disp (disp_id),
    type         TEXT    NOT NULL CHECK (type IN ('junior', 'classic', 'gold')),
    issued_date  DATE    NOT NULL
);

-- Loans. status: A = finished, paid; B = finished, not paid;
--                C = running, OK;     D = running, in debt.
CREATE TABLE core.loan (
    loan_id      INTEGER PRIMARY KEY,
    account_id   INTEGER NOT NULL UNIQUE REFERENCES core.account (account_id), -- at most one loan per account
    granted_date DATE    NOT NULL,
    amount       INTEGER NOT NULL CHECK (amount > 0),
    duration     INTEGER NOT NULL CHECK (duration IN (12, 24, 36, 48, 60)),     -- months
    payments     NUMERIC(10,2) NOT NULL CHECK (payments > 0),                   -- monthly instalment
    status       CHAR(1) NOT NULL CHECK (status IN ('A', 'B', 'C', 'D')),
    is_default   BOOLEAN GENERATED ALWAYS AS (status IN ('B', 'D')) STORED,
    -- Holds for every loan in the source; found in the SQL exploration notebook.
    CONSTRAINT loan_amount_equals_instalments CHECK (amount = payments * duration)
);

-- Standing payment orders. k_symbol (purpose) is translated from Czech.
CREATE TABLE core.payment_order (
    order_id    INTEGER PRIMARY KEY,
    account_id  INTEGER NOT NULL REFERENCES core.account (account_id),
    bank_to     CHAR(2) NOT NULL,
    account_to  BIGINT  NOT NULL,
    amount      NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    purpose     TEXT CHECK (purpose IN ('insurance', 'household', 'leasing', 'loan_payment'))
);

-- Transactions. Czech codes are translated at load time (mapping in 02_load.sql).
CREATE TABLE core.trans (
    trans_id        INTEGER PRIMARY KEY,
    account_id      INTEGER NOT NULL REFERENCES core.account (account_id),
    trans_date      DATE    NOT NULL,
    direction       TEXT    NOT NULL CHECK (direction IN ('credit', 'debit')),
    operation       TEXT    CHECK (operation IN ('credit_card_withdrawal', 'cash_credit',
                                                 'collection_other_bank', 'cash_withdrawal',
                                                 'remittance_other_bank')),
    amount          NUMERIC(12,2) NOT NULL CHECK (amount >= 0),
    balance         NUMERIC(12,2) NOT NULL,
    purpose         TEXT    CHECK (purpose IN ('insurance', 'statement', 'interest_credited',
                                               'sanction_interest', 'household', 'pension',
                                               'loan_payment')),
    partner_bank    CHAR(2),
    partner_account BIGINT
);

-- Indexes on every FK column (Postgres does not create them automatically).
CREATE INDEX ON core.client        (district_id);
CREATE INDEX ON core.account       (district_id);
CREATE INDEX ON core.disp          (client_id);
CREATE INDEX ON core.disp          (account_id);
CREATE INDEX ON core.card          (disp_id);
CREATE INDEX ON core.payment_order (account_id);
CREATE INDEX ON core.trans         (account_id, trans_date);  -- also serves the incremental extract
-- core.loan.account_id is already indexed by its UNIQUE constraint.

-- ---------------------------------------------------------------------------
-- Helper functions used by 02_load.sql (and unit-tested in tests/)
-- ---------------------------------------------------------------------------

-- Berka dates are YYMMDD (sometimes followed by ' 00:00:00'), all in the 1900s.
CREATE OR REPLACE FUNCTION core.yymmdd_to_date(v TEXT)
RETURNS DATE LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT to_date('19' || left(btrim(v), 6), 'YYYYMMDD')
$$;

-- birth_number is YYMMDD for men and YY(MM+50)DD for women.
CREATE OR REPLACE FUNCTION core.birth_number_gender(bn TEXT)
RETURNS CHAR(1) LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT CASE WHEN substr(lpad(btrim(bn), 6, '0'), 3, 2)::int > 50 THEN 'F' ELSE 'M' END
$$;

CREATE OR REPLACE FUNCTION core.birth_number_date(bn TEXT)
RETURNS DATE LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT make_date(
        1900 + substr(b, 1, 2)::int,
        substr(b, 3, 2)::int - CASE WHEN substr(b, 3, 2)::int > 50 THEN 50 ELSE 0 END,
        substr(b, 5, 2)::int)
    FROM (SELECT lpad(btrim(bn), 6, '0') AS b) s
$$;

-- Look up a Czech code; raise if it is not in core.code_map so unknown codes
-- stop the load instead of becoming silent NULLs.
CREATE OR REPLACE FUNCTION core.map_code(p_domain TEXT, p_code TEXT)
RETURNS TEXT LANGUAGE plpgsql STABLE AS $$
DECLARE
    v_label TEXT;
BEGIN
    SELECT label INTO v_label
    FROM core.code_map
    WHERE domain = p_domain AND code = coalesce(btrim(p_code), '');
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Unknown code "%" for %', p_code, p_domain;
    END IF;
    RETURN v_label;
END
$$;

-- '?' and blanks in the source mean "missing".
CREATE OR REPLACE FUNCTION core.nullif_missing(v TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN btrim(v) IN ('', '?') THEN NULL ELSE btrim(v) END
$$;
