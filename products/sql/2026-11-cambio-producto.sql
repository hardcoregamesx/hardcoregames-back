-- Cambio de producto sobre una venta ya entregada (ver products/cambios.py).
-- Tabla creada a mano, igual que products_paymentplan: la app `products` no
-- tiene migraciones, el modelo ProductChange es managed = False.
--
--   docker exec -i hc-postgres psql -U hardcoregames -d hardcoregames < 2026-11-cambio-producto.sql
--
-- Idempotente: se puede correr dos veces sin efecto.

CREATE TABLE IF NOT EXISTS products_productchange (
    id                    SERIAL PRIMARY KEY,
    saledetail_id         INTEGER REFERENCES products_saledetail(id_sale_detail) ON DELETE SET NULL,
    user_id               INTEGER NOT NULL REFERENCES auth_user(id),
    old_gamedetail_id     INTEGER REFERENCES products_gamedetail(id_game_detail) ON DELETE SET NULL,
    new_gamedetail_id     INTEGER REFERENCES products_gamedetail(id_game_detail) ON DELETE SET NULL,
    old_cuenta_id         INTEGER REFERENCES products_productaccounts(id_product_accounts) ON DELETE SET NULL,
    titulo_anterior       VARCHAR(300) NOT NULL DEFAULT '',
    titulo_nuevo          VARCHAR(300) NOT NULL DEFAULT '',
    precio_anterior       INTEGER NOT NULL DEFAULT 0,
    precio_nuevo          INTEGER NOT NULL DEFAULT 0,
    monto                 INTEGER NOT NULL DEFAULT 0,      -- lo que el cliente paga (0 si no hay diferencia)
    saldo_a_favor         INTEGER NOT NULL DEFAULT 0,      -- lo que se le acredita si el nuevo es mas barato
    estado                VARCHAR(25) NOT NULL DEFAULT 'pendiente_pago',
    token                 VARCHAR(64) NOT NULL UNIQUE,
    excepcion_ventana     BOOLEAN NOT NULL DEFAULT FALSE,
    anterior_liberado     BOOLEAN NOT NULL DEFAULT FALSE,
    creado_por_id         INTEGER REFERENCES auth_user(id) ON DELETE SET NULL,
    transaction_id        INTEGER REFERENCES products_transactions(id_transaction) ON DELETE SET NULL,
    nota                  TEXT NOT NULL DEFAULT '',
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at            TIMESTAMPTZ NOT NULL,
    applied_at            TIMESTAMPTZ
);

-- Un solo cambio "vivo" por venta: pendiente, pagado sin entregar o aplicado.
-- Los vencidos/cancelados no cuentan, para poder rehacerlo.
CREATE UNIQUE INDEX IF NOT EXISTS products_productchange_una_por_venta
    ON products_productchange (saledetail_id)
    WHERE estado IN ('pendiente_pago', 'pagado_sin_stock', 'aplicado');

CREATE INDEX IF NOT EXISTS products_productchange_user ON products_productchange (user_id);
CREATE INDEX IF NOT EXISTS products_productchange_estado ON products_productchange (estado);
