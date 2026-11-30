"""Shared serializer base (docs/design.md section 11, "Inputs").

DRF ignores fields it doesn't know. We reject them instead, so a typo or an attempt to set
something like "status" fails loudly. Use StrictSerializer for every request body.
"""

from rest_framework import serializers


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({name: ["Unknown field."] for name in unknown})
        return super().to_internal_value(data)
