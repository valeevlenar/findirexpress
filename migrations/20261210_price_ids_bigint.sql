BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.products_price ALTER COLUMN nm_id TYPE bigint, ALTER COLUMN "sizeID" TYPE bigint;
COMMIT;
