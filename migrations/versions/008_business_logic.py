"""Расчёты и складские правила сервисного центра."""

from alembic import op

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    # Суммируем отдельно, чтобы две работы и три детали не превратились в 6 строк.
    op.execute("""
        CREATE FUNCTION public.calculate_order_total(p_order_id integer)
        RETURNS numeric LANGUAGE sql STABLE STRICT AS $$
            SELECT
                COALESCE((SELECT SUM(actual_cost)
                          FROM public.performed_works
                          WHERE order_id = p_order_id AND finished_at IS NOT NULL), 0)
              + COALESCE((SELECT SUM(quantity * unit_price)
                          FROM public.used_parts WHERE order_id = p_order_id), 0)
            FROM public.repair_orders WHERE id = p_order_id;
        $$;
    """)

    op.execute("""
        CREATE FUNCTION public.get_available_quantity(p_part_id integer)
        RETURNS bigint LANGUAGE sql STABLE STRICT AS $$
            SELECT s.quantity - COALESCE((
                SELECT SUM(r.quantity) FROM public.part_reservations r
                WHERE r.part_id = s.part_id AND r.status = 'active'
            ), 0)
            FROM public.part_stock s WHERE s.part_id = p_part_id;
        $$;
    """)

    op.execute("""
        CREATE FUNCTION public.is_warranty_valid(p_warranty_id integer, p_date date)
        RETURNS boolean LANGUAGE sql STABLE STRICT AS $$
            SELECT EXISTS (
                SELECT 1 FROM public.warranties w
                JOIN public.repair_orders o ON o.id = w.order_id
                WHERE w.id = p_warranty_id AND o.issued_at::date <= p_date
                  AND p_date BETWEEN w.start_date AND w.end_date
            );
        $$;
    """)

    # Контроль ручного изменения склада, в том числе через импорт.
    op.execute("""
        CREATE FUNCTION public.guard_stock() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            reserved bigint;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.quantity <> 0 OR EXISTS (
                    SELECT 1 FROM public.part_reservations
                    WHERE part_id = OLD.part_id AND status = 'active'
                ) THEN
                    RAISE EXCEPTION 'Нельзя удалить ненулевой остаток или остаток с резервами';
                END IF;
                RETURN OLD;
            END IF;
            IF NEW.part_id <> OLD.part_id THEN
                RAISE EXCEPTION 'Запчасть в строке остатка менять нельзя';
            END IF;
            IF NEW.quantity < OLD.quantity THEN
                SELECT COALESCE(SUM(quantity), 0) INTO reserved
                FROM public.part_reservations
                WHERE part_id = OLD.part_id AND status = 'active';
                IF NEW.quantity < reserved THEN
                    RAISE EXCEPTION 'Остаток не может быть меньше активных резервов';
                END IF;
            END IF;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER guard_stock
        BEFORE UPDATE OR DELETE ON public.part_stock
        FOR EACH ROW EXECUTE FUNCTION public.guard_stock();
    """)

    op.execute("""
        CREATE FUNCTION public.check_part_reservation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            available bigint;
            posted_count bigint;
            closed_count bigint;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Вместо удаления отмените активный резерв';
            END IF;
            IF TG_OP = 'UPDATE' THEN
                IF OLD.status <> 'active' OR
                   (NEW.id, NEW.order_id, NEW.part_id, NEW.quantity, NEW.reserved_at)
                   IS DISTINCT FROM
                   (OLD.id, OLD.order_id, OLD.part_id, OLD.quantity, OLD.reserved_at) THEN
                    RAISE EXCEPTION 'Можно только отменить или использовать активный резерв';
                END IF;
                IF NEW.status = 'used' THEN
                    SELECT COUNT(*) INTO posted_count FROM public.used_parts
                    WHERE order_id = OLD.order_id AND part_id = OLD.part_id
                      AND quantity = OLD.quantity;
                    SELECT COUNT(*) INTO closed_count FROM public.part_reservations
                    WHERE order_id = OLD.order_id AND part_id = OLD.part_id
                      AND quantity = OLD.quantity AND status = 'used';
                    IF posted_count <= closed_count THEN
                        RAISE EXCEPTION 'Для закрытия резерва добавьте списание в used_parts';
                    END IF;
                ELSIF NEW.status <> 'cancelled' THEN
                    RAISE EXCEPTION 'Разрешена только отмена или полное списание';
                END IF;
                RETURN NEW;
            END IF;

            IF NEW.status <> 'active' OR NEW.quantity <= 0 THEN
                RAISE EXCEPTION 'Новый резерв должен быть активным с положительным количеством';
            END IF;
            PERFORM 1 FROM public.repair_orders
            WHERE id = NEW.order_id AND agreed_at IS NOT NULL AND issued_at IS NULL
            FOR SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Нужен согласованный заказ до выдачи устройства';
            END IF;

            -- Запись одной и той же строки сериализует конкурирующие резервы.
            UPDATE public.part_stock SET updated_at = clock_timestamp()
            WHERE part_id = NEW.part_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Нет строки остатка для этой запчасти';
            END IF;
            SELECT public.get_available_quantity(NEW.part_id) INTO available;
            IF NEW.quantity > available THEN
                RAISE EXCEPTION 'Недостаточно свободных запчастей'
                    USING DETAIL = 'Доступно ' || available || ', нужно ' || NEW.quantity;
            END IF;
            IF EXISTS (
                SELECT 1 FROM public.part_reservations
                WHERE order_id = NEW.order_id AND part_id = NEW.part_id
                  AND status = 'active' AND quantity = NEW.quantity
            ) THEN
                RAISE EXCEPTION 'Для заказа уже есть такой же активный резерв';
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER check_part_reservation
        BEFORE INSERT OR UPDATE OR DELETE ON public.part_reservations
        FOR EACH ROW EXECUTE FUNCTION public.check_part_reservation();
    """)

    # AFTER INSERT видит новое списание. При ошибке откатывается весь оператор.
    op.execute("""
        CREATE FUNCTION public.update_part_stock()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            affected integer;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                RAISE EXCEPTION 'Проведённое списание нельзя изменять или удалять';
            END IF;
            PERFORM 1 FROM public.repair_orders
            WHERE id = NEW.order_id AND agreed_at IS NOT NULL AND issued_at IS NULL
            FOR SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Списание возможно только по открытому согласованному заказу';
            END IF;
            PERFORM 1 FROM public.part_stock WHERE part_id = NEW.part_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Нет остатка для списания';
            END IF;

            UPDATE public.part_reservations SET status = 'used'
            WHERE order_id = NEW.order_id AND part_id = NEW.part_id
              AND quantity = NEW.quantity AND status = 'active'
              AND reserved_at <= NEW.used_at;
            GET DIAGNOSTICS affected = ROW_COUNT;
            IF affected <> 1 THEN
                RAISE EXCEPTION 'Нужен один активный резерв на этот заказ, деталь и количество';
            END IF;

            UPDATE public.part_stock SET quantity = quantity - NEW.quantity
            WHERE part_id = NEW.part_id AND quantity >= NEW.quantity;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Недостаточный физический остаток';
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER update_part_stock
        AFTER INSERT OR UPDATE OR DELETE ON public.used_parts
        FOR EACH ROW EXECUTE FUNCTION public.update_part_stock();
    """)


def downgrade():
    op.execute("DROP TRIGGER update_part_stock ON public.used_parts")
    op.execute("DROP TRIGGER check_part_reservation ON public.part_reservations")
    op.execute("DROP TRIGGER guard_stock ON public.part_stock")
    op.execute("DROP FUNCTION public.update_part_stock()")
    op.execute("DROP FUNCTION public.check_part_reservation()")
    op.execute("DROP FUNCTION public.guard_stock()")
    op.execute("DROP FUNCTION public.is_warranty_valid(integer, date)")
    op.execute("DROP FUNCTION public.get_available_quantity(integer)")
    op.execute("DROP FUNCTION public.calculate_order_total(integer)")
