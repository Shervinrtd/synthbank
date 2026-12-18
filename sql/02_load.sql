-- SynthBank: typed load from raw.* (all TEXT) into core.* (typed, constrained).
-- Casts happen here; the decode helpers are defined in 01_schema.sql.

-- ---------------------------------------------------------------------------
-- Load, parents before children so foreign keys hold at every step
-- ---------------------------------------------------------------------------

BEGIN;

TRUNCATE core.trans, core.payment_order, core.loan, core.card, core.disp,
         core.account, core.client, core.district;

INSERT INTO core.district
SELECT a1::int, btrim(a2), btrim(a3), a4::int, a5::int, a6::int, a7::int, a8::int,
       a9::int, a10::numeric, a11::int,
       core.nullif_missing(a12)::numeric, a13::numeric, a14::int,
       core.nullif_missing(a15)::int, a16::int
FROM raw.district;

INSERT INTO core.client (client_id, birth_number, birth_date, gender, district_id)
SELECT client_id::int,
       lpad(btrim(birth_number), 6, '0'),
       core.birth_number_date(birth_number),
       core.birth_number_gender(birth_number),
       district_id::int
FROM raw.client;

INSERT INTO core.account (account_id, district_id, frequency, created_date)
SELECT account_id::int, district_id::int,
       core.map_code('account.frequency', frequency),
       core.yymmdd_to_date(date)
FROM raw.account;

INSERT INTO core.disp (disp_id, client_id, account_id, type)
SELECT disp_id::int, client_id::int, account_id::int, btrim(type)
FROM raw.disp;

INSERT INTO core.card (card_id, disp_id, type, issued_date)
SELECT card_id::int, disp_id::int, btrim(type), core.yymmdd_to_date(issued)
FROM raw.card;

INSERT INTO core.loan (loan_id, account_id, granted_date, amount, duration, payments, status)
SELECT loan_id::int, account_id::int, core.yymmdd_to_date(date),
       amount::numeric::int, duration::int, payments::numeric, btrim(status)
FROM raw.loan;

INSERT INTO core.payment_order (order_id, account_id, bank_to, account_to, amount, purpose)
SELECT order_id::int, account_id::int, btrim(bank_to), account_to::bigint,
       amount::numeric, core.map_code('order.k_symbol', k_symbol)
FROM raw."order";

INSERT INTO core.trans (trans_id, account_id, trans_date, direction, operation,
                        amount, balance, purpose, partner_bank, partner_account)
SELECT trans_id::int, account_id::int, core.yymmdd_to_date(date),
       core.map_code('trans.type', type),
       core.map_code('trans.operation', operation),
       amount::numeric, balance::numeric,
       core.map_code('trans.k_symbol', k_symbol),
       core.nullif_missing(bank),
       nullif(core.nullif_missing(account)::bigint, 0)
FROM raw.trans;

COMMIT;

ANALYZE core.district, core.client, core.account, core.disp, core.card,
        core.loan, core.payment_order, core.trans;
