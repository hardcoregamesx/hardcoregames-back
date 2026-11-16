import secrets
from datetime import datetime

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


# Create your models here.
class ProductsType(models.Model):
    id_product_type = models.AutoField(primary_key=True)
    description = models.CharField(max_length=200)

    def __str__(self):
        return self.description

    class Meta:
        verbose_name = 'un tipo de producto'
        verbose_name_plural = 'Tipos de producto'


class Consoles(models.Model):
    id_console = models.AutoField(primary_key=True)
    descripcion = models.CharField(max_length=100)
    estado = models.BooleanField(null=True)

    def __str__(self):
        return self.descripcion

    def get_id_console(self):
        return self.id_console

    class Meta:
        verbose_name = 'una consola'
        verbose_name_plural = 'Consolas'


class TypeGames(models.Model):
    id_type_game = models.AutoField(primary_key=True)
    descripcion = models.CharField(max_length=100)

    def __str__(self):
        return self.descripcion

    class Meta:
        verbose_name = 'una tipo de juego'
        verbose_name_plural = 'Tipos de juegos'


class Products(models.Model):
    id_product = models.AutoField(primary_key=True)
    title = models.CharField(max_length=200, default="")
    description = models.TextField()
    date_register = models.DateField(default=datetime.now)
    date_last_modified = models.DateField(auto_now=True)
    image = models.CharField(max_length=500)
    type_id = models.ForeignKey(ProductsType, on_delete=models.CASCADE)
    calification = models.IntegerField(default=0)
    consola = models.ManyToManyField(Consoles)
    tipo_juego = models.ForeignKey(TypeGames, on_delete=models.CASCADE, null=True, blank=True)
    puntos_venta = models.IntegerField(default=0)
    puede_rentarse = models.BooleanField(default=True)
    destacado = models.BooleanField(default=False)
    oferta_semana = models.BooleanField(default=False)
    # Cuotas y reserva (ver docs/cuotas-y-reserva.md §3/§4.1): fecha en la que
    # el producto "sale" -- solo relevante para variantes con reserva_activa,
    # que exigen que esta fecha exista y sea futura.
    fecha_lanzamiento = models.DateField(null=True, blank=True)

    # Radar de ofertas (ver docs/radar-ofertas.md): producto que NO es de
    # entrega inmediata -- se consigue sobre pedido y se entrega en el horario
    # de la tienda. El frontend cambia la promesa de entrega segun esta
    # bandera, que es lo que evita reclamos por mezclar las dos promesas.
    sobre_pedido = models.BooleanField(default=False)
    radar_tienda = models.CharField(max_length=8, blank=True, default='')

    def __str__(self):
        return str(self.id_product) + " " + str(self.title)

    class Meta:
        verbose_name = 'un producto'
        verbose_name_plural = 'Productos'


class TypeAccounts(models.Model):
    id_type_account = models.AutoField(primary_key=True)
    descripcion = models.CharField(max_length=100)

    def __str__(self):
        return self.descripcion

    class Meta:
        verbose_name = 'Tipo cuenta'
        verbose_name_plural = 'Tipos de cuentas'


class TypeSuscriptionAccounts(models.Model):
    id_type_suscription_account = models.AutoField(primary_key=True)
    descripcion = models.CharField(max_length=100)

    def __str__(self):
        return self.descripcion

    class Meta:
        verbose_name = 'Tipo cuenta suscripcion'
        verbose_name_plural = 'Tipos de cuentas suscripcion'


class ProductAccounts(models.Model):
    id_product_accounts = models.AutoField(primary_key=True)
    cuenta = models.CharField(max_length=200)
    password = models.CharField(max_length=100, null=True, blank=True)
    activa = models.BooleanField()
    tipo_cuenta = models.ForeignKey(TypeAccounts, on_delete=models.CASCADE, default=1)
    dias_duracion = models.IntegerField(default=0, null=True, blank=True)
    codigo_seguridad = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        verbose_name = 'una cuenta para producto'
        verbose_name_plural = 'Cuentas para productos'

    def __str__(self):
        return self.cuenta


class Licenses(models.Model):
    id_license = models.AutoField(primary_key=True)
    descripcion = models.CharField(max_length=100)

    def __str__(self):
        return self.descripcion

    def get_id_licence(self):
        return self.id_license

    class Meta:
        verbose_name = 'Licencia'
        verbose_name_plural = 'Licencias'


