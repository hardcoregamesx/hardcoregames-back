import glob
import os
from datetime import date, timedelta
import threading
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin import SimpleListFilter
from django.core.cache import cache
from django import forms
from django.db import models
from django.db.models import Sum
from django.utils import timezone
from django.urls import reverse, path
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.shortcuts import redirect, get_object_or_404, render

from products.accountProductForm import AccountProductForm, FileForm
from products.formProducts import ProductsFormCreate
from products.managePriceFile import ManegePricesFile
from products.models import ProductChange, Products, ProductsType, SaleDetail, ProductAccounts, Files, GameDetail, Consoles, \
    TypeGames, VariablesSistema, Licenses, TypeAccounts, Coupon, CouponRule, CouponRedemption, ProductoDestacado, \
    GameDetailInventario, ProductAlias, CouponPurgeLog, ProductoOfertaSemana, PaymentPlan, PaymentInstallment, Aliado
from django.contrib.admin import DateFieldListFilter
from products.UpdateProductForm import UpdateProductForm
@admin.action(description="Update price and other fields")
def update_game_detail(admin_model, request, queryset):
    if 'apply' in request.POST:
        product = request.POST.get('producto')
        console = request.POST.get('consola')
        licencia = request.POST.get('licencia')
        new_price = request.POST.get('precio')

        # Filter and update the GameDetail objects based on producto, consola, and licencia
        game_details = queryset.filter(
            producto=product,
            consola=console,
            licencia=licencia
        )

        updated_count = game_details.update(
            precio=new_price,
        )
        messages.success(request, f"Successfully updated {updated_count} game details.")
        return None


class CloseToExp(SimpleListFilter):
    title = "proximos a vencer"  # a label for our filter
    parameter_name = "days"  # you can put anything here

    def lookups(self, request, model_admin):
        return [
            ("5", "5 dias"),
            ("15", "15 dias"),
        ]

    def queryset(self, request, queryset):
        if self.value():
            today = date.today()
            return queryset.filter(fecha_vencimiento__range=(today, today + timedelta(days=int(self.value()))))


class ProductsAdminForm(forms.ModelForm):
    alias = forms.CharField(
        required=False,
        label='Alias',
        help_text='Nombres alternativos del producto, separados por comas. Ej: GTA 5, GTA V, Grand Theft Auto 5',
        widget=forms.TextInput(attrs={'size': 100}),
    )

    class Meta:
        model = Products
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            existentes = ProductAlias.objects.filter(producto=self.instance).values_list('alias', flat=True)
            self.fields['alias'].initial = ', '.join(existentes)


class ProductsAdmin(admin.ModelAdmin):
    form = ProductsAdminForm


    list_display = ('id_product','title','stock_primaries', 'price_primaries',
                    'stock_secondaries', 'price_secondaries',
                    'stock_codes', 'price_codes',
                    'stock_pc', 'price_pc', 'console', 'duration_days', 'fecha_lanzamiento')

    @staticmethod
    def product_id(obj):
        price_codes = (
            GameDetail.objects.filter(
                licencia__id_license=1,
                producto__id_product=obj.id_product,
                stock__gt = 0
            )
            .first())
        return price_codes.id_game_detail if price_codes is not None else None

    @staticmethod
    def stock_primaries(obj):
        return (
                GameDetail.objects.filter(
                    licencia__id_license=1,
                    producto__id_product=obj.id_product,
                    stock__gt = 0
                )
                .aggregate(total_stock=Sum('stock'))['total_stock'] or 0)

    @staticmethod
    def stock_secondaries(obj):
        return (
                GameDetail.objects.filter(
                    licencia__id_license=2,
                    producto__id_product=obj.id_product,
                    stock__gt = 0
                )
                .aggregate(total_stock=Sum('stock'))['total_stock'] or 0
        )

    @staticmethod
    def stock_codes(obj):
        return (
                GameDetail.objects.filter(
                    licencia__id_license=3,
                    producto__id_product=obj.id_product
                )
                .aggregate(total_stock=Sum('stock'))['total_stock'] or 0
        )


    @staticmethod
    def stock_pc(obj):
        return (
                GameDetail.objects.filter(
                    licencia__id_license=4,
                    producto__id_product=obj.id_product,
                )
                .aggregate(total_stock=Sum('stock'))['total_stock'] or 0
        )

    @staticmethod
    def price_primaries(obj):
        inventory_primary = (
            GameDetail.objects.filter(
                licencia__id_license=1,
                producto__id_product=obj.id_product
            ).first()
        )
        if inventory_primary is None:
            return None
        url = f"/admin/products/gamedetail/{inventory_primary.id_game_detail}/change/"
        return format_html(
            '<a href="{}" target="_blank">{}</a>',
            url,
            inventory_primary.precio
        )

    @staticmethod
    def price_secondaries(obj):
        inventory_secondary = (
            GameDetail.objects.filter(
                licencia__id_license=2,
                producto__id_product=obj.id_product
            ).first()
        )
        if inventory_secondary is None:
            return None
        url = f"/admin/products/gamedetail/{inventory_secondary.id_game_detail}/change/"
        return format_html(
            '<a href="{}" target="_blank">{}</a>',
            url,
            inventory_secondary.precio
        )
    @staticmethod
    def price_codes(obj):
        inventory_codes = (
            GameDetail.objects.filter(
                licencia__id_license=3,
                producto__id_product=obj.id_product
            ).first()
        )
        if inventory_codes is None:
            return None
        url = f"/admin/products/gamedetail/{inventory_codes.id_game_detail}/change/"
        return format_html(
            '<a href="{}" target="_blank">{}</a>',
            url,
            inventory_codes.precio
        )

    @staticmethod
    def price_pc(obj):
        inventory_pc = (
            GameDetail.objects.filter(
                licencia__id_license=4,
                producto__id_product=obj.id_product
            ).first()
        )
        if inventory_pc is None:
            return None
        url = f"/admin/products/gamedetail/{inventory_pc.id_game_detail}/change/"
        return format_html(
            '<a href="{}" target="_blank">{}</a>',
            url,
            inventory_pc.precio
        )

    @staticmethod
    def console(obj):
        # Muestra la(s) plataforma(s) elegidas en el panel de admin
        # (Products.consola) en vez de inferirlas del inventario cargado
        # (GameDetail.consola). El inventario puede quedar mal etiquetado
        # (ej. la subida de Excel de Xbox fuerza consola=Xbox en varias
        # columnas sin importar la plataforma real del producto), pero eso
        # es un tema de datos internos de stock/checkout que no se toca
        # aqui: esta columna es solo visual, para que el admin vea la
        # plataforma que el mismo configuro para el producto.
        platforms = obj.consola.all()
        return ", ".join(str(c) for c in platforms) if platforms else None

    @staticmethod
    def duration_days(obj):
        game_inventory = (
            GameDetail.objects.filter(
                producto__id_product=obj.id_product
            ).distinct('duracion_dias_alquiler')
        )
        return ", ".join(str(result.duracion_dias_alquiler) for result in game_inventory) \
            if game_inventory is not None else None
    list_per_page = 15
    search_fields = ['title',]
    list_filter = ["consola",]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        raw = form.cleaned_data.get('alias', '') if hasattr(form, 'cleaned_data') else ''
        aliases_nuevos = set(a.strip() for a in raw.split(',') if a.strip())

        existentes_qs = ProductAlias.objects.filter(producto=obj)
        aliases_existentes = set(existentes_qs.values_list('alias', flat=True))

        a_borrar = aliases_existentes - aliases_nuevos
        if a_borrar:
            existentes_qs.filter(alias__in=a_borrar).delete()

        a_crear = aliases_nuevos - aliases_existentes
        for alias_texto in a_crear:
            ProductAlias.objects.create(producto=obj, alias=alias_texto)

class PaymentAdmin(admin.ModelAdmin):
    list_display = ['pk', 'description']


class ProductsTypeAdmin(admin.ModelAdmin):
    list_display = ['pk', 'description']


class ConsolesAdmin(admin.ModelAdmin):
    list_display = ['pk', 'descripcion', 'estado']
    search_fields = ['producto__title',]

class TypeGamesAdmin(admin.ModelAdmin):
    list_display = ['id_type_game', 'descripcion']


class TypeAccountsAdmin(admin.ModelAdmin):
    list_display = ['id_type_account', 'descripcion']


class LicencesAdmin(admin.ModelAdmin):
    list_display = ['id_license', 'descripcion']

