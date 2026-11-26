"""SQLAlchemy models for the `app` schema (Week 1, Day 4)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    REAL,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    MetaData,
    Numeric,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from analytics_agent.core.config import embedding_dim

SCHEMA = "app"
EMB_DIM = embedding_dim()

_NOW = text("now()")
_EMPTY_OBJ = text("'{}'::jsonb")
_UUID_DEFAULT = text("gen_random_uuid()")


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


def _pk_identity() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(), primary_key=True)


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_tables: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    region_scope: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )


class Run(Base):
    __tablename__ = "runs"
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=_UUID_DEFAULT
    )
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'running'"))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=_NOW
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    confidence: Mapped[float | None] = mapped_column(REAL, nullable=True)
    final_answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class RunStep(Base):
    __tablename__ = "run_steps"
    step_id: Mapped[int] = _pk_identity()
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.runs.run_id", ondelete="CASCADE"), nullable=False
    )
    node: Mapped[str] = mapped_column(Text, nullable=False)
    input: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    tokens_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=_NOW
    )


class ExecutedQuery(Base):
    __tablename__ = "executed_queries"
    query_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=_UUID_DEFAULT
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.runs.run_id", ondelete="CASCADE"), nullable=False
    )
    step_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("app.run_steps.step_id", ondelete="SET NULL"), nullable=True
    )
    sql: Mapped[str] = mapped_column(Text, nullable=False)
    validated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    validation_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    exec_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost: Mapped[float | None] = mapped_column(REAL, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class GuardrailEvent(Base):
    __tablename__ = "guardrail_events"
    __table_args__ = (
        CheckConstraint("stage IN ('input','sql','output')", name="ck_guardrail_events_stage"),
        CheckConstraint(
            "action IN ('block','redact','rewrite','flag')", name="ck_guardrail_events_action"
        ),
    )
    event_id: Mapped[int] = _pk_identity()
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.runs.run_id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[str] = mapped_column(Text, nullable=False)
    rule: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=_EMPTY_OBJ
    )
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=_NOW
    )


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected')", name="ck_approvals_status"),
    )
    approval_id: Mapped[int] = _pk_identity()
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.runs.run_id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=_EMPTY_OBJ
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    decided_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MemoryItem(Base):
    __tablename__ = "memory_items"
    memory_id: Mapped[int] = _pk_identity()
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Any] = mapped_column(Vector(EMB_DIM), nullable=False)
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=_NOW
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    chunk_id: Mapped[int] = _pk_identity()
    source: Mapped[str] = mapped_column(Text, nullable=False)
    section_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Any | None] = mapped_column(Vector(EMB_DIM), nullable=True)
    # `metadata` is reserved on declarative classes, so the attribute is `meta`.
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=_EMPTY_OBJ
    )


class TreeNode(Base):
    __tablename__ = "tree_nodes"
    node_id: Mapped[int] = _pk_identity()
    doc_id: Mapped[str] = mapped_column(Text, nullable=False)
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("app.tree_nodes.node_id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)


class GatewayUsage(Base):
    __tablename__ = "gateway_usage"
    id: Mapped[int] = _pk_identity()
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=_NOW
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    caller: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_tier: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    tokens_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    fallback_used: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class EvalCase(Base):
    __tablename__ = "eval_cases"
    case_id: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    gold_sql: Mapped[str | None] = mapped_column(Text, nullable=True)
    gold_answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    tolerance: Mapped[float | None] = mapped_column(REAL, nullable=True)
    expected_behavior: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )


class EvalRun(Base):
    __tablename__ = "eval_runs"
    eval_run_id: Mapped[int] = _pk_identity()
    git_sha: Mapped[str | None] = mapped_column(Text, nullable=True)
    system_variant: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=_NOW
    )
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=_EMPTY_OBJ)


class EvalResult(Base):
    __tablename__ = "eval_results"
    result_id: Mapped[int] = _pk_identity()
    eval_run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("app.eval_runs.eval_run_id", ondelete="CASCADE"), nullable=False
    )
    case_id: Mapped[str] = mapped_column(Text, ForeignKey("app.eval_cases.case_id"), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    exec_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    answer_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    grounded: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    retrieval_recall: Mapped[float | None] = mapped_column(REAL, nullable=True)
    guardrail_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
