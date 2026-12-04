from django.contrib import admin

from .models import Category, Product, ProductImage


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "sort_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "category", "price", "stock_quantity", "status")
    list_filter = ("status", "category", "brand")
    search_fields = ("sku", "name", "brand")
    list_editable = ("price", "stock_quantity", "status")
    inlines = (ProductImageInline,)
    exclude = ("specifications",)
    prepopulated_fields = {"slug": ("name",)}


admin.site.site_header = "АвтоклиматБай · управление"
admin.site.site_title = "АвтоклиматБай"
admin.site.index_title = "Управление каталогом"