class GameDetail(models.Model):
    id_game_detail = models.AutoField(primary_key=True)
    producto = models.ForeignKey(Products, on_delete=models.CASCADE, null=True)
    consola = models.ForeignKey(Consoles, on_delete=models.CASCADE, null=True)
    licencia = models.ForeignKey(Licenses, on_delete=models.CASCADE, null=True)
    cuenta = models.ForeignKey(ProductAccounts, on_delete=models.CASCADE, null=True)
    duracion_dias_alquiler = models.IntegerField(null=True)
    stock = models.IntegerField()
    precio = models.IntegerField(default=0)
    precio_descuento = models.IntegerField(default=0)
    # Cuotas y reserva (ver docs/cuotas-y-reserva.md §3/§4.1). Solo tienen
    # efecto real para licencia Primaria/Secundaria (id 1/2); validado en el
    # admin (GameDetailAdmin.clean), no aquí, para no romper cargas masivas
    # por Excel que no tocan estos campos.
    cuotas_activas = models.BooleanField(default=False)
    num_cuotas = models.IntegerField(default=3)
    valor_cuota = models.IntegerField(default=0)
    cuota_inicial = models.IntegerField(null=True, blank=True)
    reserva_activa = models.BooleanField(default=False)
    monto_reserva = models.IntegerField(default=20000)

    class Meta:
        verbose_name = 'Precio por consola y licencia'
        verbose_name_plural = 'Precios por consola y licencia'

    def __str__(self):
        product_name = self.producto.title if self.producto else 'Sin producto'
        return f"{product_name} | {self.licencia} | {self.consola} | {self.duracion_dias_alquiler}"

    def heredar_cuotas(self):
        """Copia la config de cuotas de una fila hermana (mismo producto,
        consola, licencia y duracion) que ya la tenga activa. Cada unidad de
        stock es una fila propia: sin esto, reponer stock crea filas con
        cuotas apagadas y la variante deja de mostrar cuotas en el sitio."""
        if self.licencia_id not in (1, 2) or not self.producto_id or not self.consola_id:
            return
        hermana = GameDetail.objects.filter(
            producto_id=self.producto_id,
            consola_id=self.consola_id,
            licencia_id=self.licencia_id,
            duracion_dias_alquiler=self.duracion_dias_alquiler,
            cuotas_activas=True,
            valor_cuota__gt=0,
        ).order_by('-stock', 'id_game_detail').first()
        if hermana:
            self.cuotas_activas = True
            self.num_cuotas = hermana.num_cuotas
            self.valor_cuota = hermana.valor_cuota
            self.cuota_inicial = hermana.cuota_inicial

    def save(self, *args, **kwargs):
        # Solo filas nuevas que no traen cuotas propias; nunca pisa una
        # configuracion explicita ni cambia filas ya existentes.
        if self._state.adding and not self.cuotas_activas and self.valor_cuota == 0:
            self.heredar_cuotas()
        super().save(*args, **kwargs)

    def precio_contado(self):
        """Precio de hoy si se compra de contado: el de oferta si hay una
        vigente, si no el de lista. Misma regla que usa el checkout en
        _calculate_cart_amount, repetida aquí para que el admin/otros
        consumidores del modelo no tengan que reimplementarla."""
        return self.precio_descuento if 0 < self.precio_descuento < self.precio else self.precio

    def plan_cuotas(self):
        """Dict {inicial, valor_cuota, num_cuotas, total} con el armado de
        cuotas de esta variante (ver docs/cuotas-y-reserva.md §3.2), o None
        si la variante no tiene cuotas activas o está mal configurada."""
        if not self.cuotas_activas or self.valor_cuota <= 0 or self.num_cuotas < 2:
            return None
        inicial = self.cuota_inicial if self.cuota_inicial else self.valor_cuota
        total = inicial + self.valor_cuota * (self.num_cuotas - 1)
        return {
            'inicial': inicial,
            'valor_cuota': self.valor_cuota,
            'num_cuotas': self.num_cuotas,
            'total': total,
        }


class SaleDetail(models.Model):
    id_sale_detail = models.AutoField(primary_key=True)
    fecha_venta = models.DateTimeField(default=datetime.now, blank=True)
    fecha_vencimiento = models.DateField(null=True)
    cuenta = models.ForeignKey(ProductAccounts, on_delete=models.CASCADE, null=True)
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, null=True)
    producto = models.ForeignKey(Products, on_delete=models.CASCADE, null=True)
    combinacion = models.ForeignKey(GameDetail, on_delete=models.CASCADE, null=True)

    class Meta:
        verbose_name = 'un detalle de venta'
        verbose_name_plural = 'Detalle de ventas'

    def __str__(self):
        return "Detalle de venta para la cuenta " + self.cuenta.cuenta


class ShoppingCar(models.Model):
    id_shopping_car = models.AutoField(primary_key=True)
    producto = models.ForeignKey(GameDetail, on_delete=models.CASCADE)
    usuario = models.ForeignKey(User, on_delete=models.CASCADE)
    estado = models.BooleanField()
    # 'contado' | 'cuotas' | 'reserva'. Default 'contado' para no romper
    # carritos ya guardados antes de esta migración (ver
    # docs/cuotas-y-reserva.md §3/§4.1).
    modo_pago = models.CharField(max_length=10, default='contado')

    # def __str__(self):
    #     return "Detalle de venta para la cuenta " + self.cuenta.cuenta


class Files(models.Model):
    id_file = models.AutoField(primary_key=True)
    archivo = models.FileField(upload_to=settings.STATIC_URL_FILES)
    estado = models.BooleanField(default=True)
    procesado = models.BooleanField(default=False, verbose_name='Procesado')
    resultado = models.TextField(blank=True, null=True, verbose_name='Resultado del procesamiento')

    class Meta:
        verbose_name = 'un archivo para precios'
        verbose_name_plural = 'Archivos para precios'


class DaysForRentail(models.Model):
    id_day = models.AutoField(primary_key=True)
    numero_dias = models.CharField(max_length=100)
    porcentaje_descuento = models.CharField(max_length=100)

    def __str__(self):
        return self.numero_dias

    class Meta:
        verbose_name = 'valor descuento por mes'
        verbose_name_plural = 'Meses para alquiler'


class PriceForSuscription(models.Model):
    id_price_suscription = models.AutoField(primary_key=True)
    producto = models.ForeignKey(Products, on_delete=models.CASCADE, null=True)
    tipo_producto = models.ForeignKey(TypeSuscriptionAccounts, on_delete=models.CASCADE)
    tiempo_alquiler = models.CharField(max_length=100, default="")
    stock = models.IntegerField(default=0)
    duracion_dias_alquiler = models.IntegerField(default=0)
    precio = models.IntegerField()
    estado = models.BooleanField(default=True)

    def __str__(self):
        return str(self.producto.id_product) + " " + str(self.producto.title)

    class Meta:
        verbose_name = 'precio producto suscripción'
        verbose_name_plural = 'Precio producto suscripción'


class VariablesSistema(models.Model):
    id_vairables_sistema = models.AutoField(primary_key=True)
    nombre_variable = models.CharField(max_length=100)
    descripcion = models.TextField(null=True, default=None, blank=True)
    valor = models.TextField()
    url = models.TextField(null=True, default=None, blank=True)
    estado = models.BooleanField(default=True)

    def __str__(self):
        return str(self.nombre_variable)

    class Meta:
        verbose_name = 'variable de sistema'
        verbose_name_plural = 'Variables de sistema'

