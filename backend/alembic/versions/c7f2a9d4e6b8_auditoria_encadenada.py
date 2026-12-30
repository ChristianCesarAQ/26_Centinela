"""Encadena los registros de auditoría y retira sus columnas sin uso.

Cada registro incluye una huella que depende del anterior: modificar, insertar o eliminar uno
invalida los siguientes. ``app.audit`` la vuelve a calcular para comprobarla.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c7f2a9d4e6b8"
down_revision: str | Sequence[str] | None = "a4c7e9b1d3f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# El orden de la cadena es el de confirmación, que puede diferir del de audit_id. El bloqueo
# impide que dos transacciones continúen desde el mismo registro.
SEAL = """
CREATE FUNCTION seal_audit_event(event_id bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    last_position bigint;
    last_hash text;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('audit_events'));
    SELECT chain_position, chain_hash INTO last_position, last_hash
    FROM audit_events WHERE chain_position IS NOT NULL
    ORDER BY chain_position DESC LIMIT 1;
    UPDATE audit_events SET
        chain_position = coalesce(last_position, 0) + 1,
        chain_hash = encode(sha256(convert_to(
            coalesce(last_hash, repeat('0', 64)) || json_build_array(
                coalesce(last_position, 0) + 1, audit_id, user_id, event_type, entity_type,
                entity_id, (extract(epoch FROM occurred_at) * 1000000)::bigint
            )::text, 'UTF8')), 'hex')
    WHERE audit_id = event_id;
END $$
"""

SEAL_NEW = """
CREATE FUNCTION seal_new_audit_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM seal_audit_event(NEW.audit_id);
    RETURN NULL;
END $$
"""

# Se aplaza hasta la confirmación. Al insertar, el bloqueo se mantendría durante el resto de
# la transacción y podría cruzarse con los de otras tablas.
TRIGGER = """
CREATE CONSTRAINT TRIGGER audit_events_seal AFTER INSERT ON audit_events
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION seal_new_audit_event()
"""


def upgrade() -> None:
    op.drop_column("audit_events", "details_nonce")
    op.drop_column("audit_events", "details_ciphertext")
    op.add_column("audit_events", sa.Column("chain_position", sa.BigInteger(), nullable=True))
    op.add_column("audit_events", sa.Column("chain_hash", sa.String(64), nullable=True))
    op.create_index(
        "ux_audit_events_chain_position", "audit_events", ["chain_position"], unique=True
    )
    op.execute(SEAL)
    # Los registros anteriores se encadenan tal como están: solo se acredita que no cambian
    # a partir de esta migración.
    op.execute(
        """DO $$ DECLARE event_id bigint; BEGIN
            FOR event_id IN SELECT audit_id FROM audit_events ORDER BY audit_id LOOP
                PERFORM seal_audit_event(event_id);
            END LOOP;
        END $$"""
    )
    op.execute(SEAL_NEW)
    op.execute(TRIGGER)


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_events_seal ON audit_events")
    op.execute("DROP FUNCTION seal_new_audit_event()")
    op.execute("DROP FUNCTION seal_audit_event(bigint)")
    op.drop_index("ux_audit_events_chain_position", table_name="audit_events")
    op.drop_column("audit_events", "chain_hash")
    op.drop_column("audit_events", "chain_position")
    op.add_column("audit_events", sa.Column("details_ciphertext", sa.LargeBinary(), nullable=True))
    op.add_column("audit_events", sa.Column("details_nonce", sa.LargeBinary(), nullable=True))