class GameDetailAdmin(admin.ModelAdmin):
    @staticmethod
    def has_module_permission(request):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('producto', 'consola', 'licencia', 'cuenta')

    def get_search_results(self, request, queryset, search_term):
        queryset, use_distinct = super().get_search_results(request, queryset, search_term)
        if request.GET.get('field_name') != 'game_details':
            queryset = queryset.filter(stock__gt=0, precio__gt=0,)
        return queryset, use_distinct

    def product(obj):
        url = reverse('admin:products_products_change', args=[obj.producto.id_product])
        return format_html(u'<a href="{}" style="margin-right:100px">{}</a>',
                           url, obj.producto.title)

    @staticmethod
    def save_model(request, obj, form, change):
        product = int(request.POST.get('producto'))
        license = int(request.POST.get('licencia'))
        new_duration = int(request.POST.get('duracion_dias_alquiler'))

        if not change or not obj.pk:
            obj.save()
            cache.clear()
            return

        # obj ya trae los valores nuevos del form aplicados en memoria, pero
        # todavia no se guardo nada en la fila que abrio este change form
        # (este metodo nunca llama a obj.save()): la fila en BD sigue con
        # los valores viejos, asi que la leemos de nuevo para saber a que
        # grupo (producto+licencia+duracion) pertenecia antes del cambio.
        old_duration = GameDetail.objects.get(pk=obj.pk).duracion_dias_alquiler

        game_details = GameDetail.objects.filter(
            producto=product,
            licencia=license,
            duracion_dias_alquiler=old_duration
        )

        update_fields = {}
        if new_duration != old_duration:
            update_fields['duracion_dias_alquiler'] = new_duration
        new_price = request.POST.get('precio')
        price_off = request.POST.get('precio_descuento')
        if new_price:
            update_fields['precio'] = new_price
        if price_off:
            update_fields['precio_descuento'] = price_off

        # Cuotas y reserva (ver docs/cuotas-y-reserva.md §4.2). Checkboxes no
        # aparecen en POST cuando quedan destildados, por eso se leen con
        # 'in request.POST' en vez de .get(...) -- igual que el resto de este
        # metodo, se propagan al mismo grupo producto+licencia+duracion que
        # ya comparte precio/precio_descuento.
        update_fields['cuotas_activas'] = 'cuotas_activas' in request.POST
        update_fields['reserva_activa'] = 'reserva_activa' in request.POST
        num_cuotas = request.POST.get('num_cuotas')
        if num_cuotas:
            update_fields['num_cuotas'] = num_cuotas
        valor_cuota = request.POST.get('valor_cuota')
        if valor_cuota:
            update_fields['valor_cuota'] = valor_cuota
        update_fields['cuota_inicial'] = request.POST.get('cuota_inicial') or None
        monto_reserva = request.POST.get('monto_reserva')
        if monto_reserva:
            update_fields['monto_reserva'] = monto_reserva

        if update_fields:
            game_details.update(**update_fields)

        cache.clear()
        messages.success(request, f"Successfully updated game details.")
        return

    @staticmethod
    def response_change(request, obj):
        return redirect('/admin/products/products/')

    @admin.display(description='Nombre de cuenta')
    def account_name(self, obj):
        if obj.cuenta:
            url = reverse('admin:products_productaccounts_change', args=[obj.cuenta.id_product_accounts])
            return format_html('<a href="{}" target="_blank">{}</a>', url, obj.cuenta.cuenta)
        return '—'

    @admin.display(description='Contraseña')
    def account_password(self, obj):
        if obj.cuenta and obj.cuenta.password:
            return obj.cuenta.password
        return '—'

    @admin.display(description='Stock disponible')
    def account_stock(self, obj):
        return obj.stock

    @admin.display(description='')
    def cuentas_disponibles(self, obj):
        """Todas las cuentas con stock > 0 de este producto (todas las
        licencias y consolas). La fila que se edita va resaltada."""
        if not obj or not obj.pk or not obj.producto_id:
            return '—'
        filas = list(
            GameDetail.objects.filter(
                producto_id=obj.producto_id, stock__gt=0, cuenta__isnull=False,
            )
            .select_related('cuenta', 'cuenta__tipo_cuenta', 'consola', 'licencia')
            .order_by('licencia_id', 'consola_id', 'cuenta__cuenta', 'id_game_detail')
        )
        if not filas:
            return 'No hay cuentas con stock disponible para este producto.'
        th = 'style="text-align:left;padding:6px 10px;border-bottom:2px solid #ccc;white-space:nowrap;"'
        td = 'style="padding:6px 10px;border-bottom:1px solid #eee;white-space:nowrap;"'
        filas_html = []
        for gd in filas:
            c = gd.cuenta
            url = reverse('admin:products_productaccounts_change', args=[c.id_product_accounts])
            bg = 'background:#fff8d6;' if gd.pk == obj.pk else ''
            filas_html.append(format_html(
                '<tr style="{}"><td {}>{}</td><td {}>{}</td><td {}><a href="{}" target="_blank">{}</a></td>'
                '<td {}>{}</td><td {}>{}</td><td {}>{}</td><td {}>{}</td><td {}>{}</td><td {}><b>{}</b></td></tr>',
                bg, mark_safe(td), gd.licencia or '—', mark_safe(td), gd.consola or '—',
                mark_safe(td), url, c.cuenta,
                mark_safe(td), c.password or '—', mark_safe(td), c.tipo_cuenta,
                mark_safe(td), 'Sí' if c.activa else 'No',
                mark_safe(td), c.dias_duracion if c.dias_duracion is not None else '—',
                mark_safe(td), c.codigo_seguridad or '—', mark_safe(td), gd.stock,
            ))
        total = sum(gd.stock for gd in filas)
        heads = ''.join(
            f'<th {th}>{h}</th>' for h in
            ('Licencia', 'Consola', 'Cuenta', 'Contraseña', 'Tipo', 'Activa', 'Días', 'Código seguridad', 'Stock')
        )
        return format_html(
            '<div style="overflow-x:auto;width:100%;"><table style="border-collapse:collapse;width:100%;">'
            '<thead><tr>{}</tr></thead><tbody>{}</tbody></table></div>'
            '<p style="margin-top:8px;"><b>{} cuenta(s) · stock total: {}</b> (la fila que editas va resaltada)</p>',
            mark_safe(heads), mark_safe(''.join(filas_html)), len(filas), total,
        )

    product.short_description = 'Producto'
    search_fields = ['producto__title', 'producto__id_product', 'cuenta__cuenta']
    list_filter = ["consola", 'licencia']
    form = UpdateProductForm
    list_display = ('consola', 'licencia', 'precio')
    actions = [update_game_detail]
    list_per_page = 10
    readonly_fields = ('account_name', 'account_password', 'account_stock', 'cuentas_disponibles')
    fieldsets = (
        (None, {
            'fields': ('producto', 'licencia', 'precio', 'precio_descuento', 'duracion_dias_alquiler'),
        }),
        ('Información de Cuenta', {
            'fields': ('cuentas_disponibles',),
            'description': 'Todas las cuentas con stock disponible para este producto y licencia.',
        }),
        ('Cuotas y reserva', {
            'fields': ('cuotas_activas', 'num_cuotas', 'valor_cuota', 'cuota_inicial',
                      'reserva_activa', 'monto_reserva'),
            'description': (
                'Cuotas: solo aplica a licencia Primaria o Secundaria, nunca a keys/códigos. '
                'Si "Cuota inicial" queda vacío, la inicial vale igual que las demás cuotas. '
                'Reserva: solo se puede activar si el producto (arriba) tiene una fecha de '
                'lanzamiento futura -- ver el campo "Fecha de lanzamiento" en Productos.'
            ),
        }),
    )

class SalesAdmin(admin.ModelAdmin):
    list_display = ['id_sale', 'date_sale', 'status_sale', 'amount', 'status_sale', 'payment_id', 'user_id']


class FilesAdmin(admin.ModelAdmin):
    list_display = ['archivo', 'procesado', 'resultado_corto']
    readonly_fields = ['procesado', 'resultado']
    form = FileForm

    def resultado_corto(self, obj):
        if not obj.resultado:
            return '-'
        return (obj.resultado[:120] + '...') if len(obj.resultado) > 120 else obj.resultado
    resultado_corto.short_description = 'Resultado'

    def save_model(self, request, obj, form, change):
        for filename in glob.glob(settings.STATIC_URL_FILES + '*.xlsx'):
            os.remove(filename)
        Files.objects.all().delete()
        super().save_model(request, obj, form, change)

        threading.Thread(target=ManegePricesFile, kwargs={'files_id': obj.pk}, daemon=True).start()

        self.message_user(
            request,
            "El archivo fue subido. El procesamiento se está ejecutando en segundo plano. "
            "Actualiza esta lista en unos segundos para ver el resultado (cuántas cuentas se crearon y si hubo errores)."
        )
