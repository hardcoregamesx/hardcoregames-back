"""Endpoints públicos del cambio de producto (ver products/cambios.py).
Montados bajo `products/cambios/` en products/urls.py.

Sin login: el token del enlace `https://www.hardcoregames.co/cambio/<token>`
es la autorización, igual que `planToken` en las cuotas. Reutiliza las piezas
ya probadas de views.py (parseo, firma de Bold, pagos-nequi) como
views_planes.py."""
import json
import os

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from products import cambios, views
from products.models import ProductChange, Transactions


def _enmascarar_email(email):
    if not email or "@" not in email:
        return ""
    local, dominio = email.split("@", 1)
    return f"{local[:2]}***@{dominio}"


def _imagen(gd):
    return getattr(gd.producto, "image", None) if gd and gd.producto else None


def _cambio_por_token(token):
    if not token:
        return None
    cambio = ProductChange.objects.select_related(
        "user", "old_gamedetail__producto", "new_gamedetail__producto",
    ).filter(token=token).first()
    if cambio:
        cambios.marcar_vencido_si_corresponde(cambio)
    return cambio


def _serializar(cambio):
    return {
        "id": cambio.pk,
        "estado": cambio.estado,
        "vigente": cambios.esta_vigente(cambio),
        "titulo_anterior": cambio.titulo_anterior,
        "titulo_nuevo": cambio.titulo_nuevo,
        "imagen_anterior": _imagen(cambio.old_gamedetail),
        "imagen_nuevo": _imagen(cambio.new_gamedetail),
        "monto": cambio.monto,
        "saldo_a_favor": cambio.saldo_a_favor,
        "expires_at": cambio.expires_at.isoformat() if cambio.expires_at else None,
        "user_email": _enmascarar_email(cambio.user.email),
    }


def _validar_pagable(cambio):
    if cambio is None:
        return "Enlace no válido", 404
    if cambio.estado == ProductChange.ESTADO_APLICADO:
        return "Este cambio ya fue completado", 400
    if cambio.estado == ProductChange.ESTADO_CANCELADO:
        return "Este cambio fue cancelado", 400
    if not cambios.esta_vigente(cambio):
        return "El enlace venció. Pídenos que generemos uno nuevo", 400
    if cambio.monto <= 0:
        return "Este cambio no tiene nada por pagar", 400
    return None, None


@csrf_exempt
def cambio_por_token(request, token):
    """GET cambios/porToken/<token>/ — datos para pintar la página de pago."""
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    cambio = _cambio_por_token(token)
    if cambio is None:
        return JsonResponse({"error": "Enlace no válido"}, status=404)
    return JsonResponse({"data": _serializar(cambio)}, status=200)


