"""The base for every request serializer (docs/design.md section 11, "Inputs").

DRF ignores fields it doesn't know. We reject them instead, so a typo such as
"budget" for "budget_max" is a clear 400 rather than an answer that was silently
dropped, and nobody can slip in a field like "status" or "total" and hope a view
passes it through.
"""

from collections.abc import Mapping

from rest_framework import serializers


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({name: ["Unknown field."] for name in unknown})
        return super().to_internal_value(data)