FESTIVE_THEME_CHOICES = [
    ('none', 'Sin decoración (sitio normal)'),
    ('halloween', '🎃 Halloween'),
    ('navidad', '🎄 Navidad'),
    ('gta6', '🌴 GTA VI (Vice City)'),
    ('blackfriday', '🖤 Black Friday'),
    ('metroid', '🟣 Metroid Ravenous (preventa)'),
]


class SystemVariablesForm(forms.ModelForm):
    class Meta:
        model = VariablesSistema
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Para la variable del tema festivo el valor es un desplegable (el
        # "switch"), no texto libre: evita typos que dejarían el sitio sin tema.
        if self.instance and self.instance.nombre_variable == 'tema_festivo':
            self.fields['valor'] = forms.ChoiceField(
                choices=FESTIVE_THEME_CHOICES,
                label='Tema festivo del sitio',
                help_text='Se aplica a hardcoregames.co y a todas las landings en ~1 minuto. '
                          '"Sin decoración" lo apaga. El campo "estado" también lo apaga si está desmarcado.',
            )


class SystemVariablesAdmin(admin.ModelAdmin):
    form = SystemVariablesForm
    list_display = ['nombre_variable', 'descripcion', 'valor', 'url', 'estado']

    def changelist_view(self, request, extra_context=None):
        # Garantiza que el switch exista aunque nadie lo haya creado a mano.
        VariablesSistema.objects.get_or_create(
            nombre_variable='tema_festivo',
            defaults={
                'descripcion': 'SWITCH: tema festivo del sitio (none / halloween / navidad / gta6 / blackfriday / metroid)',
                'valor': 'none',
                'estado': True,
            },
        )
        return super().changelist_view(request, extra_context)


class GameDetailStockInline(admin.TabularInline):
    """
    Muestra, dentro de cada cuenta, todas sus combinaciones de
    producto/licencia/consola con el stock editable en línea — para no
    tener que ir a la base de datos a averiguar qué cuenta tiene stock
    disponible antes de una venta manual.
    """
    model = GameDetail
    fk_name = 'cuenta'
    extra = 0
    can_delete = False
    fields = ('col_producto', 'col_licencia', 'col_consola', 'precio', 'stock')
    readonly_fields = ('col_producto', 'col_licencia', 'col_consola', 'precio')
    verbose_name = 'combinación de stock'
    verbose_name_plural = 'Stock por combinación (producto / licencia / consola)'

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description='Producto')
    def col_producto(self, obj):
        return obj.producto.title if obj.producto else '—'

    @admin.display(description='Licencia')
    def col_licencia(self, obj):
        return str(obj.licencia) if obj.licencia else '—'

    @admin.display(description='Consola')
    def col_consola(self, obj):
        return obj.consola or '—'


class ProductAccountsAdmin(admin.ModelAdmin):
    list_display = ['cuenta', 'password', 'activa', 'tipo_cuenta', 'dias_duracion', 'codigo_seguridad', 'stock_total']
    form = AccountProductForm
    search_fields = ['cuenta',]
    list_filter = ["tipo_cuenta",]
    list_per_page = 10
    inlines = [GameDetailStockInline]
    readonly_fields = ('agregar_combinacion_faltante',)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_stock_total=Sum('gamedetail__stock'))

    @admin.display(description='Stock total', ordering='_stock_total')
    def stock_total(self, obj):
        total = obj._stock_total or 0
        color = '#c62828' if total == 0 else '#2e7d32'
        return format_html('<span style="color:{};font-weight:bold;">{}</span>', color, total)

    @staticmethod
    def _productos_de_cuenta(cuenta):
        return (
            GameDetail.objects.filter(cuenta=cuenta)
            .exclude(producto__isnull=True)
            .values_list('producto_id', flat=True)
            .distinct()
        )

    @staticmethod
    def _combos_existentes(cuenta):
        return set(
            GameDetail.objects.filter(cuenta=cuenta)
            .exclude(producto__isnull=True)
            .exclude(consola__isnull=True)
            .exclude(licencia__isnull=True)
            .values_list('producto_id', 'consola_id', 'licencia_id')
        )

    @classmethod
    def _combos_faltantes(cls, cuenta):
        """Para cada producto que esta cuenta ya vende, cruza las consolas
        para las que el producto está listado (Products.consola) con todas
        las licencias del catálogo, y devuelve las combinaciones que a esta
        cuenta todavía le faltan. La licencia 'Pc' solo se ofrece junto con
        la consola 'Pc' (así se usa en todo el catálogo hoy); el resto de
        licencias se ofrecen para cualquier consola del producto."""
        existentes = cls._combos_existentes(cuenta)
        licencias = list(Licenses.objects.all())
        faltantes = []
        productos = Products.objects.filter(id_product__in=cls._productos_de_cuenta(cuenta)).prefetch_related('consola')
        for producto in productos:
            for consola in producto.consola.all():
                for licencia in licencias:
                    if licencia.descripcion == 'Pc' and consola.descripcion != 'Pc':
                        continue
                    combo = (producto.id_product, consola.id_console, licencia.id_license)
                    if combo not in existentes:
                        faltantes.append(combo)
        return faltantes

    @staticmethod
    def _precio_referencia(producto_id, consola_id, licencia_id):
        """Toma el precio de esa misma combinación (producto/consola/licencia)
        ya existente en cualquier otra cuenta como referencia."""
        return (
            GameDetail.objects.filter(
                producto_id=producto_id, consola_id=consola_id, licencia_id=licencia_id, precio__gt=0,
            )
            .order_by('-id_game_detail')
            .first()
        )

    @admin.display(description='Agregar combinación faltante')
    def agregar_combinacion_faltante(self, obj):
        if not obj or not obj.pk:
            return '—'
        if not self._combos_faltantes(obj):
            return 'Esta cuenta ya tiene todas las combinaciones posibles (consola × licencia) de sus productos.'
        url = reverse('admin:products_productaccounts_agregar_combinacion', args=[obj.pk])
        return format_html('<a class="button" href="{}">+ Agregar combinación faltante</a>', url)

    def get_urls(self):
        return [
            path(
                '<int:object_id>/agregar-combinacion/',
                self.admin_site.admin_view(self.agregar_combinacion_view),
                name='products_productaccounts_agregar_combinacion',
            ),
        ] + super().get_urls()

    def agregar_combinacion_view(self, request, object_id):
        cuenta = get_object_or_404(ProductAccounts, pk=object_id)
        combos = self._combos_faltantes(cuenta)

        filas = []
        for producto_id, consola_id, licencia_id in combos:
            producto = Products.objects.filter(id_product=producto_id).first()
            consola = Consoles.objects.filter(id_console=consola_id).first()
            licencia = Licenses.objects.filter(id_license=licencia_id).first()
            referencia = self._precio_referencia(producto_id, consola_id, licencia_id)
            filas.append({
                'producto_id': producto_id,
                'consola_id': consola_id,
                'licencia_id': licencia_id,
                'clave': f"{producto_id}_{consola_id}_{licencia_id}",
                'producto': producto.title if producto else producto_id,
                'consola': consola.descripcion if consola else consola_id,
                'licencia': licencia.descripcion if licencia else licencia_id,
                'referencia': referencia,
            })
        filas.sort(key=lambda f: (f['producto'], f['consola'], f['licencia']))

        if request.method == 'POST':
            creadas = []
            sin_precio = []
            for fila in filas:
                clave = fila['clave']
                stock_raw = request.POST.get(f"stock_{clave}", '').strip()
                if not stock_raw:
                    continue
                try:
                    stock = int(stock_raw)
                except ValueError:
                    continue
                if stock <= 0:
                    continue

                referencia = fila['referencia']
                if referencia is not None:
                    precio = referencia.precio
                    precio_descuento = referencia.precio_descuento
                    duracion_dias_alquiler = referencia.duracion_dias_alquiler
                else:
                    precio_raw = request.POST.get(f"precio_{clave}", '').strip()
                    try:
                        precio = int(precio_raw)
                    except ValueError:
                        precio = 0
                    if precio <= 0:
                        sin_precio.append(f"{fila['producto']} ({fila['consola']} / {fila['licencia']})")
                        continue
                    precio_descuento = 0
                    duracion_dias_alquiler = None

                GameDetail.objects.create(
                    producto_id=fila['producto_id'],
                    consola_id=fila['consola_id'],
                    licencia_id=fila['licencia_id'],
                    cuenta=cuenta,
                    duracion_dias_alquiler=duracion_dias_alquiler,
                    stock=stock,
                    precio=precio,
                    precio_descuento=precio_descuento,
                )
                creadas.append(f"{fila['producto']} ({fila['consola']} / {fila['licencia']}) — stock {stock}, precio {precio}")

            if creadas:
                cache.clear()
                messages.success(request, f"Combinación agregada: {', '.join(creadas)}.")
            if sin_precio:
                messages.warning(
                    request,
                    f"No se pudo agregar (falta un precio válido) para: {', '.join(sin_precio)}.",
                )
            if not creadas and not sin_precio:
                messages.info(request, "No se ingresó stock para ninguna combinación, no se creó nada.")
            return redirect(reverse('admin:products_productaccounts_change', args=[object_id]))

        context = {
            **self.admin_site.each_context(request),
            'title': f'Agregar combinación faltante — {cuenta.cuenta}',
            'cuenta': cuenta,
            'filas': filas,
            'opts': self.model._meta,
        }
        return render(request, 'admin/products/productaccounts/agregar_combinacion.html', context)