class Transactions(models.Model):
    id_transaction = models.AutoField(primary_key=True)
    date_transaction = models.DateTimeField(default=datetime.now, blank=True)
    status = models.CharField(max_length=100)
    amount = models.IntegerField()
    payment_id = models.CharField(max_length=100)
    ref_payco = models.CharField(max_length=100)
    request = models.TextField(blank=True, null=True)
    id_invoice = models.CharField(max_length=100)
    user_id = models.ForeignKey(User, on_delete=models.CASCADE)


class Coupon(models.Model):
    DISCOUNT_TYPE_CHOICES = [
        ('PERCENTAGE', 'Porcentaje'),
        ('FIXED_AMOUNT', 'Monto fijo (bono)'),
    ]
    SOURCE_CHOICES = [
        ('MANUAL', 'Manual'),
        ('WELCOME', 'Bienvenida'),
        ('ROULETTE', 'Ruleta'),
        ('MISSION', 'Misión'),
        ('LOYALTY', 'Fidelización'),
        ('CAMPAIGN', 'Campaña'),
        ('ADMIN', 'Administración'),
        ('REFERRAL', 'Referido'),
        ('PREVENTA', 'Preventa'),
    ]

    id_coupon = models.AutoField(primary_key=True)
    name_coupon = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True, null=True, blank=True)
    expiration_date = models.DateTimeField()
    is_valid = models.BooleanField(default=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    game_details = models.ManyToManyField('GameDetail', blank=True, related_name='coupons')
    percentage_off = models.IntegerField(default=0)
    points_given = models.IntegerField(default=0)
    discount_type = models.CharField(max_length=20, choices=DISCOUNT_TYPE_CHOICES, default='PERCENTAGE')
    fixed_amount = models.IntegerField(default=0, help_text='Monto en COP cuando discount_type = FIXED_AMOUNT.')
    source = models.CharField(max_length=30, choices=SOURCE_CHOICES, default='MANUAL')

    class Meta:
        db_table = 'coupons_coupon'
        verbose_name = 'cupón'
        verbose_name_plural = 'cupones'

    def __str__(self):
        return self.name_coupon

    # ------------------------------------------------------------------ #
    #  Which cart items the coupon discounts                               #
    # ------------------------------------------------------------------ #
    def _discount_product_specs(self):
        """Specs from the ``discount_products`` rules: (product_ids, license_ids,
        duration_days).

        ``license_ids`` empty means any licencia of those products. Accepts
        the singular ``licencia`` as an alias of ``license_ids``. ``duration_days``
        is ``None`` (any duration) unless the rule's value sets ``duration_days``
        (accepts a single number or a list) -- needed for products like GAME
        PASS PC, where the same producto_id+licencia_id covers several rental
        durations (30/60/330 días) sold as separate accounts/stock, each with
        its own GameDetail row. Without this, a coupon meant for only the
        330-day pack would also discount the 30 and 60-day ones.
        """
        specs = []
        for rule in self.rules.filter(rule_type='discount_products'):
            v = rule.value if isinstance(rule.value, dict) else {}
            product_ids = set(v.get('product_ids') or [])
            license_ids = set(v.get('license_ids') or [])
            if v.get('licencia') is not None:
                license_ids.add(v['licencia'])
            duration = v.get('duration_days', v.get('duracion_dias_alquiler'))
            duration_days = set(duration) if isinstance(duration, (list, set, tuple)) else (
                {duration} if duration is not None else None
            )
            if product_ids:
                specs.append((product_ids, license_ids, duration_days))
        # Each combination picked in Restricciones stands for every
        # combination of the same product and licencia (e.g. any duration of
        # YouTube Premium "código"). Always on; the old match_all_variants
        # rule is now redundant and kept only for existing data.
        for producto_id, licencia_id in self.game_details.values_list('producto_id', 'licencia_id'):
            specs.append(({producto_id}, {licencia_id}, None))
        return specs

    def is_restricted(self):
        """True when the discount is limited to certain items (game_details
        and/or a ``discount_products`` rule); False = whole cart."""
        return self.game_details.exists() or bool(self._discount_product_specs())

    def item_matches(self, item):
        """Whether a cart item (dict with id_combination, category_id = id_product,
        licencia_id and duracion_dias_alquiler) receives this coupon's discount.
        Unrestricted coupons match every item."""
        if not self.is_restricted():
            return True
        gd_ids = set(self.game_details.values_list('id_game_detail', flat=True))
        if item.get('id_combination') in gd_ids:
            return True
        for product_ids, license_ids, duration_days in self._discount_product_specs():
            if item.get('category_id') in product_ids and (
                not license_ids or item.get('licencia_id') in license_ids
            ) and (
                duration_days is None or item.get('duracion_dias_alquiler') in duration_days
            ):
                return True
        return False

    # ------------------------------------------------------------------ #
    #  Rule evaluation                                                     #
    # ------------------------------------------------------------------ #
    def validate_coupon(self, user, cart_total, cart_items, payment_method=None):
        """
        Evaluate all CouponRule objects linked to this coupon.

        Parameters
        ----------
        user            : django.contrib.auth.models.User
        cart_total      : numeric  – total monetary value of the cart
        cart_items      : list[dict] – each dict may have keys:
                          'product_id', 'category_id', 'quantity'
        payment_method  : str | None

        Returns
        -------
        (is_valid: bool, reason: str)
        """
        if not self.is_valid:
            return False, 'El cupón no está activo.'

        if timezone.now() > self.expiration_date:
            return False, 'El cupón ha expirado.'

        if self.user_id and self.user_id != user.pk:
            return False, 'Este cupón no es válido para tu cuenta.'

        if self.is_restricted() and not any(self.item_matches(item) for item in cart_items):
            return False, 'El cupón no aplica a los productos del carrito.'

        for rule in self.rules.select_related():
            valid, reason = rule.evaluate(user, cart_total, cart_items)
            if not valid:
                return False, reason

        return True, 'Cupón válido.'


# ------------------------------------------------------------------ #
#  CouponRule                                                          #
# ------------------------------------------------------------------ #

class CouponRule(models.Model):
    class RuleType(models.TextChoices):
        MIN_ORDER_AMOUNT   = 'min_order_amount',   'Monto mínimo de orden'
        MAX_ORDER_AMOUNT   = 'max_order_amount',   'Monto máximo de orden'
        MIN_ITEM_QUANTITY  = 'min_item_quantity',  'Cantidad mínima de ítems'
        ALLOWED_CATEGORIES = 'allowed_categories', 'Categorías permitidas'
        FIRST_PURCHASE_ONLY = 'first_purchase_only', 'Solo primera compra'
        USAGE_LIMIT_TOTAL  = 'usage_limit_total',  'Límite de usos totales'
        USAGE_LIMIT_PER_USER = 'usage_limit_per_user', 'Límite de usos por usuario'
        DAY_OF_WEEK        = 'day_of_week',        'Día de la semana'
        REQUIRES_PRODUCT   = 'requires_product',   'Requiere producto en el carrito'
        MAX_DISCOUNTED_ITEMS = 'max_discounted_items', 'Máximo de ítems con descuento'
        MATCHING_LICENSE_TO_ANCHOR = 'matching_license_to_anchor', 'Licencia del regalo debe igualar la licencia de la compra ancla'
        DISCOUNT_PRODUCTS  = 'discount_products',  'Producto con descuento (por producto/licencia)'
        MATCH_ALL_VARIANTS = 'match_all_variants', 'Aplicar a todas las variantes (mismo producto y licencia)'

    class Operator(models.TextChoices):
        GTE     = 'gte',     'Mayor o igual (>=)'
        LTE     = 'lte',     'Menor o igual (<=)'
        EQ      = 'eq',      'Igual (=)'
        IN      = 'in',      'En lista (in)'
        BETWEEN = 'between', 'Entre (between)'

    coupon = models.ForeignKey(
        Coupon, on_delete=models.CASCADE, related_name='rules'
    )
    rule_type = models.CharField(
        max_length=50, choices=RuleType.choices, verbose_name='Tipo de regla'
    )
    operator = models.CharField(
        max_length=10, choices=Operator.choices, verbose_name='Operador'
    )
    value = models.JSONField(
        verbose_name='Valor',
        help_text=(
            'JSON con la configuración de la regla. Ejemplos: '
            '{"amount": 50000} | {"quantity": 3} | {"categories": [1,2]} | '
            '{"limit": 5} | {"days": [0,1,2,3,4]} | {"min": 10000, "max": 200000} | '
            '{"amount": 164700, "include_restricted_items": true} (min_order_amount: cuenta el '
            'carrito completo, incluido lo que el propio cupón descuenta -- p.ej. "compra $164.700 '
            'en total, Game Pass incluido, y te lo dejamos al 100%". Sin este flag, el mínimo se mide '
            'excluyendo el precio de los ítems restringidos por el cupón, para que un cupón tipo '
            '"compra X y llévate Y gratis" no se desbloquee a sí mismo agregando solo el regalo) | '
            '{"product_ids": [26, 12]} (requires_product, usa id_product del catálogo) | '
            '{"product_ids": [2], "license_ids": [3]} (discount_products: el descuento solo '
            'aplica a ese producto, y a esas licencias si se indican; license_ids es opcional) | '
            '{"product_ids": [316], "license_ids": [4], "duration_days": 330} (discount_products '
            'con duración: solo la variante de esos días, p.ej. GAME PASS PC 330 días vs 30/60 — '
            'sin esto, la regla aplica a cualquier duración de ese producto/licencia; no usar '
            '"Restricciones > Productos específicos" para esto, porque cada cuenta/stock es una '
            'fila distinta y deja de coincidir en cuanto esa cuenta puntual se vende) | '
            '{"all": true} (match_all_variants: cada combinación elegida en Restricciones '
            'cubre todas las combinaciones con su mismo producto y licencia)'
        ),
    )

    class Meta:
        verbose_name = 'regla de cupón'
        verbose_name_plural = 'reglas de cupón'

    def __str__(self):
        return f'{self.get_rule_type_display()} [{self.get_operator_display()}]'

    def clean(self):
        super().clean()
        if not isinstance(self.value, dict):
            raise ValidationError({
                'value': (
                    'El valor debe ser un objeto JSON (diccionario), no un número, '
                    'texto o lista suelta. Ejemplos: {"amount": 50000} | {"limit": 5}.'
                )
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def _total_sin_regalo(self, cart_total, cart_items):
        """Monto de la compra sin contar lo que el propio cupon regala.

        Un cupon que restringe su descuento a ciertas combinaciones
        (game_details) las esta usando como premio: "compra X y llevate Y".
        Si el umbral se midiera sobre el carrito completo, el precio del
        premio ayudaria a alcanzarlo, y bastaria con agregarlo al carrito
        para cumplir la condicion que supuestamente lo desbloquea -- con un
        premio de $199.990 y un umbral de $99.000, cualquier juego suelto
        basta. Por eso el umbral mira solo lo que el cliente si paga.

        Un cupon sin game_details descuenta sobre todo el carrito: no hay
        premio que separar y el total queda igual que siempre, asi que los
        cupones que ya existen no cambian de comportamiento.
        """
        if not self.coupon.is_restricted():
            return cart_total
        gift_total = sum(
            item.get('pago_hoy', 0) for item in cart_items
            if self.coupon.item_matches(item)
        )
        return cart_total - gift_total

    def evaluate(self, user, cart_total, cart_items):
        """
        Evaluate this single rule.

        Returns
        -------
        (is_valid: bool, reason: str)
        """
        rt = self.rule_type
        op = self.operator
        v  = self.value or {}

        # --- min_order_amount -------------------------------------------
        if rt == self.RuleType.MIN_ORDER_AMOUNT:
            amount = v.get('amount', 0)
            # include_restricted_items=true mide el carrito completo (p.ej.
            # "compra $164.700 en total, Game Pass incluido, y te lo
            # dejamos al 100%"). Sin el flag, por defecto se excluye el
            # precio de lo que el cupon mismo descuenta (ver
            # _total_sin_regalo) -- necesario para cupones tipo "compra X y
            # llevate Y gratis", donde el regalo no debe contar para
            # desbloquearse a si mismo.
            purchase_total = cart_total if v.get('include_restricted_items') else self._total_sin_regalo(cart_total, cart_items)
            if op == self.Operator.GTE:
                if purchase_total >= amount:
                    return True, ''
                return False, f'El monto mínimo de la orden debe ser {amount}.'
            if op == self.Operator.BETWEEN:
                min_val = v.get('min', 0)
                max_val = v.get('max', float('inf'))
                if min_val <= purchase_total <= max_val:
                    return True, ''
                return False, f'El monto de la orden debe estar entre {min_val} y {max_val}.'

        # --- max_order_amount -------------------------------------------
        elif rt == self.RuleType.MAX_ORDER_AMOUNT:
            amount = v.get('amount', float('inf'))
            if op == self.Operator.LTE:
                if cart_total <= amount:
                    return True, ''
                return False, f'El monto máximo de la orden es {amount}.'
            if op == self.Operator.BETWEEN:
                min_val = v.get('min', 0)
                max_val = v.get('max', float('inf'))
                if min_val <= cart_total <= max_val:
                    return True, ''
                return False, f'El monto de la orden debe estar entre {min_val} y {max_val}.'

        # --- min_item_quantity ------------------------------------------
        elif rt == self.RuleType.MIN_ITEM_QUANTITY:
            min_qty   = v.get('quantity', 0)
            total_qty = sum(item.get('quantity', 1) for item in cart_items)
            if op == self.Operator.GTE:
                if total_qty >= min_qty:
                    return True, ''
                return False, f'Se requieren al menos {min_qty} ítems en el carrito.'
            if op == self.Operator.EQ:
                if total_qty == min_qty:
                    return True, ''
                return False, f'Se requieren exactamente {min_qty} ítems en el carrito.'
            if op == self.Operator.BETWEEN:
                max_qty = v.get('max', float('inf'))
                if min_qty <= total_qty <= max_qty:
                    return True, ''
                return False, f'La cantidad de ítems debe estar entre {min_qty} y {max_qty}.'

        # --- allowed_categories -----------------------------------------
        elif rt == self.RuleType.ALLOWED_CATEGORIES:
            allowed        = v.get('categories', [])
            cart_categories = {item.get('category_id') for item in cart_items}
            if op == self.Operator.IN:
                if cart_categories & set(allowed):
                    return True, ''
                return False, 'Ningún ítem del carrito pertenece a las categorías permitidas.'

        # --- first_purchase_only ----------------------------------------
        elif rt == self.RuleType.FIRST_PURCHASE_ONLY:
            has_purchases = SaleDetail.objects.filter(usuario=user).exists()
            if not has_purchases:
                return True, ''
            return False, 'Este cupón es válido solo para la primera compra.'

        # --- usage_limit_total ------------------------------------------
        elif rt == self.RuleType.USAGE_LIMIT_TOTAL:
            limit      = v.get('limit', 0)
            total_used = CouponRedemption.objects.filter(coupon=self.coupon).count()
            if op in (self.Operator.LTE, self.Operator.EQ):
                if total_used < limit:
                    return True, ''
            return False, 'El cupón ha alcanzado el límite máximo de usos.'

        # --- usage_limit_per_user ---------------------------------------
        elif rt == self.RuleType.USAGE_LIMIT_PER_USER:
            limit    = v.get('limit', 1)
            user_used = CouponRedemption.objects.filter(
                coupon=self.coupon, user=user
            ).count()
            if op in (self.Operator.LTE, self.Operator.EQ):
                if user_used < limit:
                    return True, ''
            return False, 'Has alcanzado el límite de usos de este cupón.'

        # --- day_of_week ------------------------------------------------
        elif rt == self.RuleType.DAY_OF_WEEK:
            allowed_days = v.get('days', [])  # 0=Monday … 6=Sunday
            current_day  = timezone.now().weekday()
            if op == self.Operator.IN:
                if current_day in allowed_days:
                    return True, ''
                day_names    = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
                allowed_names = ', '.join(day_names[d] for d in allowed_days if 0 <= d <= 6)
                return False, f'El cupón solo es válido los siguientes días: {allowed_names}.'

        # --- requires_product --------------------------------------------
        elif rt == self.RuleType.REQUIRES_PRODUCT:
            required_product_ids = set(v.get('product_ids', []))
            if not required_product_ids:
                return True, ''
            cart_combination_ids = [item.get('id_combination') for item in cart_items if item.get('id_combination')]
            cart_product_ids = set(
                GameDetail.objects.filter(id_game_detail__in=cart_combination_ids)
                .values_list('producto_id', flat=True)
            )
            if op == self.Operator.IN:
                if cart_product_ids & required_product_ids:
                    return True, ''
                return False, 'Este cupón requiere que compres uno de los productos exigidos junto con este.'

        # --- max_discounted_items -----------------------------------------
        # Not an eligibility gate — always passes here. It caps how many
        # matching cart items actually get the discount; that capping
        # happens where the price is computed (_calculate_cart_amount),
        # not in this pass/fail check.
        elif rt == self.RuleType.MAX_DISCOUNTED_ITEMS:
            return True, ''

        # --- matching_license_to_anchor -------------------------------------
        # Not an eligibility gate either — always passes here. Whether a
        # given gift item's licencia (Primaria/Secundaria) matches the
        # licencia of an anchor item actually in the cart is a per-item
        # filter, not a whole-cart pass/fail, so it's resolved where
        # eligible_items is built in _calculate_cart_amount, same reason
        # max_discounted_items lives there instead of here.
        elif rt == self.RuleType.MATCHING_LICENSE_TO_ANCHOR:
            return True, ''

        # --- discount_products ------------------------------------------
        # Not a gate: it only narrows which items get the discount (see
        # Coupon.item_matches). Whether the cart has a matching item is
        # checked once in Coupon.validate_coupon.
        elif rt == self.RuleType.DISCOUNT_PRODUCTS:
            return True, ''

        # --- match_all_variants -----------------------------------------
        # Also not a gate: it widens which items count as the ones picked in
        # Restricciones (see Coupon._discount_product_specs).
        elif rt == self.RuleType.MATCH_ALL_VARIANTS:
            return True, ''

        # Fallback – unknown / unhandled combination passes silently
        return True, ''


# ------------------------------------------------------------------ #
#  CouponRedemption                                                    #
# ------------------------------------------------------------------ #

class CouponRedemption(models.Model):
    coupon = models.ForeignKey(
        Coupon, on_delete=models.CASCADE, related_name='redemptions', verbose_name='Cupón'
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='coupon_redemptions',
        verbose_name='Usuario',
    )
    order_id    = models.CharField(max_length=100, verbose_name='ID de orden')
    redeemed_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de uso')

    class Meta:
        verbose_name        = 'uso de cupón'
        verbose_name_plural = 'usos de cupón'
        ordering            = ['-redeemed_at']
        indexes             = [models.Index(fields=['coupon', 'user'])]

    def __str__(self):
        return f'{self.coupon.name_coupon} – {self.user.username} – {self.order_id}'


# ------------------------------------------------------------------ #
#  CouponPurgeLog                                                      #
# ------------------------------------------------------------------ #

class CouponPurgeLog(models.Model):
    """Contador agregado de cupones vencidos-sin-usar que fueron purgados.

    Una fila por (source, period), nunca una fila por cupón: así el conteo
    histórico de "generados vs usados" no se pierde al purgar, sin que esta
    tabla crezca con el volumen de cupones. Tabla creada a mano vía SQL
    directo (managed = False), no vía migrate — igual que ProductAlias, ver
    nota en products/models.py sobre esta app sin migraciones.
    """

    source = models.CharField(max_length=30, choices=Coupon.SOURCE_CHOICES)
    period = models.CharField(max_length=7, help_text='Mes en formato YYYY-MM, según created_at del cupón purgado.')
    count = models.IntegerField(default=0)

    class Meta:
        managed = False
        db_table = 'products_couponpurgelog'
        verbose_name = 'purga de cupones'
        verbose_name_plural = 'Purgas de cupones (histórico agregado)'
        unique_together = [('source', 'period')]
        ordering = ['-period', 'source']

    def __str__(self):
        return f'{self.source} {self.period}: {self.count}'


# ------------------------------------------------------------------ #
#  Proxy model – Productos Destacados                                  #
# ------------------------------------------------------------------ #

class ProductoDestacado(Products):
    """Proxy model used exclusively by the Productos Destacados admin page."""

    class Meta:
        proxy = True
        verbose_name = 'Producto Destacado'
        verbose_name_plural = 'Productos Destacados'


# ------------------------------------------------------------------ #
#  Proxy model – Productos Oferta de la Semana                        #
# ------------------------------------------------------------------ #

class ProductoOfertaSemana(Products):
    """Proxy model used exclusively by the Oferta de la Semana admin page."""

    class Meta:
        proxy = True
        verbose_name = 'Producto Oferta de la Semana'
        verbose_name_plural = 'Productos Oferta de la Semana'


# ------------------------------------------------------------------ #
#  Proxy model – Inventario de GameDetail                              #
# ------------------------------------------------------------------ #

class GameDetailInventario(GameDetail):
    """Proxy model for the Inventario de Productos admin page."""

    class Meta:
        proxy = True
        verbose_name = 'Inventario de Producto'
        verbose_name_plural = 'Inventario de Productos'


# ------------------------------------------------------------------ #
#  Alias de producto (para busqueda por nombres alternativos)        #
# ------------------------------------------------------------------ #

class ProductAlias(models.Model):
    """Apunta a la tabla products_productalias, que ya existe y es usada
    por el servicio hc-fastapi (SQLAlchemy) para busqueda por alias en la
    tienda. Django NO debe gestionar (crear/alterar/borrar) esta tabla:
    managed = False evita que aparezca en makemigrations/migrate."""
    alias = models.CharField(max_length=200)
    producto = models.ForeignKey(
        Products, on_delete=models.DO_NOTHING, db_column='producto_id', related_name='alias_set'
    )
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'products_productalias'
        verbose_name = 'un alias de producto'
        verbose_name_plural = 'Alias de productos'

    def __str__(self):
        return self.alias


# ------------------------------------------------------------------ #
#  Cuotas y reserva (ver docs/cuotas-y-reserva.md)                    #
# ------------------------------------------------------------------ #

def generar_token_plan():
    """Token opaco para el enlace de pago sin login
    (https://www.hardcoregames.co/pagos/<token>). 32 bytes url-safe: la
    probabilidad de colisión es despreciable, no hace falta reintentar."""
    return secrets.token_urlsafe(32)


class PaymentPlan(models.Model):
    """Un plan de cuotas o de reserva sobre una variante (GameDetail). Tabla
    creada a mano vía SQL directo (ver products/sql/2026-09-cuotas-reserva.sql),
    igual que ProductAlias/CouponPurgeLog -- managed = False evita que
    aparezca en makemigrations/migrate en esta app, que no tiene migraciones."""

    TIPO_CUOTAS = 'cuotas'
    TIPO_RESERVA = 'reserva'
    TIPO_CHOICES = (
        (TIPO_CUOTAS, 'Cuotas'),
        (TIPO_RESERVA, 'Reserva'),
    )

    ESTADO_ACTIVO = 'activo'
    ESTADO_COMPLETADO = 'completado'
    ESTADO_EN_MORA = 'en_mora'
    ESTADO_RETIRADO = 'retirado'
    ESTADO_CANCELADO = 'cancelado'
    ESTADO_ESPERANDO_STOCK = 'esperando_stock'
    ESTADO_ASIGNADO = 'asignado'
    ESTADO_PENDIENTE_PAGO = 'pendiente_pago'
    ESTADO_CHOICES = (
        (ESTADO_ACTIVO, 'Activo'),
        (ESTADO_COMPLETADO, 'Completado'),
        (ESTADO_EN_MORA, 'En mora'),
        (ESTADO_RETIRADO, 'Retirado'),
        (ESTADO_CANCELADO, 'Cancelado'),
        (ESTADO_ESPERANDO_STOCK, 'Esperando stock'),
        (ESTADO_ASIGNADO, 'Asignado'),
        (ESTADO_PENDIENTE_PAGO, 'Pendiente de pago'),
    )

    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(User, on_delete=models.DO_NOTHING, db_column='user_id', related_name='payment_plans')
    gamedetail = models.ForeignKey(
        GameDetail, on_delete=models.DO_NOTHING, db_column='gamedetail_id', related_name='payment_plans'
    )
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES)
    titulo_snapshot = models.CharField(max_length=300, default='', blank=True)
    precio_total = models.IntegerField()
    descuento = models.IntegerField(default=0)
    num_cuotas = models.IntegerField(default=1)
    valor_cuota = models.IntegerField(default=0)
    cuota_inicial = models.IntegerField(null=True, blank=True)
    monto_reserva = models.IntegerField(null=True, blank=True)
    total_pagado = models.IntegerField(default=0)
    mora_acumulada = models.IntegerField(default=0)
    mora_exenta = models.BooleanField(default=False)
    retirado = models.BooleanField(default=False)
    token = models.CharField(max_length=64, unique=True, default=generar_token_plan)
    transaction_origen = models.ForeignKey(
        Transactions, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='transaction_origen_id', related_name='planes_originados',
    )
    saledetail = models.ForeignKey(
        SaleDetail, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='saledetail_id', related_name='payment_plan',
    )
    cuenta_asignada = models.ForeignKey(
        ProductAccounts, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='cuenta_asignada_id', related_name='planes_asignados',
    )
    fecha_asignacion = models.DateTimeField(null=True, blank=True)
    fecha_limite_pago = models.DateTimeField(null=True, blank=True)
    notas = models.TextField(default='', blank=True)
    fecha_creacion = models.DateTimeField(default=timezone.now)
    fecha_actualizacion = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'products_paymentplan'
        verbose_name = 'plan de pago'
        verbose_name_plural = 'Planes de pago (cuotas y reserva)'

    def __str__(self):
        return f'Plan #{self.pk} ({self.get_tipo_display()}) — {self.titulo_snapshot}'

    def esta_completado(self):
        return self.total_pagado + self.descuento >= self.precio_total


class PaymentInstallment(models.Model):
    """Una cuota (o el saldo de una reserva) dentro de un PaymentPlan. Misma
    nota de managed=False que PaymentPlan."""

    ESTADO_PENDIENTE = 'pendiente'
    ESTADO_PAGADA = 'pagada'
    ESTADO_CANCELADA = 'cancelada'
    ESTADO_CHOICES = (
        (ESTADO_PENDIENTE, 'Pendiente'),
        (ESTADO_PAGADA, 'Pagada'),
        (ESTADO_CANCELADA, 'Cancelada'),
    )

    id = models.AutoField(primary_key=True)
    plan = models.ForeignKey(PaymentPlan, on_delete=models.CASCADE, db_column='plan_id', related_name='cuotas')
    numero = models.IntegerField()
    monto = models.IntegerField()
    mora = models.IntegerField(default=0)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    estado = models.CharField(max_length=12, default=ESTADO_PENDIENTE, choices=ESTADO_CHOICES)
    fecha_pago = models.DateTimeField(null=True, blank=True)
    transaction = models.ForeignKey(
        Transactions, null=True, blank=True, on_delete=models.DO_NOTHING, db_column='transaction_id',
        related_name='pagos_cuota',
    )
    metodo = models.CharField(max_length=30, null=True, blank=True)
    ultimo_recordatorio = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'products_paymentinstallment'
        verbose_name = 'cuota de plan de pago'
        verbose_name_plural = 'Cuotas de planes de pago'
        unique_together = [('plan', 'numero')]
        ordering = ['plan', 'numero']

    def __str__(self):
        return f'Cuota {self.numero} del plan #{self.plan_id}'


class AlegraInvoice(models.Model):
    """Estado de la factura electrónica (Alegra/DIAN) de una venta. Una fila por
    Transactions facturable (contado, total > ALEGRA_MIN_AMOUNT). La unicidad de
    `transaction` es la idempotencia: una venta nunca se factura dos veces.
    managed = False igual que PaymentPlan: el esquema vive en
    products/sql/2026-10-alegra-facturas.sql."""

    ESTADO_PENDIENTE = 'pendiente'
    ESTADO_EMITIDA = 'emitida'
    ESTADO_BORRADOR = 'borrador'
    ESTADO_FALLIDA = 'fallida'
    ESTADO_CHOICES = (
        (ESTADO_PENDIENTE, 'Pendiente'),
        (ESTADO_EMITIDA, 'Emitida'),
        (ESTADO_BORRADOR, 'Borrador (sin emitir)'),
        (ESTADO_FALLIDA, 'Fallida (agotó reintentos)'),
    )

    id = models.AutoField(primary_key=True)
    transaction = models.OneToOneField(
        Transactions, on_delete=models.DO_NOTHING, db_column='transaction_id', related_name='factura_alegra',
    )
    estado = models.CharField(max_length=12, default=ESTADO_PENDIENTE, choices=ESTADO_CHOICES)
    monto = models.IntegerField()
    items_json = models.TextField(default='[]')
    alegra_id = models.CharField(max_length=40, null=True, blank=True)
    numero = models.CharField(max_length=40, null=True, blank=True)
    intentos = models.IntegerField(default=0)
    ultimo_error = models.TextField(default='', blank=True)
    fecha_creacion = models.DateTimeField(default=timezone.now)
    fecha_actualizacion = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'products_alegrainvoice'
        verbose_name = 'factura electrónica (Alegra)'
        verbose_name_plural = 'Facturas electrónicas (Alegra)'

    def __str__(self):
        return f'Factura Alegra tx#{self.transaction_id} ({self.estado})'


class Aliado(models.Model):
    """Negocio aliado cuyo codigo de descuento se desbloquea al comprar en HG.
    Tabla creada a mano (products/sql/2026-10-alianzas.sql), managed = False
    por la misma razon que PaymentPlan."""

    id = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=120)
    categoria = models.CharField(max_length=60, default='', blank=True)
    logo_url = models.CharField(max_length=500, default='', blank=True)
    url = models.URLField(max_length=300, default='', blank=True,
                          help_text='Pagina del aliado (sitio web o Instagram). Debe empezar por https://')
    beneficio = models.CharField(max_length=200, help_text='Ej.: 15% en ropa deportiva')
    condiciones = models.TextField(default='', blank=True)
    secreto = models.IntegerField(
        help_text='3 digitos (100-999). Solo lo conocen el aliado y HG: con el se calcula el codigo del mes.')
    codigo_fijo = models.CharField(
        max_length=40, default='', blank=True,
        help_text='Si lo llenas, reemplaza al codigo automatico (no cambia cada mes).')
    activo = models.BooleanField(default=True)
    orden = models.IntegerField(default=0)
    fecha_creacion = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'products_aliado'
        verbose_name = 'aliado'
        verbose_name_plural = 'Aliados (beneficios)'

    def __str__(self):
        return self.nombre

    def clean(self):
        if self.secreto is not None and not 100 <= self.secreto <= 999:
            raise ValidationError({'secreto': 'Debe tener 3 digitos (100 a 999).'})


class AliadoApertura(models.Model):
    """Una apertura de la tarjeta de un aliado por un cliente desbloqueado."""

    id = models.AutoField(primary_key=True)
    aliado = models.ForeignKey(Aliado, on_delete=models.DO_NOTHING, db_column='aliado_id', related_name='aperturas')
    user = models.ForeignKey(User, on_delete=models.DO_NOTHING, db_column='user_id')
    mes = models.DateField()
    fecha = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'products_aliadoapertura'


# ------------------------------------------------------------------ #
#  Cambio de producto (ver products/cambios.py)                       #
# ------------------------------------------------------------------ #

def generar_token_cambio():
    """Token opaco del enlace de pago https://www.hardcoregames.co/cambio/<token>."""
    return secrets.token_urlsafe(32)


class ProductChange(models.Model):
    """Un cambio de producto sobre una venta ya entregada (SaleDetail). Lo
    crea un admin; el cliente solo paga la diferencia con el enlace. Tabla
    creada a mano (products/sql/2026-11-cambio-producto.sql), managed = False
    como PaymentPlan/ProductAlias."""

    ESTADO_PENDIENTE_PAGO = 'pendiente_pago'
    ESTADO_PAGADO_SIN_STOCK = 'pagado_sin_stock'
    ESTADO_APLICADO = 'aplicado'
    ESTADO_VENCIDO = 'vencido'
    ESTADO_CANCELADO = 'cancelado'
    ESTADO_CHOICES = (
        (ESTADO_PENDIENTE_PAGO, 'Pendiente de pago'),
        (ESTADO_PAGADO_SIN_STOCK, 'Pagado, sin stock para entregar'),
        (ESTADO_APLICADO, 'Aplicado'),
        (ESTADO_VENCIDO, 'Vencido'),
        (ESTADO_CANCELADO, 'Cancelado'),
    )

    id = models.AutoField(primary_key=True)
    saledetail = models.ForeignKey(
        SaleDetail, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='saledetail_id', related_name='cambios',
    )
    user = models.ForeignKey(User, on_delete=models.DO_NOTHING, db_column='user_id', related_name='cambios_producto')
    old_gamedetail = models.ForeignKey(
        GameDetail, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='old_gamedetail_id', related_name='cambios_salientes',
    )
    new_gamedetail = models.ForeignKey(
        GameDetail, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='new_gamedetail_id', related_name='cambios_entrantes',
    )
    old_cuenta = models.ForeignKey(
        ProductAccounts, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='old_cuenta_id', related_name='+',
    )
    titulo_anterior = models.CharField(max_length=300, default='', blank=True)
    titulo_nuevo = models.CharField(max_length=300, default='', blank=True)
    precio_anterior = models.IntegerField(default=0)
    precio_nuevo = models.IntegerField(default=0)
    monto = models.IntegerField(default=0, help_text='Lo que paga el cliente. 0 = sin diferencia.')
    saldo_a_favor = models.IntegerField(default=0, help_text='Se acredita al cliente si el producto nuevo es mas barato.')
    estado = models.CharField(max_length=25, choices=ESTADO_CHOICES, default=ESTADO_PENDIENTE_PAGO)
    token = models.CharField(max_length=64, unique=True, default=generar_token_cambio)
    excepcion_ventana = models.BooleanField(default=False)
    anterior_liberado = models.BooleanField(default=False)
    creado_por = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='creado_por_id', related_name='+',
    )
    transaction = models.ForeignKey(
        Transactions, null=True, blank=True, on_delete=models.DO_NOTHING,
        db_column='transaction_id', related_name='+',
    )
    nota = models.TextField(default='', blank=True)
    created_at = models.DateTimeField(default=datetime.now)
    expires_at = models.DateTimeField()
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'products_productchange'
        verbose_name = 'un cambio de producto'
        verbose_name_plural = 'Cambios de producto'
        ordering = ['-id']

    def __str__(self):
        return f'Cambio #{self.pk}: {self.titulo_anterior} -> {self.titulo_nuevo}'
