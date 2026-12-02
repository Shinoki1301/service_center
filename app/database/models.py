from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey,
    Index, Integer, Numeric, String, Text, UniqueConstraint, func
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True)
    full_name = Column(String(150), nullable=False, index=True)
    phone = Column(String(25), nullable=False, index=True)
    email = Column(String(254))
    registered_at = Column(DateTime, nullable=False, server_default=func.now())


class DeviceType(Base):
    __tablename__ = "device_types"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False, unique=True)
    description = Column(Text)


class Manufacturer(Base):
    __tablename__ = "manufacturers"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, unique=True)
    country = Column(String(80))


class DeviceModel(Base):
    __tablename__ = "device_models"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    device_type_id = Column(ForeignKey("device_types.id", ondelete="RESTRICT"), nullable=False, index=True)
    manufacturer_id = Column(ForeignKey("manufacturers.id", ondelete="RESTRICT"), nullable=False)

    __table_args__ = (
        UniqueConstraint("manufacturer_id", "device_type_id", "name"),
    )


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True)
    serial_number = Column(String(100), nullable=False, index=True)
    purchase_date = Column(Date)
    client_id = Column(ForeignKey("clients.id", ondelete="RESTRICT"), nullable=False, index=True)
    model_id = Column(ForeignKey("device_models.id", ondelete="RESTRICT"), nullable=False)

    client = relationship("Client")
    model = relationship("DeviceModel")

    __table_args__ = (
        UniqueConstraint("model_id", "serial_number"),
    )


class Master(Base):
    __tablename__ = "masters"

    id = Column(Integer, primary_key=True)
    full_name = Column(String(150), nullable=False)
    phone = Column(String(25), nullable=False)
    hired_on = Column(Date, nullable=False)
    specialization = Column(String(120), nullable=False)
    is_active = Column(Boolean, nullable=False, server_default="true")


class AppUser(Base):
    __tablename__ = "app_users"

    id = Column(Integer, primary_key=True)
    login = Column(String(63), nullable=False, unique=True)
    master_id = Column(ForeignKey("masters.id", ondelete="RESTRICT"), unique=True)


class OrderStatus(Base):
    __tablename__ = "order_statuses"

    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False, unique=True)
    description = Column(Text)


class RepairOrder(Base):
    __tablename__ = "repair_orders"

    id = Column(Integer, primary_key=True)
    order_number = Column(String(30), nullable=False, unique=True)
    device_id = Column(ForeignKey("devices.id", ondelete="RESTRICT"), nullable=False, index=True)
    responsible_master_id = Column(ForeignKey("masters.id", ondelete="RESTRICT"), index=True)
    source_warranty_id = Column(ForeignKey(
        "warranties.id", name="fk_order_source_warranty",
        ondelete="RESTRICT", use_alter=True
    ), index=True)
    received_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    planned_issue_date = Column(Date)
    issued_at = Column(DateTime, index=True)
    problem_description = Column(Text, nullable=False)
    estimated_cost = Column(Numeric(12, 2))
    agreed_cost = Column(Numeric(12, 2))
    agreed_at = Column(DateTime)

    device = relationship("Device")
    master = relationship("Master")
    source_warranty = relationship("Warranty", foreign_keys=[source_warranty_id])

    __table_args__ = (
        CheckConstraint("estimated_cost >= 0"),
        CheckConstraint("agreed_cost >= 0"),
        CheckConstraint("(agreed_cost IS NULL) = (agreed_at IS NULL)"),
        CheckConstraint("agreed_at >= received_at"),
        CheckConstraint("issued_at >= received_at"),
        CheckConstraint("issued_at >= agreed_at"),
        CheckConstraint("planned_issue_date >= CAST(received_at AS DATE)"),
    )


