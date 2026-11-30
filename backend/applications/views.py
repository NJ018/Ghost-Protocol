from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Plan
from .serializers import PlanSerializer


@api_view(["GET"])
def plans(request):
    """The plan catalogue. Any logged-in user (DRF default: IsAuthenticated)."""
    return Response(PlanSerializer(Plan.objects.all(), many=True).data)
