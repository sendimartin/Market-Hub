from django import forms
from django.contrib.auth import get_user_model

from products.models import Product, ProductImage

User = get_user_model()


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class SellerRegisterForm(forms.ModelForm):
    password1 = forms.CharField(widget=forms.PasswordInput, min_length=8)
    password2 = forms.CharField(widget=forms.PasswordInput, min_length=8)

    class Meta:
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("username", "email", "password1", "password2"):
            self.fields[field].widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Passwords do not match.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.SELLER
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class SellerProductCreateForm(forms.Form):
    name = forms.CharField(max_length=200)
    description = forms.CharField(widget=forms.Textarea, required=False)
    price = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    images = forms.FileField(widget=MultipleFileInput(attrs={"multiple": True}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("name", "price", "images"):
            self.fields[field].widget.attrs.setdefault("class", "form-control")
        self.fields["description"].widget.attrs.setdefault("class", "form-control")

    def clean_images(self):
        images = self.files.getlist("images")
        if not images:
            raise forms.ValidationError("At least one product photo is required.")
        return images

    def save(self, *, seller):
        product = Product.objects.create(
            seller=seller,
            name=self.cleaned_data["name"],
            description=self.cleaned_data.get("description", ""),
            price=self.cleaned_data["price"],
            status=Product.Status.PENDING,
        )
        images = self.files.getlist("images")
        ProductImage.objects.bulk_create([ProductImage(product=product, image=i) for i in images])
        return product


class BuyerRegisterForm(forms.ModelForm):
    password1 = forms.CharField(widget=forms.PasswordInput, min_length=8)
    password2 = forms.CharField(widget=forms.PasswordInput, min_length=8)

    class Meta:
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("username", "email", "password1", "password2"):
            self.fields[field].widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Passwords do not match.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.BUYER
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user
