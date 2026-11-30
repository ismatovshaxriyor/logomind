"""Generic device -> server push machinery.

Every progress-path table (children, sessions, answers, rewards,
assessments) follows the same shape: the device pushes a batch of rows;
each row either lands — idempotently, via ``INSERT ... ON CONFLICT DO
UPDATE`` — or is rejected. The whole batch never hard-fails for one bad row:
a failed push is not an error state, the next sync tick just retries with
the same payload (see docs/contract/backend-map.md, "The rule everything follows").
"""

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView


class PushSerializer(serializers.Serializer):
    """Base for push-row serializers.

    Subclasses declare fields as usual and implement ``build_instance``,
    returning an *unsaved* model instance for ``bulk_create(update_conflicts=True)``.
    Row ids are always client-generated (UUIDv4) — the server never invents
    one, or a retried push would create a duplicate instead of updating.
    """

    id = serializers.UUIDField()

    def build_instance(self, validated_data):
        raise NotImplementedError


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
    instances = []

    for row in rows:
        row_id = row.get("id") if isinstance(row, dict) else None
        serializer = serializer_class(data=row, context={"request": request})
        if serializer.is_valid():
            instances.append(serializer.build_instance(serializer.validated_data))
            accepted.append(row_id)
        else:
            rejected.append({"id": row_id, "errors": serializer.errors})

    if instances:
        model.objects.bulk_create(
            instances,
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
