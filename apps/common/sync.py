"""Generic device -> server push machinery.

Every progress-path table (children, sessions, answers, rewards,
assessments) follows the same shape: the device pushes a batch of rows;
each row either lands — idempotently, via ``INSERT ... ON CONFLICT DO
UPDATE`` — or is rejected. The whole batch never hard-fails for one bad row:
a failed push is not an error state, the next sync tick just retries with
the same payload (see docs/contract/backend-map.md, "The rule everything
follows").

Hardening that lives here, once, for every table:

* **Foreign ids.** Row ids are client-generated UUIDs, so a caller could
  push an id that already belongs to somebody else's row. Upserting would
  silently overwrite it. Serializers declare ``scope_fields`` (what ties a
  row to its owner) and call :meth:`PushSerializer.reject_foreign_id`.
* **Duplicates inside one batch.** Postgres refuses to update the same row
  twice in one ``ON CONFLICT`` statement (a 500). Rows that collapse onto the
  same key are merged — the last one wins, like replaying the retries in
  order would.
* **Query count.** Existing rows are loaded once per batch and permission
  lookups are memoised in the shared serializer ``context``, instead of
  being repeated for every row.
"""

import uuid

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.children.access import can_write_child


class PushSerializer(serializers.Serializer):
    """Base for push-row serializers.

    Subclasses declare fields as usual and implement ``build_instance``,
    returning an *unsaved* model instance for ``bulk_create(update_conflicts=True)``.
    Row ids are always client-generated (UUIDv4) — the server never invents
    one, or a retried push would create a duplicate instead of updating.

    ``scope_fields`` names the model attributes that tie a row to its owner
    (``("child_id",)`` for most tables, ``("session_id", "round_index")`` for
    answers). They drive the foreign-id check and are loaded for the whole
    batch in one query.
    """

    scope_fields: tuple[str, ...] = ()

    id = serializers.UUIDField()

    @classmethod
    def prepare_batch(cls, rows, context) -> None:
        """Hook: load, in one query, whatever ``validate`` needs for the whole
        batch (e.g. the sessions its rows refer to) into ``context``."""

    def build_instance(self, validated_data):
        raise NotImplementedError

    # -- helpers shared by every subclass ------------------------------
    def existing_scope(self, row_id):
        """The stored ``scope_fields`` tuple of row ``row_id``, or ``None``."""
        return self.context.get("_existing", {}).get(row_id)

    def reject_foreign_id(self, row_id, *scope_values) -> None:
        """Reject a push whose id already exists with a different scope."""
        existing = self.existing_scope(row_id)
        if existing is not None and existing != tuple(scope_values):
            raise serializers.ValidationError({"id": ["Bu id boshqa yozuvga tegishli."]})

    def can_write(self, child_id) -> bool:
        """``can_write_child`` for the pushing user, memoised for the batch."""
        cache = self.context.setdefault("_can_write", {})
        if child_id not in cache:
            cache[child_id] = can_write_child(self.context["request"].user, child_id)
        return cache[child_id]

    def require_write(self, child_id) -> None:
        if not self.can_write(child_id):
            raise serializers.ValidationError("Bu bolani tahrirlashga ruxsat yo'q.")


def uuids_in(rows, key="id") -> set:
    """Every well-formed UUID found under ``key`` in ``rows`` (junk is skipped;
    the row serializer rejects it later)."""
    found = set()
    for row in rows:
        if not isinstance(row, dict) or key not in row:
            continue
        try:
            found.add(uuid.UUID(str(row[key])))
        except ValueError:
            continue
    return found


def _load_existing(model, serializer_class, rows) -> dict:
    """``{pk: scope tuple}`` for every already-stored row named in ``rows``."""
    fields = serializer_class.scope_fields
    ids = uuids_in(rows)
    if not fields or not ids:
        return {}
    return {
        pk: tuple(values)
        for pk, *values in model.objects.filter(pk__in=ids).values_list("pk", *fields)
    }


def _key(instance, model, fields):
    return tuple(getattr(instance, model._meta.get_field(f).attname) for f in fields)


def process_push_rows(*, serializer_class, model, rows, request, unique_fields, update_fields):
    """Validate + upsert one batch of rows for one table.

    ``rows`` must already be a list — callers are responsible for rejecting
    a malformed top-level body (not JSON, not an array) with a real error
    status before calling this. Once the shape is right, this never raises
    for a bad *row* — see module docstring.

    Returns ``{"accepted": [...], "rejected": [{"id", "errors"}]}``.
    """
    accepted = []
    rejected = []
    by_key = {}  # conflict key -> instance (last write wins)
    key_of_pk = {}  # pk -> conflict key, to catch one id used for two different rows
    # One dict for the whole batch: shared memo + the rows that already exist.
    context = {"request": request, "_existing": _load_existing(model, serializer_class, rows)}
    serializer_class.prepare_batch(rows, context)

    for row in rows:
        row_id = row.get("id") if isinstance(row, dict) else None
        serializer = serializer_class(data=row, context=context)
        if not serializer.is_valid():
            rejected.append({"id": row_id, "errors": serializer.errors})
            continue

        instance = serializer.build_instance(serializer.validated_data)
        key = _key(instance, model, unique_fields)
        if key_of_pk.setdefault(instance.pk, key) != key:
            rejected.append(
                {
                    "id": row_id,
                    "errors": {"id": ["Bir batch ichida bu id boshqa yozuvga ham ishlatilgan."]},
                }
            )
            continue
        by_key[key] = instance
        accepted.append(row_id)

    if by_key:
        model.objects.bulk_create(
            list(by_key.values()),
            update_conflicts=True,
            unique_fields=unique_fields,
            update_fields=update_fields,
        )

    return {"accepted": accepted, "rejected": rejected}


class SyncPushView(APIView):
    """POST an array of rows -> ``{"accepted": [...], "rejected": [...]}``.

    Always responds 200. Subclasses set ``row_serializer_class``, ``model``,
    ``unique_fields`` (the upsert conflict target — NOT necessarily the pk;
    see apps.progress.models.Answer) and ``update_fields``.
    """

    row_serializer_class = None
    model = None
    unique_fields = ["id"]
    update_fields = []

    def post(self, request):
        rows = request.data
        if not isinstance(rows, list):
            return Response({"detail": "Tana massiv (array) bo'lishi kerak."}, status=400)

        result = process_push_rows(
            serializer_class=self.row_serializer_class,
            model=self.model,
            rows=rows,
            request=request,
            unique_fields=self.unique_fields,
            update_fields=self.update_fields,
        )
        return Response(result, status=200)
