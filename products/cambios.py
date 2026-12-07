"""Cambio de producto sobre una venta ya entregada.

Caso de uso: el cliente compró un producto que no era. Un admin crea el
cambio desde el admin de Django (SalesDetailAdmin), el cliente recibe un
enlace `https://www.hardcoregames.co/cambio/<token>`, paga la diferencia (si
la hay) por Bold o Bre-B y el producto nuevo se entrega solo.

Reglas acordadas con el dueño (16/11/2026):
- Solo un admin inicia el cambio.
- Más caro: el cliente paga la diferencia. Igual: se entrega al instante.
  Más barato: queda saldo a favor (balance_exchange), sin reembolso.
- Ventana de 72 horas desde la compra, con "excepción" del admin.
- Un solo cambio por venta; no aplica a cuotas, reservas ni suscripciones.
- La cuenta anterior NO se libera sola: el admin la libera a mano
  (acción "Marcar producto anterior como liberado").
- Enlace de pago válido 48 horas.

Reutiliza el mismo patrón de las cuotas (docs/cuotas-y-reserva.md §4.4): la
transacción lleva `"tipo": "cambio"` en su request y los webhooks de Bold y
de Bre-B la despachan a `confirm_change_payment` en vez de `confirm_sale`.
"""
import json
import logging
import os
from datetime import timedelta

import requests
from django.db import connection, transaction as db_transaction
from django.db.models import F
from django.utils import timezone

from products.models import GameDetail, PaymentPlan, ProductChange, SaleDetail, Transactions

logger = logging.getLogger(__name__)

VENTANA_HORAS = 72
VIGENCIA_ENLACE_HORAS = 48
TIPOS_SUSCRIPCION = (2, 3)  # ProductsType: 2 = Suscripción, 3 = suscripcion general

VENTAS_WEBHOOK_URL = os.getenv("VENTAS_WEBHOOK_URL", "https://ventas.srv936408.hstgr.cloud/webhooks/bold/")
TRANSFERENCIA_PAYMENT_ID = "transferencia_brebb"


class CambioError(Exception):
    """Error de validación con un mensaje que el admin puede leer tal cual."""


def titulo_combinacion(gd):
    titulo = gd.producto.title if gd.producto else "Producto"
    return f"{titulo} | {gd.licencia} | {gd.consola}"


def _es_suscripcion_o_alquiler(gd):
    if not gd:
        return False
    if gd.duracion_dias_alquiler and int(gd.duracion_dias_alquiler) > 0:
        return True
    return bool(gd.producto and getattr(gd.producto, "type_id_id", None) in TIPOS_SUSCRIPCION)


def validar_cambio(sale, nuevo_gd, excepcion=False):
    """Lanza CambioError si el cambio no se puede crear. Devuelve None si sí."""
    if sale is None or sale.usuario_id is None:
        raise CambioError("La venta no existe o no tiene cliente.")
    if sale.combinacion_id is None:
        raise CambioError("La venta no tiene una combinación asociada.")
    if nuevo_gd is None:
        raise CambioError("Elige el producto nuevo.")
    if nuevo_gd.pk == sale.combinacion_id:
        raise CambioError("El producto nuevo es el mismo que ya compró.")

    if PaymentPlan.objects.filter(saledetail_id=sale.pk).exists():
        raise CambioError("Esta venta es de cuotas o reserva: no admite cambio de producto.")
    if sale.fecha_vencimiento is not None or _es_suscripcion_o_alquiler(sale.combinacion):
        raise CambioError("Las suscripciones y alquileres no admiten cambio de producto.")
    if _es_suscripcion_o_alquiler(nuevo_gd):
        raise CambioError("El producto nuevo es una suscripción o alquiler: no se puede cambiar a ese.")

    if ProductChange.objects.filter(
        saledetail_id=sale.pk,
        estado__in=[ProductChange.ESTADO_PENDIENTE_PAGO, ProductChange.ESTADO_PAGADO_SIN_STOCK,
                    ProductChange.ESTADO_APLICADO],
    ).exists():
        raise CambioError("Esta venta ya tiene un cambio (pendiente o aplicado). Solo se permite uno por compra.")

    if not excepcion:
        limite = sale.fecha_venta + timedelta(hours=VENTANA_HORAS)
        if timezone.now() > limite:
            raise CambioError(
                f"Pasaron más de {VENTANA_HORAS} horas desde la compra. "
                "Marca 'Excepción de ventana' si quieres hacerlo igual."
            )

    if (nuevo_gd.stock or 0) <= 0 or nuevo_gd.cuenta_id is None:
        raise CambioError("El producto nuevo no tiene stock disponible.")


