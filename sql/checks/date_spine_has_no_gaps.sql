-- The date dimension is contiguous.
SELECT date_day, next_day
FROM (
    SELECT date_day, lead(date_day) OVER (ORDER BY date_day) AS next_day
    FROM marts.dim_date
)
WHERE next_day IS NOT NULL AND next_day <> date_day + INTERVAL 1 DAY;