class SalesDetailAdmin(admin.ModelAdmin):
    def producto(obj):
        url = reverse('admin:products_products_change', args=[obj.producto.id_product])
        return format_html(u'<a href="{}" style="margin-right:100px">{}</a>',
                           url, obj.producto.title)

    def cuenta(obj):
        url = reverse('admin:products_productaccounts_change', args=[obj.cuenta.id_product_accounts])
        return format_html(u'<a href="{}" style="margin-right:100px">{}</a>',
                           url, obj.cuenta.cuenta)

    def password(self, obj):
        return obj.cuenta.password

    list_display = ["pk", producto, "combinacion", "fecha_venta", "fecha_vencimiento", cuenta,
                    "password", "usuario"]
    list_filter = [CloseToExp, ("fecha_venta", DateFieldListFilter),]

    @admin.action(description='Enviar mensaje de renovación')
    def send_email_renovation(self, request, queryset):
        for sale in queryset:
            print(sale)
        messages.add_message(request, messages.INFO, 'Mensaje enviado exitosamente')

    actions = ['send_email_renovation', 'crear_cambio_producto']
    search_fields = ["usuario__email", "producto__title", "cuenta__cuenta"]
    list_per_page = 10
    readonly_fields = ('cancelar_venta_boton', 'cambiar_producto_boton')

    def cancelar_venta_boton(self, obj):
        if not obj or not obj.pk:
            return '-'
        url = reverse('admin:products_saledetail_cancelar', args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" style="background:#c0392b;color:#fff;'
            'padding:8px 14px;border-radius:4px;">Cancelar venta</a>', url)
    cancelar_venta_boton.short_description = 'Cancelar venta'

    def cambiar_producto_boton(self, obj):
        if not obj or not obj.pk:
            return '-'
        url = reverse('admin:products_saledetail_cambio', args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" style="background:#2d6cdf;color:#fff;'
            'padding:8px 14px;border-radius:4px;">Cambiar producto</a>', url)
    cambiar_producto_boton.short_description = 'Cambiar producto'

    @admin.action(description='Crear cambio de producto')
    def crear_cambio_producto(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, 'Selecciona una sola venta para crear el cambio.', messages.WARNING)
            return None
        return redirect(reverse('admin:products_saledetail_cambio', args=[queryset.first().pk]))

    def cambio_view(self, request, object_id):
        """Pantalla para cambiar el producto de una venta ya entregada (ver
        products/cambios.py): el admin elige el producto nuevo y el sistema
        genera el enlace de pago de la diferencia."""
        from django.db.models import Q
        from django.utils import timezone as dj_timezone
        from products import cambios
        from products.models import ProductChange

        venta = get_object_or_404(SaleDetail, pk=object_id)
        change_url = reverse('admin:products_saledetail_change', args=[venta.pk])
        q = (request.POST.get('q') or request.GET.get('q') or '').strip()

        if request.method == 'POST' and request.POST.get('nuevo_id'):
            nuevo = GameDetail.objects.select_related('producto', 'consola', 'licencia').filter(
                pk=request.POST.get('nuevo_id')).first()
            monto_txt = (request.POST.get('monto') or '').strip()
            try:
                monto_manual = int(monto_txt) if monto_txt != '' else None
            except ValueError:
                monto_manual = None
                messages.error(request, 'El monto a cobrar debe ser un número entero.')
            else:
                try:
                    cambio = cambios.crear_cambio(
                        venta, nuevo, request.user,
                        excepcion=bool(request.POST.get('excepcion')),
                        monto_manual=monto_manual,
                        nota=(request.POST.get('nota') or '').strip(),
                    )
                except cambios.CambioError as exc:
                    messages.error(request, str(exc))
                else:
                    if cambio.estado == ProductChange.ESTADO_APLICADO:
                        messages.success(
                            request,
                            'Cambio aplicado al instante (no había nada por pagar). '
                            'Se le entregó el producto nuevo y se le envió el correo.')
                    else:
                        messages.success(request, 'Cambio creado. Envíale al cliente el enlace de pago de abajo.')
                        if request.POST.get('enviar_correo'):
                            try:
                                cambios.enviar_correo_enlace(cambio)
                                messages.success(request, 'También se lo mandamos por correo.')
                            except Exception:
                                messages.warning(request, 'No se pudo enviar el correo: copia el enlace y mándaselo a mano.')
                    return redirect(reverse('admin:products_productchange_change', args=[cambio.pk]))

        candidatos = []
        if q:
            qs = GameDetail.objects.select_related('producto', 'consola', 'licencia').filter(
                stock__gt=0, cuenta__isnull=False).exclude(pk=venta.combinacion_id)
            for w in q.split():
                qs = qs.filter(Q(producto__title__icontains=w) | Q(producto__alias_set__alias__icontains=w))
            precio_actual = venta.combinacion.precio_contado() if venta.combinacion else 0
            for gd in qs.distinct().order_by('producto__title', 'consola__descripcion')[:60]:
                candidatos.append({
                    'gd': gd,
                    'precio': gd.precio_contado(),
                    'diferencia': gd.precio_contado() - precio_actual,
                })

        limite = venta.fecha_venta + timedelta(hours=cambios.VENTANA_HORAS)
        context = {
            **self.admin_site.each_context(request),
            'title': 'Cambiar producto — venta #%s' % venta.pk,
            'venta': venta,
            'precio_actual': venta.combinacion.precio_contado() if venta.combinacion else 0,
            'q': q,
            'candidatos': candidatos,
            'limite': limite,
            'dentro_ventana': dj_timezone.now() <= limite,
            'horas_ventana': cambios.VENTANA_HORAS,
            'cambios_previos': ProductChange.objects.filter(saledetail_id=venta.pk).order_by('-id'),
            'change_url': change_url,
            'opts': self.model._meta,
        }
        return render(request, 'admin/products/saledetail/cambiar_producto.html', context)

    def cancelar_venta_view(self, request, object_id):
        """Anula una venta: quita los puntos que dio, la retira del panel del
        cliente (borra el SaleDetail, que es lo que lista sales_by_user) y
        devuelve la unidad al stock. Todo en una transaccion."""
        from django.db import transaction
        from django.db.models import F
        from django.utils.timezone import now
        from products.models import PaymentPlan
        from rewards.models import PointTransaction
        from users.models import User_Customized

        venta = get_object_or_404(SaleDetail, pk=object_id)
        change_url = reverse('admin:products_saledetail_change', args=[venta.pk])
        usuario = venta.usuario
        combinacion = venta.combinacion
        producto = venta.producto
        # Misma regla que confirm_sale: a superusuarios no se les descuenta
        # stock ni se les dan puntos, asi que tampoco se revierte.
        aplica = bool(usuario and not usuario.is_superuser)
        puntos = (producto.puntos_venta or 0) if (aplica and producto) else 0
        plan = PaymentPlan.objects.filter(saledetail_id=venta.pk).first()

        if plan is not None:
            messages.error(
                request,
                'Esta venta pertenece al plan de pago #%s (cuotas/reserva). '
                'Cancelala desde Planes de pago.' % plan.pk)
            return redirect(change_url)

        # La transaccion aprobada de esta compra (SaleDetail no la guarda):
        # del mismo cliente, que incluya esta combinacion, la mas cercana a la venta.
        transaccion = None
        if usuario and combinacion:
            from products.models import Transactions
            from products.alianzas import ESTADOS_PAGO_APROBADO
            candidatas = Transactions.objects.filter(
                user_id=usuario, status__in=ESTADOS_PAGO_APROBADO,
                date_transaction__lte=venta.fecha_venta + timedelta(hours=1),
            ).order_by('-date_transaction')[:30]
            import json
            for t in candidatas:
                try:
                    items = json.loads(t.request or '{}').get('data', [])
                except ValueError:
                    continue
                if any(str(i.get('id_combination')) == str(combinacion.pk) for i in items):
                    transaccion = t
                    break

        if request.method == 'POST':
            titulo = producto.title if producto else 'producto'
            reponer_stock = bool(aplica and combinacion and request.POST.get('reponer_stock'))
            with transaction.atomic():
                if puntos and usuario:
                    perfil = User_Customized.objects.select_for_update().filter(user=usuario).first()
                    if perfil:
                        quitar = min(puntos, max(perfil.puntos or 0, 0))
                        User_Customized.objects.filter(pk=perfil.pk).update(puntos=F('puntos') - quitar)
                        perfil.refresh_from_db()
                        PointTransaction.objects.create(
                            user=usuario,
                            delta=-quitar,
                            balance_after=perfil.puntos,
                            reason='REFUND',
                            reference_type='sale_cancel',
                            reference_id=str(venta.pk),
                            description='Venta cancelada: %s' % titulo,
                            created_at=now(),
                        )
                if reponer_stock:
                    GameDetail.objects.filter(pk=combinacion.pk).update(stock=F('stock') + 1)
                venta.delete()
                if transaccion is not None and combinacion is not None:
                    from products import referrals
                    precio = combinacion.precio_descuento if 0 < combinacion.precio_descuento < combinacion.precio else combinacion.precio
                    referrals.revert_referral('order', transaccion.id_transaction, base_amount=precio)
            messages.success(
                request,
                'Venta cancelada: se quitaron %s puntos y se retiro del panel del cliente%s.'
                % (puntos, ' y se devolvio 1 unidad al stock' if reponer_stock else '; el stock no se modifico'))
            if transaccion is not None:
                from products import planes
                estado, detalle = planes.cancelar_en_ventas(transaccion.id_invoice)
                if estado in ('cancelada', 'ya_cancelada'):
                    messages.success(request, 'Tambien se cancelo en el sistema de ventas.')
                else:
                    messages.warning(request, 'NO se pudo cancelar en el sistema de ventas (%s: %s). '
                                              'Cancelala a mano alla (referencia %s).'
                                     % (estado, detalle, transaccion.id_invoice))
            else:
                messages.warning(request, 'No se encontro la transaccion de esta compra: '
                                          'cancela la venta a mano en el sistema de ventas.')
            return redirect(reverse('admin:products_saledetail_changelist'))

        context = {
            **self.admin_site.each_context(request),
            'title': 'Cancelar venta #%s' % venta.pk,
            'venta': venta,
            'puntos': puntos,
            'devuelve_stock': bool(aplica and combinacion),
            'transaccion': transaccion,
            'change_url': change_url,
            'opts': self.model._meta,
        }
        return render(request, 'admin/products/saledetail/cancelar_venta.html', context)

    def get_urls(self):
        return [
            path(
                '<path:object_id>/cancelar/',
                self.admin_site.admin_view(self.cancelar_venta_view),
                name='products_saledetail_cancelar',
            ),
            path(
                '<path:object_id>/cambio/',
                self.admin_site.admin_view(self.cambio_view),
                name='products_saledetail_cambio',
            ),
            path(
                'compradores/',
                self.admin_site.admin_view(self.compradores_view),
                name='products_saledetail_compradores',
            ),
            path(
                'compradores/buscar-productos/',
                self.admin_site.admin_view(self.buscar_productos_view),
                name='products_saledetail_buscar_productos',
            ),
        ] + super().get_urls()

    @staticmethod
    def _etiquetas_productos(prods):
        """{id_product: 'Título — Consola1, Consola2'} según sus combinaciones."""
        consolas = {}
        filas = GameDetail.objects.filter(producto_id__in=[p.id_product for p in prods])             .values_list('producto_id', 'consola__descripcion').distinct()
        for pid, con in filas:
            if con:
                consolas.setdefault(pid, set()).add(con)
        return {
            p.id_product: (f"{p.title} — {', '.join(sorted(consolas[p.id_product]))}"
                           if p.id_product in consolas else p.title)
            for p in prods
        }

    def buscar_productos_view(self, request):
        """Autocompletado: productos cuyo título contiene el texto."""
        from django.http import JsonResponse
        q = request.GET.get('q', '').strip()
        if len(q) < 2:
            return JsonResponse({'results': []})
        # Cada palabra debe aparecer en el título o en algún alias del producto
        # (en cualquier orden); si no hay nada, se reintenta ignorando espacios.
        from django.db.models import Q, Value
        from django.db.models.functions import Replace
        qs = Products.objects.all()
        for w in q.split():
            qs = qs.filter(Q(title__icontains=w) | Q(alias_set__alias__icontains=w))
        if not qs.exists():
            qs = Products.objects.annotate(t_sin_espacios=Replace('title', Value(' '), Value('')))                 .filter(t_sin_espacios__icontains=q.replace(' ', ''))
        prods = qs.distinct().order_by('title')[:40]
        prods = list(prods)
        etiquetas = self._etiquetas_productos(prods)
        return JsonResponse({'results': [{'id': p.id_product, 'title': etiquetas[p.id_product]} for p in prods]})

    def compradores_view(self, request):
        """Correo y WhatsApp de los compradores de uno o varios productos."""
        import csv, re
        from django.http import HttpResponse

        ids = list(dict.fromkeys(int(x) for x in re.findall(r'\d+', request.GET.get('ids', ''))))
        productos = list(Products.objects.filter(id_product__in=ids).order_by('title'))

        def wa_digits(tel):
            d = re.sub(r'\D', '', tel)
            # Celular colombiano guardado sin indicativo.
            return '57' + d if len(d) == 10 and d.startswith('3') else d

        compradores = {}
        if productos:
            ventas = (
                SaleDetail.objects.filter(producto_id__in=[p.id_product for p in productos], usuario__isnull=False)
                .select_related('usuario', 'usuario__user_customized', 'producto',
                                'combinacion__consola')
                .order_by('-fecha_venta')
            )
            for v in ventas:
                u = v.usuario
                c = compradores.get(u.pk)
                if c is None:
                    perfil = getattr(u, 'user_customized', None)
                    tel = (perfil.phone_number if perfil else '') or ''
                    c = compradores[u.pk] = {
                        'usuario_id': u.pk,
                        'nombre': u.get_full_name() or u.username,
                        'email': u.email,
                        'whatsapp': tel,
                        'wa_digits': wa_digits(tel),
                        'productos': [],
                        'ultima_compra': v.fecha_venta,
                    }
                cb = v.combinacion
                consola = cb.consola.descripcion if cb and cb.consola else ''
                etiqueta = f'{v.producto.title} ({consola})' if consola else v.producto.title
                if etiqueta not in c['productos']:
                    c['productos'].append(etiqueta)
        filas = list(compradores.values())

        if filas and request.GET.get('csv'):
            resp = HttpResponse(content_type='text/csv; charset=utf-8')
            resp['Content-Disposition'] = 'attachment; filename="compradores.csv"'
            resp.write('﻿')
            w = csv.writer(resp)
            w.writerow(['nombre', 'email', 'whatsapp', 'productos', 'ultima_compra'])
            for f in filas:
                w.writerow([f['nombre'], f['email'], f['whatsapp'], ' | '.join(f['productos']), f['ultima_compra']])
            return resp

        context = dict(
            self.admin_site.each_context(request),
            title='Compradores por producto',
            productos=productos,
            productos_data=[{'id': pid, 'title': t} for pid, t in self._etiquetas_productos(productos).items()],
            filas=filas,
            buscar_url=reverse('admin:products_saledetail_buscar_productos'),
            opts=self.model._meta,
        )
        return render(request, 'admin/products/saledetail/compradores.html', context)