def calcular_montos(sale, nuevo_gd, monto_manual=None):
    """(precio_anterior, precio_nuevo, monto, saldo_a_favor). Si el admin
    escribió un monto manual, ese manda; si no, la diferencia de precios de
    catálogo de hoy."""
    precio_anterior = sale.combinacion.precio_contado()
    precio_nuevo = nuevo_gd.precio_contado()
    if monto_manual is not None:
        monto_manual = int(monto_manual)
        if monto_manual < 0:
            raise CambioError("El monto a cobrar no puede ser negativo.")
        return precio_anterior, precio_nuevo, monto_manual, 0
    diferencia = precio_nuevo - precio_anterior
    if diferencia > 0:
        return precio_anterior, precio_nuevo, diferencia, 0
    return precio_anterior, precio_nuevo, 0, -diferencia


def crear_cambio(sale, nuevo_gd, creado_por, excepcion=False, monto_manual=None, nota=""):
    """Crea el cambio. Si no hay nada que cobrar, lo aplica en el acto."""
    validar_cambio(sale, nuevo_gd, excepcion=excepcion)
    precio_anterior, precio_nuevo, monto, saldo = calcular_montos(sale, nuevo_gd, monto_manual)

    ahora = timezone.now()
    cambio = ProductChange.objects.create(
        saledetail=sale,
        user=sale.usuario,
        old_gamedetail=sale.combinacion,
        new_gamedetail=nuevo_gd,
        old_cuenta=sale.cuenta,
        titulo_anterior=titulo_combinacion(sale.combinacion),
        titulo_nuevo=titulo_combinacion(nuevo_gd),
        precio_anterior=precio_anterior,
        precio_nuevo=precio_nuevo,
        monto=monto,
        saldo_a_favor=saldo,
        estado=ProductChange.ESTADO_PENDIENTE_PAGO,
        excepcion_ventana=bool(excepcion),
        creado_por=creado_por,
        nota=nota or "",
        created_at=ahora,
        expires_at=ahora + timedelta(hours=VIGENCIA_ENLACE_HORAS),
    )
    if monto == 0:
        aplicar_cambio(cambio.pk)
        cambio.refresh_from_db()
    return cambio


def url_cambio(cambio):
    return f"https://www.hardcoregames.co/cambio/{cambio.token}"


def esta_vigente(cambio):
    return cambio.estado == ProductChange.ESTADO_PENDIENTE_PAGO and cambio.expires_at > timezone.now()


def marcar_vencido_si_corresponde(cambio):
    if cambio.estado == ProductChange.ESTADO_PENDIENTE_PAGO and cambio.expires_at <= timezone.now():
        ProductChange.objects.filter(pk=cambio.pk, estado=ProductChange.ESTADO_PENDIENTE_PAGO).update(
            estado=ProductChange.ESTADO_VENCIDO
        )
        cambio.estado = ProductChange.ESTADO_VENCIDO
    return cambio


# ---------------------------------------------------------------------------
# Despacho desde los webhooks de pago
# ---------------------------------------------------------------------------

def _request_json(transaction):
    if not transaction or not transaction.request:
        return {}
    try:
        return json.loads(transaction.request)
    except (TypeError, ValueError):
        return {}


def referencia_original(cambio):
    """id_invoice de la compra original sobre la que se hizo el cambio.

    SaleDetail no guarda su transacción, así que se busca la última compra
    aprobada del mismo usuario, anterior a la venta, cuyo carrito incluía la
    combinación vieja (old_gamedetail). La usa el panel de ventas para sumar la
    diferencia del cambio a la venta original en vez de crear una venta aparte."""
    sale = cambio.saledetail
    if not sale or not cambio.old_gamedetail_id:
        return None
    limite = (sale.fecha_venta or timezone.now()) + timedelta(minutes=10)
    candidatas = (
        Transactions.objects
        .filter(user_id_id=sale.usuario_id, status="SALE_APPROVED", date_transaction__lte=limite)
        .order_by("-date_transaction")[:50]
    )
    for t in candidatas:
        data = _request_json(t)
        if data.get("tipo"):
            continue  # pago de un cambio o de una cuota, no una compra
        for item in data.get("data") or []:
            try:
                if int(item.get("id_combination")) == cambio.old_gamedetail_id:
                    return t.id_invoice
            except (TypeError, ValueError):
                continue
    return None


