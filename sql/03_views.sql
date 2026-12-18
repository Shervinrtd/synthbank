-- SynthBank: analytical views on top of core.*
--
-- core.account_features: one row per account, the table the generative models
-- learn from and the loan-default classifier is trained on.
--
-- Leakage rule. Every behavioural feature is computed only from what the bank
-- knew BEFORE a reference date:
--   - accounts with a loan: the date the loan was granted;
--   - accounts without a loan: the day after the last transaction in the data.
-- Otherwise transactions made while a loan was going bad (sanction interest,
-- negative balances) would leak the default label into the features.

CREATE OR REPLACE VIEW core.account_features AS
WITH ref AS (
    SELECT a.account_id,
           coalesce(l.granted_date,
                    (SELECT max(trans_date) + 1 FROM core.trans)) AS reference_date
    FROM core.account a
    LEFT JOIN core.loan l USING (account_id)
),
-- Transactions before the reference date, rolled up per account and month.
monthly AS (
    SELECT t.account_id,
           date_trunc('month', t.trans_date)::date                    AS month,
           count(*)                                                   AS n_trans,
           sum(t.amount) FILTER (WHERE t.direction = 'credit')        AS inflow,
           sum(t.amount) FILTER (WHERE t.direction = 'debit')         AS outflow
    FROM core.trans t
    JOIN ref r USING (account_id)
    WHERE t.trans_date < r.reference_date
    GROUP BY 1, 2
),
trans_agg AS (
    SELECT account_id,
           count(*)                         AS n_months_active,
           sum(n_trans)                     AS n_trans,
           avg(n_trans)                     AS trans_per_month,
           avg(coalesce(inflow, 0))         AS monthly_inflow_mean,
           avg(coalesce(outflow, 0))        AS monthly_outflow_mean,
           stddev_samp(coalesce(inflow, 0)) AS monthly_inflow_std
    FROM monthly
    GROUP BY account_id
),
balance_agg AS (
    SELECT t.account_id,
           avg(t.balance)                               AS balance_mean,
           min(t.balance)                               AS balance_min,
           stddev_samp(t.balance)                       AS balance_std,
           count(*) FILTER (WHERE t.balance < 0)        AS n_negative_balance,
           count(*) FILTER (WHERE t.purpose = 'sanction_interest') AS n_sanction_interest
    FROM core.trans t
    JOIN ref r USING (account_id)
    WHERE t.trans_date < r.reference_date
    GROUP BY t.account_id
),
-- Balance after the last transaction before the reference date (window function).
last_balance AS (
    SELECT account_id, balance AS balance_last
    FROM (
        SELECT t.account_id, t.balance,
               row_number() OVER (PARTITION BY t.account_id
                                  ORDER BY t.trans_date DESC, t.trans_id DESC) AS rn
        FROM core.trans t
        JOIN ref r USING (account_id)
        WHERE t.trans_date < r.reference_date
    ) s
    WHERE rn = 1
),
-- Standing orders carry no date in the source, so they are treated as static.
orders AS (
    SELECT account_id,
           count(*)                                         AS n_orders,
           sum(amount)                                      AS orders_amount_total,
           bool_or(purpose = 'household')                   AS has_household_order
    FROM core.payment_order
    GROUP BY account_id
),
people AS (
    SELECT d.account_id,
           max(c.gender)      FILTER (WHERE d.type = 'OWNER')  AS owner_gender,
           max(c.birth_date)  FILTER (WHERE d.type = 'OWNER')  AS owner_birth_date,
           count(*)           FILTER (WHERE d.type = 'DISPONENT') AS n_disponents
    FROM core.disp d
    JOIN core.client c USING (client_id)
    GROUP BY d.account_id
),
-- Cards issued before the reference date; best card type if several.
cards AS (
    SELECT d.account_id,
           (array_agg(cd.type ORDER BY array_position(ARRAY['junior','classic','gold'], cd.type) DESC))[1]
               AS card_type
    FROM core.card cd
    JOIN core.disp d USING (disp_id)
    JOIN ref r ON r.account_id = d.account_id
    WHERE cd.issued_date < r.reference_date
    GROUP BY d.account_id
)
SELECT
    a.account_id,
    r.reference_date,
    -- account
    a.frequency                                              AS statement_frequency,
    (r.reference_date - a.created_date)                      AS account_age_days,
    -- owner and other users
    p.owner_gender,
    date_part('year', age(r.reference_date, p.owner_birth_date))::int AS owner_age,
    p.n_disponents,
    coalesce(cd.card_type, 'none')                           AS card_type,
    -- district of the account
    a.district_id,
    dt.region                                                AS district_region,
    dt.inhabitants                                           AS district_inhabitants,
    dt.urban_ratio                                           AS district_urban_ratio,
    dt.avg_salary                                            AS district_avg_salary,
    dt.unemployment_96                                       AS district_unemployment_96,
    dt.entrepreneurs_per_1000                                AS district_entrepreneurs_per_1000,
    round(1000.0 * dt.crimes_96 / dt.inhabitants, 2)         AS district_crimes_per_1000,
    -- transaction behaviour before the reference date
    coalesce(ta.n_trans, 0)                                  AS n_trans,
    coalesce(ta.n_months_active, 0)                          AS n_months_active,
    round(ta.trans_per_month, 2)                             AS trans_per_month,
    round(ta.monthly_inflow_mean, 2)                         AS monthly_inflow_mean,
    round(ta.monthly_outflow_mean, 2)                        AS monthly_outflow_mean,
    round(ta.monthly_inflow_std, 2)                          AS monthly_inflow_std,
    round(ba.balance_mean, 2)                                AS balance_mean,
    ba.balance_min,
    round(ba.balance_std, 2)                                 AS balance_std,
    lb.balance_last,
    coalesce(ba.n_negative_balance, 0)                       AS n_negative_balance,
    coalesce(ba.n_sanction_interest, 0)                      AS n_sanction_interest,
    -- standing orders
    coalesce(o.n_orders, 0)                                  AS n_orders,
    coalesce(o.orders_amount_total, 0)                       AS orders_amount_total,
    coalesce(o.has_household_order, false)                   AS has_household_order,
    -- loan (NULL when the account has no loan)
    (l.loan_id IS NOT NULL)                                  AS has_loan,
    l.amount                                                 AS loan_amount,
    l.duration                                               AS loan_duration,
    l.payments                                               AS loan_payments,
    l.status                                                 AS loan_status,
    l.is_default                                             AS loan_default
FROM core.account a
JOIN ref r              USING (account_id)
JOIN core.district dt   ON dt.district_id = a.district_id
LEFT JOIN people p      USING (account_id)
LEFT JOIN cards cd      USING (account_id)
LEFT JOIN trans_agg ta  USING (account_id)
LEFT JOIN balance_agg ba USING (account_id)
LEFT JOIN last_balance lb USING (account_id)
LEFT JOIN orders o      USING (account_id)
LEFT JOIN core.loan l   USING (account_id);

COMMENT ON VIEW core.account_features IS
    'One row per account. Behavioural features use only data before reference_date '
    '(loan granted date, or end of data for accounts without a loan).';