# ------------------------------------------------------------------ #
#  Cuotas y reserva (ver docs/cuotas-y-reserva.md §4.2)                #
# ------------------------------------------------------------------ #

class PaymentInstallmentInline(admin.TabularInline):
    model = PaymentInstallment
    extra = 0
    fields = ('numero', 'monto', 'mora', 'fecha_vencimiento', 'estado', 'fecha_pago', 'metodo')
    readonly_fields = ('numero',)
    can_delete = False
    ordering = ('numero',)


class PaymentPlanAdmin(admin.ModelAdmin):
    list_display = ('id', 'usuario_email', 'titulo_snapshot', 'tipo', 'estado', 'precio_total',
                    'total_pagado', 'cuenta_asignada', 'proximo_vencimiento', 'retirado')
    list_filter = ('tipo', 'estado', 'retirado')
    search_fields = ('user__email', 'titulo_snapshot', 'token')
    inlines = [PaymentInstallmentInline]
    readonly_fields = ('token', 'transaction_origen', 'saledetail', 'fecha_creacion', 'gamedetail')
    actions = ['entregar_reserva', 'perdonar_mora', 'cancelar_plan', 'retirar_producto',
               'reactivar_producto']

    @admin.display(description='Usuario')
    def usuario_email(self, obj):
        return obj.user.email if obj.user else '—'

    @admin.display(description='Próximo vencimiento')
    def proximo_vencimiento(self, obj):
        proxima = obj.cuotas.filter(estado=PaymentInstallment.ESTADO_PENDIENTE).order_by('numero').first()
        return proxima.fecha_vencimiento if proxima else None

    def save_formset(self, request, form, formset, change):
        """Guarda las cuotas del inline (ej. marcar una como pagada
        manualmente desde el admin) y recalcula total_pagado/estado/
        mora_acumulada del plan -- ver docs/cuotas-y-reserva.md §4.2,
        acción 'Marcar cuota seleccionada como pagada (manual)'."""
        instances = formset.save(commit=False)
        for instance in instances:
            if (isinstance(instance, PaymentInstallment)
                    and instance.estado == PaymentInstallment.ESTADO_PAGADA and not instance.fecha_pago):
                instance.fecha_pago = timezone.now()
                if not instance.metodo:
                    instance.metodo = 'manual'
            instance.save()
        for obj in formset.deleted_objects:
            obj.delete()
        formset.save_m2m()
        self._recalcular_plan(form.instance)

    @staticmethod
    def _recalcular_plan(plan):
        plan.refresh_from_db()
        pagadas = plan.cuotas.filter(estado=PaymentInstallment.ESTADO_PAGADA)
        plan.total_pagado = sum(c.monto for c in pagadas)
        plan.mora_acumulada = sum(
            c.mora for c in plan.cuotas.filter(estado=PaymentInstallment.ESTADO_PENDIENTE)
        )
        if plan.retirado:
            plan.estado = PaymentPlan.ESTADO_RETIRADO
        elif plan.total_pagado + plan.descuento >= plan.precio_total:
            plan.estado = PaymentPlan.ESTADO_COMPLETADO
        elif plan.tipo == PaymentPlan.TIPO_CUOTAS:
            hay_vencidas = plan.cuotas.filter(
                estado=PaymentInstallment.ESTADO_PENDIENTE, fecha_vencimiento__lt=date.today(),
            ).exists()
            plan.estado = PaymentPlan.ESTADO_EN_MORA if hay_vencidas else PaymentPlan.ESTADO_ACTIVO
        plan.fecha_actualizacion = timezone.now()
        plan.save()

    @admin.action(description='Perdonar mora de los planes seleccionados')
    def perdonar_mora(self, request, queryset):
        for plan in queryset:
            plan.cuotas.filter(estado=PaymentInstallment.ESTADO_PENDIENTE).update(mora=0)
            plan.mora_acumulada = 0
            plan.mora_exenta = True
            plan.fecha_actualizacion = timezone.now()
            plan.save()
        messages.success(request, "Mora perdonada en los planes seleccionados.")

    @admin.action(description='Cancelar plan')
    def cancelar_plan(self, request, queryset):
        queryset.update(estado=PaymentPlan.ESTADO_CANCELADO, fecha_actualizacion=timezone.now())
        messages.success(request, "Planes cancelados.")

    @admin.action(description='Retirar producto (falta de pago)')
    def retirar_producto(self, request, queryset):
        queryset.update(retirado=True, fecha_actualizacion=timezone.now())
        messages.success(request, "Producto(s) retirado(s). Se oculta la credencial en /purchases.")

    @admin.action(description='Entregar pedido con la cuenta asignada (reservas)')
    def entregar_reserva(self, request, queryset):
        """Cierra un pedido de reserva: crea la venta y manda las credenciales.

        Es el paso que faltaba de la fase 3 (docs/cuotas-y-reserva.md §2), y el
        que usan los productos publicados por el radar de ofertas: el cliente
        paga, el pedido queda en `esperando_stock` SIN cuenta -- porque el juego
        todavia no se ha comprado -- y aqui se le asigna la cuenta real y se le
        entrega.

        Antes de entregar hay que elegir la cuenta en el campo "Cuenta asignada"
        de cada plan. Nunca se inventa una cuenta: mandarle al cliente una
        credencial que no funciona es peor que hacerlo esperar.
        """
        from products.views import build_div_html, send_email_notification

        entregados, problemas = 0, []
        for plan in queryset:
            if plan.tipo != PaymentPlan.TIPO_RESERVA:
                problemas.append('Plan #%s no es una reserva.' % plan.pk)
                continue
            if plan.cuenta_asignada is None:
                problemas.append(
                    'Plan #%s: falta elegir la cuenta. Abrelo, selecciona "Cuenta asignada" y guarda.'
                    % plan.pk)
                continue
            if plan.saledetail_id:
                problemas.append('Plan #%s ya fue entregado.' % plan.pk)
                continue
            if not plan.esta_completado():
                # Con el radar el pago es del 100%, asi que esto solo pasa en
                # reservas de verdad con saldo pendiente: se deja asignado.
                plan.estado = PaymentPlan.ESTADO_ASIGNADO
                plan.fecha_asignacion = timezone.now()
                plan.fecha_actualizacion = timezone.now()
                plan.save()
                problemas.append(
                    'Plan #%s: cuenta asignada, pero queda saldo por pagar. No se entrego.' % plan.pk)
                continue

            combinacion = plan.gamedetail
            producto = combinacion.producto if combinacion else None
            if producto is None:
                problemas.append('Plan #%s: la variante ya no existe.' % plan.pk)
                continue

            venta = SaleDetail.objects.create(
                usuario=plan.user,
                producto=producto,
                cuenta=plan.cuenta_asignada,
                combinacion=combinacion,
            )
            plan.saledetail = venta
            plan.cuenta_asignada = plan.cuenta_asignada
            plan.fecha_asignacion = timezone.now()
            plan.estado = PaymentPlan.ESTADO_COMPLETADO
            plan.fecha_actualizacion = timezone.now()
            plan.save()

            try:
                send_email_notification(
                    plan.user_id,
                    build_div_html(producto, combinacion, plan.cuenta_asignada, None),
                )
            except Exception as exc:
                # La venta ya quedo registrada: el correo se puede reenviar,
                # pero no se revierte la entrega por un fallo de SMTP.
                problemas.append('Plan #%s entregado, pero fallo el correo: %s' % (plan.pk, exc))

            entregados += 1

        if entregados:
            messages.success(request, '%s pedidos entregados con sus credenciales.' % entregados)
        for aviso in problemas[:8]:
            messages.warning(request, aviso)

    @admin.action(description='Reactivar producto retirado')
    def reactivar_producto(self, request, queryset):
        queryset.update(retirado=False, fecha_actualizacion=timezone.now())
        messages.success(request, "Producto(s) reactivado(s).")


