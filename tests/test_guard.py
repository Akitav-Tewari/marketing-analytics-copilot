import pytest

from copilot.guard import UnsafeSQL, check

TABLES = {"orders", "order_items"}


@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "select count(*) from orders",
    "WITH x AS (SELECT 1 AS a) SELECT * FROM x",
    "SELECT * FROM orders o JOIN order_items i USING (order_id);",
    "SELECT 1 UNION ALL SELECT 2",
])
def test_allows_queries(sql):
    assert check(sql, TABLES)


@pytest.mark.parametrize("sql", [
    "DROP TABLE orders",
    "DELETE FROM orders",
    "UPDATE orders SET order_status = 'x'",
    "INSERT INTO orders VALUES (1)",
    "CREATE TABLE x AS SELECT 1",
    "SELECT 1; SELECT 2",
    "COPY orders TO 'out.csv'",
    "ATTACH 'other.db'",
    "INSTALL httpfs",
    "PRAGMA database_list",
    "SET threads = 1",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM '/etc/passwd'",
    "SELECT getenv('HOME')",
    "SELECT * FROM customers",
    "",
])
def test_blocks_everything_else(sql):
    with pytest.raises(UnsafeSQL):
        check(sql, TABLES)