def transaction_es_cambio(transaction):
    """True si esta transacción es el pago de un cambio de producto (creada
    por cambios/transferenciaCreate/ o cambios/boldHash/), no un checkout."""
    return _request_json(transaction).get("tipo") == "cambio"


def autoriza_por_cambio_token(transaction, token):
    """Alternativa al JWT en transferencia_confirmar_envio/transferencia_status
    para una transacción de tipo 'cambio' (el cliente paga sin login)."""
    if not token or not transaction_es_cambio(transaction):
        return False
    cambio_id = _request_json(transaction).get("cambio_id")
    return ProductChange.objects.filter(pk=cambio_id, token=token).exists()


def confirm_change_payment(transaction):
    """Pago verificado por el webhook (Bold o Bre-B): aplica el cambio."""
    data = _request_json(transaction)
    cambio_id = data.get("cambio_id")
    if not cambio_id:
        logger.error("confirm_change_payment: sin cambio_id en la transacción %s", transaction.id_invoice)
        return False
    return aplicar_cambio(cambio_id, transaction=transaction)


# ---------------------------------------------------------------------------
# Entrega
# ---------------------------------------------------------------------------

def _acreditar_saldo(user_id, monto):
    """Suma a balance_exchange (mismo campo que descuenta deduct_balance_exchange
    en views.py; vive solo en la tabla, el modelo Django no lo declara)."""
    if not monto or monto <= 0:
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE users_user_customized SET balance_exchange = COALESCE(balance_exchange, 0) + %s "
            "WHERE user_id = %s",
            [monto, user_id],
        )


def aplicar_cambio(cambio_id, transaction=None):
    """Entrega el producto nuevo sobre la misma venta. Idempotente: si el
    cambio ya está aplicado (webhook repetido) no hace nada. Si no hay stock
    del producto nuevo, deja el cambio en 'pagado_sin_stock' (la plata ya
    entró) para que un admin lo reintente desde el admin."""
    from products import views  # import tardío: views importa este módulo

    with db_transaction.atomic():
        cambio = ProductChange.objects.select_for_update().filter(pk=cambio_id).first()
        if cambio is None:
            logger.error("aplicar_cambio: el cambio %s no existe", cambio_id)
            return False
        if cambio.estado == ProductChange.ESTADO_APLICADO:
            return True
        if cambio.estado not in (ProductChange.ESTADO_PENDIENTE_PAGO, ProductChange.ESTADO_PAGADO_SIN_STOCK,
                                 ProductChange.ESTADO_VENCIDO):
            logger.error("aplicar_cambio: el cambio %s está en estado %s", cambio.pk, cambio.estado)
            return False

        if transaction is not None:
            cambio.transaction = transaction

        sale = SaleDetail.objects.select_for_update().filter(pk=cambio.saledetail_id).first()
        nuevo_gd = GameDetail.objects.select_for_update().filter(pk=cambio.new_gamedetail_id).first()
        if sale is None or nuevo_gd is None:
            cambio.estado = ProductChange.ESTADO_PAGADO_SIN_STOCK
            cambio.nota = (cambio.nota + "\nLa venta o el producto nuevo ya no existen.").strip()
            cambio.save()
            logger.error("aplicar_cambio: venta o producto nuevo ausentes en el cambio %s", cambio.pk)
            return False

        if (nuevo_gd.stock or 0) <= 0 or nuevo_gd.cuenta_id is None:
            cambio.estado = ProductChange.ESTADO_PAGADO_SIN_STOCK
            cambio.save()
            logger.error("aplicar_cambio: sin stock del producto nuevo en el cambio %s", cambio.pk)
            return False

        usuario = sale.usuario
        if usuario and not usuario.is_superuser:
            GameDetail.objects.filter(pk=nuevo_gd.pk).update(stock=F("stock") - 1)

        cuenta_nueva = nuevo_gd.cuenta
        sale.cuenta = cuenta_nueva
        sale.combinacion = nuevo_gd
        sale.producto = nuevo_gd.producto
        sale.save()

        if cambio.saldo_a_favor and usuario:
            _acreditar_saldo(usuario.pk, cambio.saldo_a_favor)

        cambio.estado = ProductChange.ESTADO_APLICADO
        cambio.applied_at = timezone.now()
        cambio.save()

    # Fuera de la transacción de BD: correo y aviso a ventas nunca deben
    # poder deshacer una entrega ya hecha.
    try:
        html = views.build_div_html(
            nuevo_gd.producto, nuevo_gd, cuenta_nueva,
            nuevo_gd.consola.descripcion if nuevo_gd.consola else None,
        )
        encabezado = (
            f'<p style="margin-bottom:14px;"><b>Cambio de producto:</b> {cambio.titulo_anterior} '
            f'&#8594; {cambio.titulo_nuevo}.</p>'
        )
        if cambio.saldo_a_favor:
            saldo_txt = f"${cambio.saldo_a_favor:,.0f}".replace(",", ".")
            encabezado += (
                f'<p style="margin-bottom:14px;">Te acreditamos <b>{saldo_txt}</b> '
                'de saldo a favor para tu próxima compra.</p>'
            )
        views.send_email_notification(sale.usuario_id, encabezado + html)
    except Exception:
        logger.exception("No se pudo enviar el correo del cambio #%s", cambio.pk)

    try:
        _notificar_ventas(cambio, transaction)
    except Exception:
        logger.exception("No se pudo avisar a ventas el cambio #%s", cambio.pk)
    return True