admin.site.site_header = 'Administración HardCoreGames'
# Register your models here.
admin.site.register(Products, ProductsAdmin)
admin.site.register(ProductsType, ProductsTypeAdmin)
admin.site.register(SaleDetail, SalesDetailAdmin)
admin.site.register(ProductAccounts, ProductAccountsAdmin)
admin.site.register(Consoles, ConsolesAdmin)
admin.site.register(GameDetail, GameDetailAdmin)
admin.site.register(Files, FilesAdmin)
admin.site.register(TypeGames, TypeGamesAdmin)
admin.site.register(TypeAccounts, TypeAccountsAdmin)
admin.site.register(VariablesSistema, SystemVariablesAdmin)
admin.site.register(Licenses, LicencesAdmin)
admin.site.register(PaymentPlan, PaymentPlanAdmin)
# ------------------------------------------------------------------ #
#  Coupon admin                                                        #
# ------------------------------------------------------------------ #

class CouponRuleInline(admin.TabularInline):
    model = CouponRule
    extra = 1
    fields = ('rule_type', 'operator', 'value')
    show_change_link = True


@admin.action(description='Desactivar cupones seleccionados')
def deactivate_coupons(modeladmin, request, queryset):
    updated = queryset.update(is_valid=False)
    modeladmin.message_user(
        request,
        f'{updated} cupón(es) desactivado(s) correctamente.',
        messages.SUCCESS,
    )


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    inlines            = [CouponRuleInline]
    actions            = [deactivate_coupons]
    autocomplete_fields = ('user', 'game_details')

    list_display = (
        'name_coupon',
        'is_valid_badge',
        'expiration_date',
        'discount_type',
        'percentage_off',
        'fixed_amount',
        'source',
        'points_given',
        'active_rules_count',
        'total_redemptions',
    )
    list_filter   = ('is_valid', 'discount_type', 'source', 'expiration_date', 'user')
    search_fields = ('name_coupon',)
    date_hierarchy = 'expiration_date'
    ordering      = ('-created_at',)
    list_per_page = 25

    readonly_fields = ('created_at', 'modified_at')
    fieldsets = (
        (
            'Información general',
            {
                'fields': (
                    'name_coupon', 'is_valid', 'expiration_date', 'source',
                    'discount_type', 'percentage_off', 'fixed_amount', 'points_given',
                )
            },
        ),
        (
            'Restricciones',
            {
                'fields': ('user', 'game_details'),
                'description': (
                    'Deja en blanco para que el cupón aplique a todos los usuarios / productos. Cada combinación elegida cubre también las demás combinaciones (duración, consola) del mismo producto y licencia.'
                ),
            },
        ),
        (
            'Auditoría',
            {'fields': ('created_at', 'modified_at'), 'classes': ('collapse',)},
        ),
    )

    @admin.display(description='Válido', boolean=False, ordering='is_valid')
    def is_valid_badge(self, obj):
        if obj.is_valid:
            return format_html(
                '<span style="color:#2e7d32;font-weight:bold;">✔ Activo</span>'
            )
        return format_html(
            '<span style="color:#c62828;font-weight:bold;">✘ Inactivo</span>'
        )

    @admin.display(description='Reglas activas')
    def active_rules_count(self, obj):
        return obj.rules.count()

    @admin.display(description='Usos totales')
    def total_redemptions(self, obj):
        return obj.redemptions.count()