class StatusHistory(Base):
    __tablename__ = "status_history"

    id = Column(Integer, primary_key=True)
    order_id = Column(ForeignKey("repair_orders.id", ondelete="CASCADE"), nullable=False)
    status_id = Column(ForeignKey("order_statuses.id", ondelete="RESTRICT"), nullable=False, index=True)
    changed_by = Column(ForeignKey("app_users.id", ondelete="RESTRICT"), nullable=False, index=True)
    changed_at = Column(DateTime, nullable=False, server_default=func.now())
    comment = Column(Text)

    __table_args__ = (
        Index("ix_history_order_time", "order_id", "changed_at", "id"),
    )


class Fault(Base):
    __tablename__ = "faults"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False, unique=True)
    description = Column(Text)


class OrderFault(Base):
    __tablename__ = "order_faults"

    order_id = Column(ForeignKey("repair_orders.id", ondelete="CASCADE"), primary_key=True)
    fault_id = Column(ForeignKey("faults.id", ondelete="RESTRICT"), primary_key=True, index=True)
    diagnosis_note = Column(Text)
    confirmed = Column(Boolean, nullable=False, server_default="false")

    order = relationship("RepairOrder")
    fault = relationship("Fault")


class Service(Base):
    __tablename__ = "services"

    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    description = Column(Text)
    base_price = Column(Numeric(12, 2), nullable=False)
    standard_minutes = Column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint("base_price >= 0"),
        CheckConstraint("standard_minutes > 0"),
    )


class PerformedWork(Base):
    __tablename__ = "performed_works"

    id = Column(Integer, primary_key=True)
    order_id = Column(ForeignKey("repair_orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    service_id = Column(ForeignKey("services.id", ondelete="RESTRICT"), nullable=False, index=True)
    master_id = Column(ForeignKey("masters.id", ondelete="RESTRICT"), nullable=False, index=True)
    started_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, index=True)
    actual_cost = Column(Numeric(12, 2), nullable=False)
    comment = Column(Text)

    __table_args__ = (
        CheckConstraint("actual_cost >= 0"),
        CheckConstraint("finished_at >= started_at"),
    )


class Part(Base):
    __tablename__ = "parts"

    id = Column(Integer, primary_key=True)
    sku = Column(String(60), nullable=False, unique=True)
    name = Column(String(150), nullable=False, index=True)
    description = Column(Text)
    purchase_price = Column(Numeric(12, 2), nullable=False)

    __table_args__ = (CheckConstraint("purchase_price >= 0"),)


class PartStock(Base):
    __tablename__ = "part_stock"

    part_id = Column(ForeignKey("parts.id", ondelete="CASCADE"), primary_key=True)
    quantity = Column(Integer, nullable=False, server_default="0")
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (CheckConstraint("quantity >= 0"),)


class PartReservation(Base):
    __tablename__ = "part_reservations"

    id = Column(Integer, primary_key=True)
    order_id = Column(ForeignKey("repair_orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    part_id = Column(ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False)
    quantity = Column(Integer, nullable=False)
    reserved_at = Column(DateTime, nullable=False, server_default=func.now())
    status = Column(String(12), nullable=False, server_default="active")

    __table_args__ = (
        CheckConstraint("quantity > 0"),
        CheckConstraint("status IN ('active', 'used', 'cancelled')"),
        Index("ix_reservation_part_status", "part_id", "status"),
    )


class UsedPart(Base):
    __tablename__ = "used_parts"

    id = Column(Integer, primary_key=True)
    order_id = Column(ForeignKey("repair_orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    part_id = Column(ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)
    used_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)

    __table_args__ = (
        CheckConstraint("quantity > 0"),
        CheckConstraint("unit_price >= 0"),
    )


class Warranty(Base):
    __tablename__ = "warranties"

    id = Column(Integer, primary_key=True)
    number = Column(String(30), nullable=False, unique=True)
    order_id = Column(ForeignKey("repair_orders.id", ondelete="RESTRICT"), nullable=False, unique=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    terms = Column(Text, nullable=False)

    order = relationship("RepairOrder", foreign_keys=[order_id])

    __table_args__ = (CheckConstraint("end_date >= start_date"),)
