from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsAdminRole, IsSellerRole

from .models import Product
from .serializers import ProductCreateSerializer, ProductSerializer


class ProductViewSet(
    mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    queryset = Product.objects.select_related("seller").prefetch_related("images").all()

    def get_serializer_class(self):
        if self.action == "create":
            return ProductCreateSerializer
        return ProductSerializer

    def get_permissions(self):
        if self.action in ("create", "mine"):
            return [permissions.IsAuthenticated(), IsSellerRole()]
        if self.action in ("pending", "approve", "reject"):
            return [permissions.IsAuthenticated(), IsAdminRole()]
        return [permissions.AllowAny()]

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset().filter(status=Product.Status.APPROVED).order_by("-created_at")
        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(ProductSerializer(page, many=True).data)
        return Response(ProductSerializer(qs, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        product = self.get_object()
        if product.status == Product.Status.APPROVED:
            return Response(ProductSerializer(product).data)
        user = request.user
        if user.is_authenticated and (getattr(user, "role", None) == "admin" or product.seller_id == user.id):
            return Response(ProductSerializer(product).data)
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

    def perform_create(self, serializer):
        serializer.save()

    @action(detail=False, methods=["get"], url_path="mine")
    def mine(self, request):
        qs = self.get_queryset().filter(seller=request.user).order_by("-created_at")
        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(ProductSerializer(page, many=True).data)
        return Response(ProductSerializer(qs, many=True).data)

    @action(detail=False, methods=["get"], url_path="pending")
    def pending(self, request):
        qs = self.get_queryset().filter(status=Product.Status.PENDING).order_by("-created_at")
        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(ProductSerializer(page, many=True).data)
        return Response(ProductSerializer(qs, many=True).data)

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, pk=None):
        product = self.get_object()
        product.status = Product.Status.APPROVED
        product.rejection_reason = ""
        product.save(update_fields=["status", "rejection_reason", "updated_at"])
        return Response(ProductSerializer(product).data)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        product = self.get_object()
        reason = request.data.get("reason", "") or ""
        product.status = Product.Status.REJECTED
        product.rejection_reason = reason.strip()
        product.save(update_fields=["status", "rejection_reason", "updated_at"])
        return Response(ProductSerializer(product).data)
from django.shortcuts import render

# Create your views here.