# ------------------------------------------------------------------ #
#  Inventario de Productos admin                                       #
# ------------------------------------------------------------------ #

class HasAccountFilter(SimpleListFilter):
    title = 'tiene cuenta'
    parameter_name = 'has_account'

    def lookups(self, request, model_admin):
        return [
            ('1', 'Con cuenta'),
            ('0', 'Sin cuenta'),
        ]

    def queryset(self, request, queryset):
        if self.value() == '1':
            return queryset.filter(cuenta__isnull=False)
        if self.value() == '0':
            return queryset.filter(cuenta__isnull=True)
        return queryset


@admin.action(description='Marcar como vendido (stock = 0)')
def marcar_vendido_inventario(modeladmin, request, queryset):
    updated = queryset.update(stock=0)
    modeladmin.message_user(
        request,
        f'{updated} ítem(s) marcado(s) como vendido — stock puesto en 0.',
        messages.SUCCESS,
    )


@admin.register(GameDetailInventario)
class GameDetailInventarioAdmin(admin.ModelAdmin):

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related('producto', 'consola', 'licencia', 'cuenta')
            .order_by('producto__title', 'licencia', 'consola')
        )

    # ---- column helpers ------------------------------------------------

    @admin.display(description='Producto', ordering='producto__title')
    def col_producto(self, obj):
        if obj.producto:
            url = reverse('admin:products_products_change', args=[obj.producto.id_product])
            return format_html('<a href="{}">{}</a>', url, obj.producto.title)
        return '—'

    @admin.display(description='Licencia', ordering='licencia__descripcion')
    def col_licencia(self, obj):
        return str(obj.licencia) if obj.licencia else '—'

    @admin.display(description='Consola', ordering='consola__descripcion')
    def col_consola(self, obj):
        return obj.consola or '—'

    @admin.display(description='Nombre de cuenta', ordering='cuenta__cuenta')
    def col_account_name(self, obj):
        if obj.cuenta:
            url = reverse('admin:products_productaccounts_change', args=[obj.cuenta.id_product_accounts])
            return format_html('<a href="{}" target="_blank">{}</a>', url, obj.cuenta.cuenta)
        return '—'

    @admin.display(description='Contraseña')
    def col_account_password(self, obj):
        return obj.cuenta.password if obj.cuenta and obj.cuenta.password else '—'

    list_display = (
        'col_producto',
        'col_licencia',
        'col_consola',
        'col_account_name',
        'col_account_password',
        'stock',
    )
    list_editable = ('stock',)
    list_filter = ('licencia', 'consola', HasAccountFilter)
    search_fields = (
        'producto__title',
        'cuenta__cuenta',
    )
    list_per_page = 25
    actions = [marcar_vendido_inventario]

    # ---- change form: only stock is editable, rest are informational ----
    readonly_fields = (
        'col_producto', 'col_licencia', 'col_consola',
        'col_account_name', 'col_account_password',
    )
    fieldsets = (
        ('Información del ítem', {
            'fields': ('col_producto', 'col_licencia', 'col_consola'),
        }),
        ('Cuenta asociada', {
            'fields': ('col_account_name', 'col_account_password'),
        }),
        ('Stock', {
            'fields': ('stock',),
            'description': 'Modifica el stock manualmente. Ponlo en 0 para quitarlo de la venta.',
        }),
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return True  # allow editing stock


# ------------------------------------------------------------------ #
#  Productos Destacados admin                                          #
# ------------------------------------------------------------------ #

@admin.action(description='Marcar como Destacado')
def marcar_destacado(modeladmin, request, queryset):
    updated = queryset.update(destacado=True)
    modeladmin.message_user(
        request,
        f'{updated} producto(s) marcado(s) como destacado.',
        messages.SUCCESS,
    )


@admin.action(description='Quitar de Destacados')
def quitar_destacado(modeladmin, request, queryset):
    updated = queryset.update(destacado=False)
    modeladmin.message_user(
        request,
        f'{updated} producto(s) quitado(s) de destacados.',
        messages.SUCCESS,
    )


@admin.action(description='Quitar TODOS los destacados (ignora selección)')
def quitar_todos_destacados(modeladmin, request, queryset):
    updated = Products.objects.filter(destacado=True).update(destacado=False)
    modeladmin.message_user(
        request,
        f'{updated} producto(s) quitado(s) de destacados (limpieza total).',
        messages.SUCCESS,
    )


class DestacadoFilter(SimpleListFilter):
    """Filter to switch quickly between featured / not-featured products."""

    title = 'estado destacado'
    parameter_name = 'destacado'

    def lookups(self, request, model_admin):
        return [
            ('1', 'Solo destacados'),
            ('0', 'No destacados'),
        ]

    def queryset(self, request, queryset):
        if self.value() == '1':
            return queryset.filter(destacado=True)
        if self.value() == '0':
            return queryset.filter(destacado=False)
        return queryset


@admin.register(ProductoDestacado)
class ProductoDestacadoAdmin(admin.ModelAdmin):
    list_display = ('title', 'destacado')
    list_editable = ('destacado',)
    list_filter = (DestacadoFilter, 'tipo_juego', 'consola')
    search_fields = ('title',)
    actions = [marcar_destacado, quitar_destacado, quitar_todos_destacados]
    list_per_page = 20

    # Only expose the fields that make sense for this view
    fields = ('title', 'destacado')
    readonly_fields = ('title',)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ------------------------------------------------------------------ #
#  Oferta de la Semana admin                                          #
# ------------------------------------------------------------------ #

@admin.action(description='Marcar como Oferta de la Semana')
def marcar_oferta_semana(modeladmin, request, queryset):
    updated = queryset.update(oferta_semana=True)
    modeladmin.message_user(
        request,
        f'{updated} producto(s) marcado(s) como oferta de la semana.',
        messages.SUCCESS,
    )


@admin.action(description='Quitar de Oferta de la Semana')
def quitar_oferta_semana(modeladmin, request, queryset):
    updated = queryset.update(oferta_semana=False)
    modeladmin.message_user(
        request,
        f'{updated} producto(s) quitado(s) de oferta de la semana.',
        messages.SUCCESS,
    )


@admin.action(description='Quitar TODAS las ofertas de la semana (ignora selección)')
def quitar_todas_ofertas_semana(modeladmin, request, queryset):
    updated = Products.objects.filter(oferta_semana=True).update(oferta_semana=False)
    modeladmin.message_user(
        request,
        f'{updated} producto(s) quitado(s) de oferta de la semana (limpieza total).',
        messages.SUCCESS,
    )


class OfertaSemanaFilter(SimpleListFilter):
    """Filter to switch quickly between week-offer / not-week-offer products."""

    title = 'estado oferta de la semana'
    parameter_name = 'oferta_semana'

    def lookups(self, request, model_admin):
        return [
            ('1', 'Solo oferta de la semana'),
            ('0', 'No oferta de la semana'),
        ]

    def queryset(self, request, queryset):
        if self.value() == '1':
            return queryset.filter(oferta_semana=True)
        if self.value() == '0':
            return queryset.filter(oferta_semana=False)
        return queryset


@admin.register(ProductoOfertaSemana)
class ProductoOfertaSemanaAdmin(admin.ModelAdmin):
    list_display = ('title', 'oferta_semana', 'destacado')
    list_editable = ('oferta_semana', 'destacado')
    list_filter = (OfertaSemanaFilter, DestacadoFilter, 'tipo_juego', 'consola')
    search_fields = ('title',)
    actions = [
        marcar_oferta_semana, quitar_oferta_semana, quitar_todas_ofertas_semana,
        marcar_destacado, quitar_destacado, quitar_todos_destacados,
    ]
    list_per_page = 20

    # Also expose destacado here so both badges can be managed from one screen
    fields = ('title', 'oferta_semana', 'destacado')
    readonly_fields = ('title',)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CouponRedemption)