@csrf_exempt
def cambio_transferencia_create(request):
    """POST cambios/transferenciaCreate/ body {token, nombre_pagador}.
    Respuesta: mismo shape que transferencia_create
    ({transactionId, amount, breBKey, deadlineAt})."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = views.parse_request_data(request)
    if not data:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    nombre_pagador = (data.get("nombre_pagador") or "").strip()
    if not nombre_pagador:
        return JsonResponse({"error": "Falta el nombre del pagador"}, status=400)

    cambio = _cambio_por_token(data.get("token"))
    error, status = _validar_pagable(cambio)
    if error:
        return JsonResponse({"error": error}, status=status)

    # Un reintento no deja dos expectativas iguales en pagos-nequi (ver
    # _cancel_previous_pending_transferencias).
    views._cancel_previous_pending_transferencias(cambio.user_id)

    order_id = views.generate_order_id()
    stored_request = json.dumps({
        "tipo": "cambio",
        "cambio_id": cambio.pk,
        "id_user": cambio.user_id,
        "nombre_pagador": nombre_pagador,
    })
    transaction = Transactions.objects.create(
        status="pendiente",
        amount=cambio.monto,
        payment_id=views.TRANSFERENCIA_PAYMENT_ID,
        ref_payco=order_id,
        id_invoice=order_id,
        request=stored_request,
        user_id=cambio.user,
    )

    registered = views._pagos_nequi_call("POST", "/api/expectations", {
        "transaction_id": order_id,
        "nombre_pagador": nombre_pagador,
        "monto_cop": cambio.monto,
    })
    if registered is None:
        transaction.status = "failed"
        transaction.save()
        return JsonResponse({"error": "No se pudo iniciar la verificacion del pago, intenta de nuevo"}, status=502)

    return JsonResponse({
        "transactionId": order_id,
        "amount": cambio.monto,
        "breBKey": views._get_breb_key(),
        "deadlineAt": registered.get("deadline_at"),
    }, status=200)


@csrf_exempt
def cambio_bold_hash(request):
    """POST cambios/boldHash/ body {token, amount, currency}.
    Acepta el monto exacto o ese monto + la tarifa de tarjeta de Bold, igual
    que planes/cuotaBoldHash/."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = views.parse_request_data(request)
    if not data:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    amount = data.get("amount")
    currency = data.get("currency")
    if not amount or not currency:
        return JsonResponse({"error": "Missing required fields"}, status=400)

    cambio = _cambio_por_token(data.get("token"))
    error, status = _validar_pagable(cambio)
    if error:
        return JsonResponse({"error": error}, status=status)

    try:
        received_amount = int(amount)
    except (TypeError, ValueError):
        return JsonResponse({"error": "amount inválido"}, status=400)

    calculated_amount = cambio.monto
    amount_with_card_fee = calculated_amount + views._compute_card_fee(calculated_amount)
    if received_amount == calculated_amount:
        final_amount = calculated_amount
    elif received_amount == amount_with_card_fee:
        final_amount = amount_with_card_fee
    else:
        return JsonResponse({"error": "El monto no coincide con el cambio"}, status=400)

    order_id = views.generate_order_id()
    signature = views.generate_signature(order_id, final_amount, currency, settings.SECRET_KEY_BOLD)
    stored_request = json.dumps({
        "tipo": "cambio",
        "cambio_id": cambio.pk,
        "id_user": cambio.user_id,
    })
    Transactions.objects.create(
        status="pendiente",
        amount=final_amount,
        payment_id="bold",
        ref_payco=order_id,
        id_invoice=order_id,
        request=stored_request,
        user_id=cambio.user,
    )
    return JsonResponse(views.build_payload(order_id, signature), status=200)


@csrf_exempt
def cambio_por_referencia(request):
    """GET cambios/porReferencia/?ref=<id_invoice> — interno, para el panel de
    ventas. Dado el pago de un cambio, dice cuál fue la compra original para
    que ventas sume ahí la diferencia (una sola venta) en vez de registrar el
    pago como venta aparte. Autorizado con el secreto compartido de planes."""
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    secreto = os.getenv("VENTAS_PLANES_WEBHOOK_SECRET", "")
    if not secreto or request.headers.get("X-Planes-Token") != secreto:
        return JsonResponse({"error": "No autorizado"}, status=403)
    ref = (request.GET.get("ref") or "").strip()
    transaction = Transactions.objects.filter(id_invoice=ref).first() if ref else None
    if not transaction or not cambios.transaction_es_cambio(transaction):
        return JsonResponse({"error": "No es el pago de un cambio"}, status=404)
    cambio_id = cambios._request_json(transaction).get("cambio_id")
    cambio = ProductChange.objects.filter(pk=cambio_id).select_related("saledetail").first()
    if not cambio:
        return JsonResponse({"error": "Cambio no encontrado"}, status=404)
    return JsonResponse({"data": {
        "id": cambio.pk,
        "estado": cambio.estado,
        "titulo_anterior": cambio.titulo_anterior,
        "titulo_nuevo": cambio.titulo_nuevo,
        "precio_anterior": cambio.precio_anterior,
        "precio_nuevo": cambio.precio_nuevo,
        "monto": cambio.monto,
        "referencia_original": cambios.referencia_original(cambio),
    }}, status=200)
