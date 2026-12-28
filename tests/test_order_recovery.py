"""Integration checks. Run in a configured app environment with PostgreSQL."""
from datetime import datetime
from unittest import IsolatedAsyncioTestCase, main
from unittest.mock import AsyncMock, patch

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import requests as costs
from app.database.models import engine
from app.get_data import orders


class RecoveryTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.conn = await engine.connect()
        self.tx = await self.conn.begin()
        await self.conn.execute(text("SET LOCAL search_path TO pg_temp"))
        await self.conn.execute(text("""
            CREATE TEMP TABLE goods_cost (
                id serial primary key, seller_id integer, nm_id bigint, ts_name text,
                cost float, barcode text, seller_inn text, sa_name text,
                subject_name text, brand text,
                CONSTRAINT uix_seller_barcode UNIQUE(seller_id, barcode)
            )
        """))
        self.db = self.session()

    def session(self):
        return AsyncSession(bind=self.conn, join_transaction_mode="create_savepoint")

    async def asyncTearDown(self):
        await self.db.close()
        await self.tx.rollback()
        await self.conn.close()
        await engine.dispose()

    async def test_costs(self):
        await self.db.execute(text("""
            INSERT INTO goods_cost(seller_id,nm_id,ts_name,cost,barcode) VALUES
            (1,3000000000,'M',610,'11'), (1,3000000000,'S',0,'12'),
            (2,3000000000,'S',0,'13'), (1,2,'S',100,'14'), (1,2,'M',110,'15'),
            (1,2,'XL',0,'16'), (1,2,'M',0,'17'), (1,0,'S',100,'18'),
            (1,0,'M',0,'19'), (1,3,'S',0,'20'), (1,3,'M',0,'21')
        """))
        self.assertEqual(sorted(await costs.inherit_missing_costs(self.db, 1)), [2, 7])
        self.assertEqual(await costs.inherit_missing_costs(self.db, 1), [])
        self.assertEqual(await costs.inherit_missing_costs(self.db, 2), [])
        data = [{"Штрихкод": b, "ИНН продавца": "123", "Себестоимость": v}
                for b, v in [("20", 550), ("21", 0)]]
        with patch.object(costs, "get_seller_inn_by_seller_id", AsyncMock(return_value="123")), \
                patch.object(costs.Goods_cost_template, "cost_template_upload", AsyncMock()):
            self.assertTrue(await costs.set_new_cost_of_items(
                session=self.db, seller_id=1, costs_new=data, requestor_tg_id=1))
        values = await self.db.scalars(text("SELECT cost FROM goods_cost ORDER BY id"))
        self.assertEqual(values.all(), [610, 610, 0, 100, 110, 0, 110, 100, 0, 550, 550])

    async def test_orders(self):
        await self.conn.execute(text("""
            CREATE TEMP TABLE orders (LIKE public.orders INCLUDING DEFAULTS EXCLUDING CONSTRAINTS)
        """))
        await self.conn.execute(text("ALTER TABLE orders ALTER COLUMN id DROP DEFAULT"))
        await self.conn.execute(text("ALTER TABLE orders ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY"))
        await self.conn.execute(text("ALTER TABLE orders ADD UNIQUE(seller_id,order_date,barcode)"))
        def item(day):
            return dict(date=f"2026-12-{day}T11:15:00", barcode="55", nmId=3000000000,
                        supplierArticle="a", techSize="S", category="c", subject="s",
                        brand="b", totalPrice=150, discountPercent=0, spp=0,
                        finishedPrice=150, priceWithDisc=150)
        data = orders.process_orders_data([item(i) for i in [24, 25, 26, 26, 27, 28]])
        fetch = AsyncMock(return_value=data)
        with patch.object(orders, "get_orders_data", fetch), \
                patch.object(orders, "async_session", self.session), \
                patch.object(orders, "get_seller_inn_by_seller_id", AsyncMock(return_value="123")), \
                patch.object(orders, "handle_error", AsyncMock()) as errors:
            end = datetime(2026, 12, 27, 23, 59, 59, 999999)
            for last, flag in [(25, 0), (26, 1)]:
                self.assertTrue(await orders.handle_incremental_upload.__wrapped__(
                    1, "mock", datetime(2026, 12, last, 23, 59, 59, 999999), end))
                self.assertEqual(fetch.await_args.kwargs["flag"], flag)
            partial = orders.process_orders_data([item(26)])
            await orders.bulk_save_orders.__wrapped__(1, partial.to_dict("records"))
            errors.assert_not_awaited()
        rows = await self.db.execute(text("SELECT quantity,total_sum FROM orders ORDER BY order_date"))
        self.assertEqual(rows.all(), [(2, 300), (1, 150)])


if __name__ == "__main__":
    main()
