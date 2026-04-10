from django.db import transaction
from rest_framework import serializers

from .models import Product, ProductImage


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ("id", "image", "uploaded_at")


class ProductSerializer(serializers.ModelSerializer):
    images = ProductImageSerializer(many=True, read_only=True)
    seller_username = serializers.CharField(source="seller.username", read_only=True)

    class Meta:
        model = Product
        fields = (
            "id",
            "seller_username",
            "name",
            "description",
            "price",
            "status",
            "rejection_reason",
            "images",
            "created_at",
            "updated_at",
        )


class ProductCreateSerializer(serializers.ModelSerializer):
    images = serializers.ListField(
        child=serializers.ImageField(), allow_empty=False, write_only=True
    )

    class Meta:
        model = Product
        fields = ("id", "name", "description", "price", "images")

    @transaction.atomic
    def create(self, validated_data):
        images = validated_data.pop("images")
        request = self.context["request"]
        product = Product.objects.create(seller=request.user, **validated_data)
        ProductImage.objects.bulk_create(
            [ProductImage(product=product, image=img) for img in images]
        )
        return product
