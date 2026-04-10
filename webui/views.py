from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.views.generic import CreateView, DetailView, ListView, TemplateView, View

from accounts.models import User
from orders.models import Order, ProductInquiry
from products.models import Product, ProductImage

from .forms import BuyerRegisterForm, SellerRegisterForm


def _is_market_hub_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (getattr(user, "is_superuser", False) or getattr(user, "role", None) == User.Role.ADMIN)
    )


class BuyerProductListView(ListView):
    template_name = "buyer/product_list.html"
    context_object_name = "products"
    paginate_by = 12

    def get_queryset(self):
        qs = (
            Product.objects.filter(status=Product.Status.APPROVED)
            .select_related("seller")
            .prefetch_related("images")
        )
        q = (self.request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(name__icontains=q)
        sort = (self.request.GET.get("sort") or "new").strip()
        if sort == "price_asc":
            qs = qs.order_by("price", "-created_at")
        elif sort == "price_desc":
            qs = qs.order_by("-price", "-created_at")
        else:
            qs = qs.order_by("-created_at")
        return qs


class BuyerProductDetailView(DetailView):
    template_name = "buyer/product_detail.html"
    context_object_name = "product"

    def get_queryset(self):
        return (
            Product.objects.filter(status=Product.Status.APPROVED)
            .select_related("seller")
            .prefetch_related("images")
        )


def _require_buyer(request):
    if not request.user.is_authenticated:
        return redirect("buyer_login")
    if getattr(request.user, "role", None) != User.Role.BUYER:
        raise PermissionDenied("Buyer access only.")
    return None


def _require_seller(request):
    if not request.user.is_authenticated:
        return redirect("seller_login")
    if getattr(request.user, "role", None) != User.Role.SELLER:
        raise PermissionDenied("Seller access only.")
    return None


@method_decorator(csrf_protect, name="dispatch")
class BuyerRegisterView(CreateView):
    template_name = "buyer/register.html"
    form_class = BuyerRegisterForm
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        user = form.save()
        self.object = user
        login(self.request, user)
        messages.success(self.request, "Welcome to Market Hub.")
        return redirect(self.get_success_url())


class BuyerLoginView(LoginView):
    template_name = "buyer/login.html"

    def form_valid(self, form):
        user = form.get_user()
        if getattr(user, "role", None) != User.Role.BUYER:
            raise PermissionDenied("Only buyers can log in here.")
        return super().form_valid(form)

    def get_success_url(self):
        return str(reverse_lazy("home"))


class BuyerLogoutView(View):
    def get(self, request):
        logout(request)
        return redirect("home")


class BuyerAccountView(TemplateView):
    template_name = "buyer/account.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("buyer_login")
        if getattr(request.user, "role", None) != User.Role.BUYER:
            raise PermissionDenied("Buyer access only.")
        return super().dispatch(request, *args, **kwargs)


@method_decorator(csrf_protect, name="dispatch")
class BuyerBuyView(View):
    template_name = "buyer/buy.html"

    def get(self, request, pk: int):
        gate = _require_buyer(request)
        if gate:
            return gate
        product = Product.objects.filter(pk=pk, status=Product.Status.APPROVED).select_related("seller").first()
        if not product:
            return redirect("home")
        return render(request, self.template_name, {"product": product, "errors": {}, "values": {"qty": "1"}})

    def post(self, request, pk: int):
        gate = _require_buyer(request)
        if gate:
            return gate
        product = Product.objects.filter(pk=pk, status=Product.Status.APPROVED).select_related("seller").first()
        if not product:
            return redirect("home")

        values = {
            "qty": (request.POST.get("qty") or "1").strip(),
            "name": (request.POST.get("name") or "").strip(),
            "phone": (request.POST.get("phone") or "").strip(),
            "address": (request.POST.get("address") or "").strip(),
        }
        errors = {}
        try:
            qty = int(values["qty"])
            if qty < 1:
                raise ValueError()
        except Exception:
            errors["qty"] = "Quantity must be 1 or more."
            qty = 1
        if not values["name"]:
            errors["name"] = "Name is required."
        if not values["address"]:
            errors["address"] = "Shipping address is required."

        if errors:
            return render(request, self.template_name, {"product": product, "errors": errors, "values": values}, status=400)

        unit = product.price
        total = unit * qty
        Order.objects.create(
            buyer=request.user,
            seller=product.seller,
            product=product,
            quantity=qty,
            unit_price=unit,
            total_price=total,
            shipping_name=values["name"],
            shipping_phone=values["phone"],
            shipping_address=values["address"],
        )
        messages.success(request, "Order placed! The seller will contact you.")
        return redirect("buyer_orders")


class BuyerOrdersView(TemplateView):
    template_name = "buyer/orders.html"

    def dispatch(self, request, *args, **kwargs):
        gate = _require_buyer(request)
        if gate:
            return gate
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["orders"] = (
            Order.objects.filter(buyer=self.request.user)
            .select_related("product", "seller")
            .order_by("-created_at")
        )
        return ctx


@method_decorator(csrf_protect, name="dispatch")
class BuyerInquiryCreateView(View):
    def post(self, request, pk: int):
        gate = _require_buyer(request)
        if gate:
            return gate
        product = Product.objects.filter(pk=pk, status=Product.Status.APPROVED).select_related("seller").first()
        if not product:
            return redirect("home")
        msg = (request.POST.get("message") or "").strip()
        if not msg:
            messages.error(request, "Message cannot be empty.")
            return redirect("product_detail", pk=pk)
        ProductInquiry.objects.create(product=product, seller=product.seller, buyer=request.user, message=msg)
        messages.success(request, "Message sent to the seller.")
        return redirect("product_detail", pk=pk)


@method_decorator(csrf_protect, name="dispatch")
class SellerRegisterView(CreateView):
    template_name = "seller/register.html"
    form_class = SellerRegisterForm
    success_url = reverse_lazy("seller_dashboard")

    def form_valid(self, form):
        user = form.save()
        self.object = user
        login(self.request, user)
        messages.success(self.request, "Account created. You can now upload products for approval.")
        return redirect(self.get_success_url())


class SellerLoginView(LoginView):
    template_name = "seller/login.html"

    def form_valid(self, form):
        user = form.get_user()
        if getattr(user, "role", None) != User.Role.SELLER:
            raise PermissionDenied("Only sellers can log in here.")
        return super().form_valid(form)

    def get_success_url(self):
        return str(reverse_lazy("seller_dashboard"))


class SellerLogoutView(View):
    def get(self, request):
        logout(request)
        return redirect("home")


class SellerDashboardView(TemplateView):
    template_name = "seller/dashboard.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("seller_login")
        if getattr(request.user, "role", None) != User.Role.SELLER:
            raise PermissionDenied("Seller access only.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        qs = (
            Product.objects.filter(seller=self.request.user)
            .prefetch_related(Prefetch("images", queryset=ProductImage.objects.all()))
            .order_by("-created_at")
        )
        ctx["products"] = qs
        ctx["orders_count"] = Order.objects.filter(seller=self.request.user, status=Order.Status.PLACED).count()
        ctx["inquiries_count"] = ProductInquiry.objects.filter(seller=self.request.user).count()
        return ctx


class SellerOrdersView(TemplateView):
    template_name = "seller/orders.html"

    def dispatch(self, request, *args, **kwargs):
        gate = _require_seller(request)
        if gate:
            return gate
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["orders"] = (
            Order.objects.filter(seller=self.request.user)
            .select_related("product", "buyer")
            .order_by("-created_at")
        )
        return ctx


class SellerInquiriesView(TemplateView):
    template_name = "seller/inquiries.html"

    def dispatch(self, request, *args, **kwargs):
        gate = _require_seller(request)
        if gate:
            return gate
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["inquiries"] = (
            ProductInquiry.objects.filter(seller=self.request.user)
            .select_related("product", "buyer")
            .order_by("-created_at")
        )
        return ctx


@method_decorator(csrf_protect, name="dispatch")
class SellerProductCreateView(View):
    template_name = "seller/product_create.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("seller_login")
        if getattr(request.user, "role", None) != User.Role.SELLER:
            raise PermissionDenied("Seller access only.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        return render(request, self.template_name, {"errors": {}, "values": {}})

    def post(self, request):
        values = {
            "name": (request.POST.get("name") or "").strip(),
            "description": (request.POST.get("description") or "").strip(),
            "price": (request.POST.get("price") or "").strip(),
        }
        images = request.FILES.getlist("images")

        errors = {}
        if not values["name"]:
            errors["name"] = "Name is required."
        if not values["price"]:
            errors["price"] = "Price is required."
        if not images:
            errors["images"] = "At least one product photo is required."

        if errors:
            return render(request, self.template_name, {"errors": errors, "values": values}, status=400)

        product = Product.objects.create(
            seller=request.user,
            name=values["name"],
            description=values["description"],
            price=values["price"],
            status=Product.Status.PENDING,
        )
        ProductImage.objects.bulk_create([ProductImage(product=product, image=i) for i in images])

        messages.success(request, f"Product '{product.name}' submitted for approval.")
        return redirect("seller_dashboard")


class AdminLoginView(LoginView):
    template_name = "adminhub/login.html"

    def form_valid(self, form):
        user = form.get_user()
        if not _is_market_hub_admin(user):
            raise PermissionDenied("Admin access only.")
        return super().form_valid(form)

    def get_success_url(self):
        return str(reverse_lazy("adminhub_dashboard"))


class AdminLogoutView(View):
    def get(self, request):
        logout(request)
        return redirect("home")


class AdminDashboardView(TemplateView):
    template_name = "adminhub/dashboard.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("adminhub_login")
        if not _is_market_hub_admin(request.user):
            raise PermissionDenied("Admin access only.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        pending = (
            Product.objects.filter(status=Product.Status.PENDING)
            .select_related("seller")
            .prefetch_related("images")
            .order_by("-created_at")
        )
        ctx["pending_products"] = pending
        return ctx


@method_decorator(csrf_protect, name="dispatch")
class AdminApproveProductView(View):
    def post(self, request, pk: int):
        if not _is_market_hub_admin(request.user):
            raise PermissionDenied("Admin access only.")
        product = Product.objects.get(pk=pk)
        product.status = Product.Status.APPROVED
        product.rejection_reason = ""
        product.save(update_fields=["status", "rejection_reason", "updated_at"])
        messages.success(request, f"Approved '{product.name}'.")
        return redirect("adminhub_dashboard")


@method_decorator(csrf_protect, name="dispatch")
class AdminRejectProductView(View):
    def post(self, request, pk: int):
        if not _is_market_hub_admin(request.user):
            raise PermissionDenied("Admin access only.")
        product = Product.objects.get(pk=pk)
        reason = (request.POST.get("reason") or "").strip()
        product.status = Product.Status.REJECTED
        product.rejection_reason = reason
        product.save(update_fields=["status", "rejection_reason", "updated_at"])
        messages.success(request, f"Rejected '{product.name}'.")
        return redirect("adminhub_dashboard")