class CouponRedemptionAdmin(admin.ModelAdmin):
    list_display   = ('coupon_name', 'username', 'order_id', 'redeemed_at')
    list_filter    = ('coupon', 'user', 'redeemed_at')
    search_fields  = ('coupon__name_coupon', 'user__username', 'order_id')
    ordering       = ('-redeemed_at',)
    date_hierarchy = 'redeemed_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='Cupón', ordering='coupon__name_coupon')
    def coupon_name(self, obj):
        return obj.coupon.name_coupon

    @admin.display(description='Usuario', ordering='user__username')
    def username(self, obj):
        return obj.user.username


@admin.register(CouponPurgeLog)
class CouponPurgeLogAdmin(admin.ModelAdmin):
    list_display  = ('source', 'period', 'count')
    list_filter   = ('source', 'period')
    ordering      = ('-period', 'source')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Aliado)
class AliadoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'categoria', 'beneficio', 'activo', 'orden', 'codigo_este_mes')
    list_filter = ('activo', 'categoria')
    search_fields = ('nombre', 'beneficio')

    @admin.display(description='Codigo este mes')
    def codigo_este_mes(self, obj):
        from products.alianzas import codigo_del_mes, hoy_colombia
        return codigo_del_mes(obj, hoy_colombia())


class ProductChangeAdmin(admin.ModelAdmin):
    """Cambios de producto sobre ventas ya entregadas (ver products/cambios.py).
    Se crean desde la venta (botón "Cambiar producto"), no desde aquí."""

    list_display = ['pk', 'cliente', 'titulo_anterior', 'titulo_nuevo', 'monto', 'saldo_a_favor',
                    'estado', 'anterior_liberado', 'created_at']
    list_filter = ['estado', 'anterior_liberado', ('created_at', DateFieldListFilter)]
    search_fields = ['user__email', 'titulo_anterior', 'titulo_nuevo', 'token']
    list_per_page = 25
    actions = ['liberar_anterior', 'reintentar_entrega', 'reenviar_enlace', 'cancelar_cambio']
    fields = ['enlace_pago', 'estado', 'cliente', 'venta', 'titulo_anterior', 'titulo_nuevo',
              'precio_anterior', 'precio_nuevo', 'monto', 'saldo_a_favor', 'cuenta_anterior',
              'anterior_liberado', 'excepcion_ventana', 'creado_por', 'transaction', 'nota',
              'created_at', 'expires_at', 'applied_at']
    readonly_fields = ['enlace_pago', 'estado', 'cliente', 'venta', 'titulo_anterior', 'titulo_nuevo',
                       'precio_anterior', 'precio_nuevo', 'monto', 'saldo_a_favor', 'cuenta_anterior',
                       'anterior_liberado', 'excepcion_ventana', 'creado_por', 'transaction',
                       'created_at', 'expires_at', 'applied_at']

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def cliente(self, obj):
        return obj.user.email if obj.user_id else '-'

    def venta(self, obj):
        if not obj.saledetail_id:
            return '-'
        url = reverse('admin:products_saledetail_change', args=[obj.saledetail_id])
        return format_html('<a href="{}">Venta #{}</a>', url, obj.saledetail_id)

    def cuenta_anterior(self, obj):
        """Credenciales de la cuenta que se le había entregado: la que hay que
        liberar a mano (no se libera sola)."""
        cuenta = obj.old_cuenta
        if not cuenta:
            return '-'
        return format_html('{} / {}', cuenta.cuenta, cuenta.password or '')
    cuenta_anterior.short_description = 'Cuenta anterior (a liberar)'

    def enlace_pago(self, obj):
        from products import cambios
        if not obj.pk:
            return '-'
        url = cambios.url_cambio(obj)
        return format_html('<input type="text" readonly value="{}" style="width:560px" onclick="this.select()">', url)
    enlace_pago.short_description = 'Enlace de pago (cópialo y mándaselo al cliente)'

    @admin.action(description='Marcar producto anterior como liberado (+1 stock)')
    def liberar_anterior(self, request, queryset):
        from products import cambios
        from products.models import ProductChange
        hechos = 0
        for cambio in queryset:
            if cambio.estado != ProductChange.ESTADO_APLICADO:
                self.message_user(request, f'#{cambio.pk}: solo se libera un cambio ya aplicado.', messages.WARNING)
            elif cambio.anterior_liberado:
                self.message_user(request, f'#{cambio.pk}: ya estaba liberado.', messages.WARNING)
            elif cambios.liberar_producto_anterior(cambio):
                hechos += 1
        if hechos:
            self.message_user(request, f'{hechos} producto(s) anterior(es) liberado(s): se devolvió 1 unidad al stock de cada uno.')

    @admin.action(description='Reintentar entrega (pagado sin stock)')
    def reintentar_entrega(self, request, queryset):
        from products import cambios
        from products.models import ProductChange
        for cambio in queryset:
            if cambio.estado != ProductChange.ESTADO_PAGADO_SIN_STOCK:
                self.message_user(request, f'#{cambio.pk}: no está en "pagado sin stock".', messages.WARNING)
            elif cambios.aplicar_cambio(cambio.pk):
                self.message_user(request, f'#{cambio.pk}: entregado.')
            else:
                self.message_user(request, f'#{cambio.pk}: sigue sin stock del producto nuevo.', messages.ERROR)

    @admin.action(description='Reenviar enlace de pago por correo')
    def reenviar_enlace(self, request, queryset):
        from products import cambios
        for cambio in queryset:
            if not cambios.esta_vigente(cambio):
                self.message_user(request, f'#{cambio.pk}: no está pendiente o el enlace venció.', messages.WARNING)
                continue
            try:
                cambios.enviar_correo_enlace(cambio)
                self.message_user(request, f'#{cambio.pk}: enlace enviado a {cambio.user.email}.')
            except Exception:
                self.message_user(request, f'#{cambio.pk}: no se pudo enviar el correo.', messages.ERROR)

    @admin.action(description='Cancelar cambio (solo pendientes de pago)')
    def cancelar_cambio(self, request, queryset):
        from products.models import ProductChange
        n = queryset.filter(estado=ProductChange.ESTADO_PENDIENTE_PAGO).update(
            estado=ProductChange.ESTADO_CANCELADO)
        self.message_user(request, f'{n} cambio(s) cancelado(s).')

    def save_model(self, request, obj, form, change):
        # Solo la nota es editable; el resto lo maneja products/cambios.py.
        obj.save(update_fields=['nota'])


admin.site.register(ProductChange, ProductChangeAdmin)