def _notificar_ventas(cambio, transaction):
    """Solo para Bre-B: el pago por Bold ya le llega a ventas por el webhook
    real de Bold (con la descripción del botón). Mismo shape y mismo endpoint
    que _notify_ventas_module en views.py. Nunca tumba la entrega."""
    if not transaction or transaction.payment_id != TRANSFERENCIA_PAYMENT_ID or cambio.monto <= 0:
        return
    payload = {
        "data": {
            "amount": {"total": int(cambio.monto)},
            "payer_email": cambio.user.email,
            "payment_method": "TRANSFERENCIA_BREB",
            "metadata": {
                "reference": transaction.id_invoice,
                "description": f"Cambio: {cambio.titulo_anterior} -> {cambio.titulo_nuevo}",
            },
        }
    }
    response = requests.post(VENTAS_WEBHOOK_URL, json=payload, timeout=15)
    if not response.ok:
        logger.error("Aviso a ventas del cambio #%s falló (%s): %s", cambio.pk, response.status_code, response.text[:300])


def liberar_producto_anterior(cambio):
    """Acción manual del admin: devuelve 1 unidad al stock del producto
    anterior (la cuenta que se le había entregado). Una sola vez por cambio."""
    if cambio.anterior_liberado or not cambio.old_gamedetail_id:
        return False
    user = cambio.user
    if user and not user.is_superuser:
        GameDetail.objects.filter(pk=cambio.old_gamedetail_id).update(stock=F("stock") + 1)
    ProductChange.objects.filter(pk=cambio.pk).update(anterior_liberado=True)
    return True


def correo_enlace(cambio):
    """HTML del correo con el enlace de pago del cambio."""
    url = url_cambio(cambio)
    texto = f"${cambio.monto:,.0f}".replace(",", ".")
    return (
        '<div style="margin-bottom:10px;">'
        f'<h3>Cambio de producto</h3>'
        f'<p>Cambiaremos <b>{cambio.titulo_anterior}</b> por <b>{cambio.titulo_nuevo}</b>.</p>'
        f'<p>Para completar el cambio solo debes pagar la diferencia: <b>{texto}</b>.</p>'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin-top:14px;">'
        '<tr><td align="center" style="background-color:#f5c542;border-radius:5px;padding:10px 22px;">'
        f'<a href="{url}" style="font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#1a1030;'
        'text-decoration:none;font-weight:700;" target="_blank">Pagar y cambiar mi producto &#8594;</a>'
        '</td></tr></table>'
        f'<p style="font-size:12px;color:#777;">El enlace vale {VIGENCIA_ENLACE_HORAS} horas.</p>'
        '</div>'
    )


def enviar_correo_enlace(cambio):
    from products import emails_planes
    emails_planes._enviar(cambio.user.email, correo_enlace(cambio), "Cambio de producto en Hardcore Games")
